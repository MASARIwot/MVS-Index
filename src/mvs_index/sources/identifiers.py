"""Resolve identifiers from independent mapping sources without matching by title."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist_details import anilist_id
from mvs_index.db.models import Title
from mvs_index.db.source_models import TitleExternalId
from mvs_index.sources.domain import Identifier, TrackedTitle, utc

MAPPING_SOURCES = ("fribb", "wikidata")
SEASON_SPECIFIC = frozenset(
    {
        "ann",
        "mal",
        "anidb",
        "kitsu",
        "wikidata",
        "shoboi",
        "tvmaze",
        "tmdb_movie",
        "animeschedule",
    }
)


def canonical_anilist(value: str | None) -> str | None:
    parsed = anilist_id(value)
    return str(parsed) if parsed is not None else None


class IdentifierResolver:
    """Combine mapping sources. Any disagreement leaves the identifier unresolved."""

    def resolve(
        self,
        titles: Iterable[Title],
        rows: Iterable[TitleExternalId],
        now: datetime,
        enabled: frozenset[str] = frozenset(),
    ) -> dict[int, dict[str, Identifier]]:
        titles = list(titles)
        by_id = {title.id: title for title in titles}
        grouped: dict[int, dict[str, list[TitleExternalId]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for row in rows:
            title = by_id.get(row.title_id)
            if title is None or row.anchor != title.external_id:
                continue
            if row.mapping_source not in (*MAPPING_SOURCES, "animeschedule"):
                continue
            if row.mapping_source == "animeschedule":
                if "animeschedule" not in enabled:
                    continue
                expires = row.extra.get("expires_at") if row.extra else None
                if isinstance(expires, str):
                    try:
                        if utc(datetime.fromisoformat(expires)) <= now:
                            continue
                    except ValueError:
                        continue
            grouped[title.id][row.provider].append(row)

        result: dict[int, dict[str, Identifier]] = {}
        for title in titles:
            identifiers: dict[str, Identifier] = {}
            primary = canonical_anilist(title.external_id)
            identifiers["anilist"] = (
                Identifier("resolved", primary, (primary,), sources=("anilist",))
                if primary
                else Identifier("missing")
            )
            for provider, entries in grouped[title.id].items():
                if provider == "anilist":
                    continue
                identifiers[provider] = self._combine(entries)
            result[title.id] = identifiers

        owners: dict[tuple[str, str], list[int]] = defaultdict(list)
        for title_id, identifiers in result.items():
            for provider in SEASON_SPECIFIC:
                found = identifiers.get(provider)
                if found is not None and found.status == "resolved" and found.value:
                    owners[(provider, found.value)].append(title_id)
        for (provider, value), title_ids in owners.items():
            if len(title_ids) > 1:
                for title_id in title_ids:
                    found = result[title_id][provider]
                    result[title_id][provider] = Identifier(
                        "ambiguous", None, (value,), sources=found.sources
                    )
        return result

    def _combine(self, entries: list[TitleExternalId]) -> Identifier:
        entries = sorted(
            entries,
            key=lambda row: (
                MAPPING_SOURCES.index(row.mapping_source)
                if row.mapping_source in MAPPING_SOURCES
                else len(MAPPING_SOURCES)
            ),
        )
        active = [row for row in entries if row.status in ("resolved", "ambiguous")]
        if not active:
            return Identifier("missing")
        candidates: set[str] = set()
        for row in active:
            candidates.update(str(value) for value in row.candidates)
            if row.external_id:
                candidates.add(row.external_id)
        sources = tuple(row.mapping_source for row in active)
        if any(row.status == "ambiguous" for row in active) or len(candidates) != 1:
            return Identifier("ambiguous", None, tuple(sorted(candidates)), sources=sources)
        value = next(iter(candidates))
        extra: dict[str, object] = {}
        for row in reversed(active):
            extra.update({key: item for key, item in row.extra.items() if key != "expires_at"})
        return Identifier("resolved", value, (value,), extra=extra, sources=sources)


class IdentifierRepository:
    def __init__(self, resolver: IdentifierResolver | None = None) -> None:
        self._resolver = resolver or IdentifierResolver()

    async def load(
        self,
        session: AsyncSession,
        now: datetime,
        enabled: frozenset[str] = frozenset(),
    ) -> list[TrackedTitle]:
        # Load all anime so that identifiers shared by two local titles are detected.
        titles = list(
            (
                await session.execute(select(Title).where(Title.kind == "anime").order_by(Title.id))
            ).scalars()
        )
        rows = list((await session.execute(select(TitleExternalId))).scalars())
        resolved = self._resolver.resolve(titles, rows, now, enabled)
        return [
            TrackedTitle(
                id=title.id,
                anchor=title.external_id,
                anilist_id=canonical_anilist(title.external_id),
                name_en=title.name_en,
                name_uk=title.name_uk,
                poster_path=title.poster_path,
                identifiers=resolved[title.id],
            )
            for title in titles
        ]
