"""Shared shapes and identifier matching for community popularity sources."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from mvs_index.sources.domain import Identifier, TrackedTitle

ExternalIds = Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class CommunityWork:
    """One entry of a community site and the identifiers it shares with the catalog."""

    external_id: str
    ids: ExternalIds
    values: Mapping[str, float] = field(default_factory=dict)
    sample_sizes: Mapping[str, int] = field(default_factory=dict)


ALTERNATE_MAL = "anilist_mal"


def known_ids(title: TrackedTitle, provider: str) -> tuple[str, ...]:
    """The stored identifier, plus AniList's MAL ID when it adds or differs."""
    values = [title.identifier(provider)]
    if provider == "mal":
        values.append(title.identifier(ALTERNATE_MAL))
    return tuple(dict.fromkeys(v for v in values if v))


def has_ids(title: TrackedTitle, providers: Iterable[str]) -> bool:
    return any(known_ids(title, provider) for provider in providers)


def match_works(
    titles: Iterable[TrackedTitle], works: Iterable[CommunityWork], providers: tuple[str, ...]
) -> dict[int, Identifier]:
    """Accept one work that all known identifiers agree on and that has one primary id."""
    index: dict[tuple[str, str], set[str]] = defaultdict(set)
    by_id: dict[str, CommunityWork] = {}
    for work in works:
        by_id[work.external_id] = work
        for provider in providers:
            for value in work.ids.get(provider, ()):
                index[(provider, value)].add(work.external_id)

    result: dict[int, Identifier] = {}
    for title in titles:
        known = {p: v for p in providers if (v := known_ids(title, p))}
        items = [(p, v) for p, values in known.items() for v in values]
        candidates = sorted(set().union(*(index.get(item, set()) for item in items)))
        found = Identifier.of(candidates)
        if found.value is not None:
            work = by_id[found.value]
            conflict = any(
                work.ids.get(p) and not set(v) & set(work.ids[p]) for p, v in known.items()
            )
            if conflict or len(work.ids.get(providers[0], ())) > 1:
                found = Identifier("ambiguous", None, found.candidates)
        result[title.id] = found
    return unique_matches(result)


def unique_matches(matches: dict[int, Identifier]) -> dict[int, Identifier]:
    """Two catalog titles claiming one work are both ambiguous."""
    claims = Counter(m.value for m in matches.values() if m.value)
    return {
        title_id: Identifier("ambiguous", None, m.candidates)
        if m.value and claims[m.value] > 1
        else m
        for title_id, m in matches.items()
    }


def still_matches(title: TrackedTitle, work: CommunityWork, providers: tuple[str, ...]) -> bool:
    return match_works([title], [work], providers)[title.id].value == work.external_id
