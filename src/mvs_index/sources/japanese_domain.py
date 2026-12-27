"""Shared records and conservative matching for Japanese anime sources."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from mvs_index.collection.errors import HttpRateLimitError, ProviderError
from mvs_index.sources.domain import TrackedTitle


def original(value: Any) -> str | None:
    """Preserve published text, removing only characters PostgreSQL cannot store."""
    if not isinstance(value, str):
        return None
    cleaned = value.replace("\x00", "")
    return cleaned if cleaned.strip() else None


def distinct(values: list[str | None] | tuple[str | None, ...]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value is not None and value.strip() and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def short_excerpt(value: str | None, limit: int = 400) -> str | None:
    """Take a verbatim prefix of the first paragraph, preferring a sentence boundary."""
    value = original(value)
    if value is None:
        return None
    paragraph = next((line.strip() for line in value.splitlines() if line.strip()), "")
    if not paragraph:
        return None
    if len(paragraph) <= limit:
        return paragraph
    prefix = paragraph[:limit]
    ends = [match.end() for match in re.finditer(r"。", prefix)]
    if ends:
        return prefix[: ends[-1]]
    return prefix.rstrip() + "…"


def year_of(value: str | None) -> int | None:
    if value:
        match = re.match(r"\s*(\d{4})", unicodedata.normalize("NFKC", value))
        if match:
            return int(match.group(1))
    return None


@dataclass
class JapaneseRecord:
    external_id: str
    url: str
    titles: list[str] = field(default_factory=list)
    creators: list[str] = field(default_factory=list)
    publishers: list[str] = field(default_factory=list)
    description: str | None = None
    original: dict[str, Any] = field(default_factory=dict)
    aliases: list[str] = field(default_factory=list)
    formats: tuple[str, ...] = ()
    year: int | None = None

    def names(self) -> set[str]:
        return {normalize(name) for name in [*self.titles, *self.aliases] if normalize(name)}


@dataclass
class JapaneseMatch:
    status: str
    records: list[JapaneseRecord] = field(default_factory=list)
    reason: str | None = None

    @classmethod
    def matched(cls, record: JapaneseRecord, reason: str) -> JapaneseMatch:
        return cls("matched", [record], reason)

    @classmethod
    def unmatched(
        cls, records: list[JapaneseRecord] | None = None, reason: str = "not_found"
    ) -> JapaneseMatch:
        return cls("unmatched", (records or [])[:10], reason)

    @classmethod
    def ambiguous(cls, records: list[JapaneseRecord], reason: str) -> JapaneseMatch:
        return cls("ambiguous", records[:10], reason)


@dataclass(frozen=True)
class JapaneseLinks:
    wikidata_id: str | None = None
    madb_ids: tuple[str, ...] = ()
    wikipedia_title: str | None = None
    japanese_title: str | None = None
    ambiguous: bool = False


def title_names(title: TrackedTitle, links: JapaneseLinks | None = None) -> list[str]:
    values = [title.name_en, title.name_uk, *title.aliases]
    if links is not None:
        values.extend([links.japanese_title or "", links.wikipedia_title or ""])
    return distinct([value.strip() for value in values if value and value.strip()])


def japanese_mapping_key(title: TrackedTitle) -> str:
    wikidata = title.identifiers.get("wikidata")
    return json.dumps(
        [
            title.anchor,
            title.name_en,
            title.name_uk,
            list(title.aliases),
            title.format,
            title.year,
            [wikidata.status, wikidata.value, list(wikidata.candidates)] if wikidata else None,
        ],
        ensure_ascii=False,
    )


def compatible(title: TrackedTitle, record: JapaneseRecord) -> bool:
    if title.format and record.formats and title.format not in record.formats:
        return False
    if title.year and record.year and title.year != record.year:
        return False
    return True


class TitleMatcher:
    """Match explicit identifiers first, then unique exact titles."""

    def match(
        self,
        title: TrackedTitle,
        records: list[JapaneseRecord],
        links: JapaneseLinks,
        explicit_ids: tuple[str, ...],
    ) -> JapaneseMatch:
        by_id = {record.external_id: record for record in records}
        if links.ambiguous:
            return JapaneseMatch.ambiguous(self._named(title, records, links), "ambiguous_wikidata")
        if explicit_ids:
            found = [
                by_id[identifier]
                for identifier in dict.fromkeys(explicit_ids)
                if identifier in by_id
            ]
            if len(set(explicit_ids)) > 1:
                return JapaneseMatch.ambiguous(found, "multiple_identifiers")
            if found:
                return JapaneseMatch.matched(found[0], "identifier")
            return JapaneseMatch.unmatched(reason="identifier_not_found")

        named = self._named(title, records, links)
        if not named:
            return JapaneseMatch.unmatched()
        candidates = [record for record in named if compatible(title, record)]
        if not candidates:
            return JapaneseMatch.unmatched(named, "different_format_or_year")
        if len(candidates) > 1:
            return JapaneseMatch.ambiguous(candidates, "multiple_candidates")
        return JapaneseMatch.matched(candidates[0], "exact_title")

    @staticmethod
    def _named(
        title: TrackedTitle, records: list[JapaneseRecord], links: JapaneseLinks
    ) -> list[JapaneseRecord]:
        names = {normalize(name) for name in title_names(title, links)}
        return [record for record in records if names & record.names()]


def media_wiki_error(provider: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ProviderError(f"{provider}: unusable response")
    error = payload.get("error")
    if error:
        code = error.get("code") if isinstance(error, dict) else None
        if code in ("maxlag", "ratelimited", "readonly"):
            raise HttpRateLimitError(f"{provider}: API requested a pause", "60")
        raise ProviderError(f"{provider}: API error")
    return payload
