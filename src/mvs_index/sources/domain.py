"""Shared value objects and validation for supplemental anime sources."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree

from mvs_index.collection.errors import ProviderError

WEEK = timedelta(days=7)
DAY = timedelta(days=1)

SOURCE_NAMES = {
    "anilist": "AniList",
    "local": "MVS-Index",
    "fribb": "Fribb anime-lists",
    "wikidata": "Wikidata",
    "ann": "Anime News Network",
    "animeschedule": "AnimeSchedule.net",
    "tmdb": "TMDB",
    "shoboi": "Shoboi Calendar",
    "tvmaze": "TVmaze",
    "madb": "Media Arts Database",
    "jawikipedia": "日本語版ウィキペディア",
    "mikai": "Mikai",
}


def retry_after(value: str | None, now: datetime) -> timedelta | None:
    if not value:
        return None
    try:
        seconds = float(value)
        if seconds >= 0:
            return timedelta(seconds=min(seconds, 7 * 86400))
    except (ValueError, OverflowError):
        pass
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return max(timedelta(0), parsed - now)
    except (TypeError, ValueError, OverflowError):
        return None


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def text(value: Any, limit: int = 500) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.replace("\x00", "").split())
    return cleaned[:limit] or None


def numeric_id(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 0 < value < 10**18 else None
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,18}", value):
        number = int(value)
        return str(number) if number > 0 else None
    return None


def integer(value: Any, minimum: int = 0) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}", value.strip()):
        value = int(value.strip())
    if isinstance(value, int) and minimum <= value <= 2_147_483_647:
        return value
    return None


def number(value: Any, minimum: float, maximum: float) -> float | int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    if isinstance(value, (int, float)) and math.isfinite(value) and minimum <= value <= maximum:
        return value
    return None


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def published_date(value: Any) -> str | None:
    """Keep the precision the provider published: year, month, or full day."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    try:
        if re.fullmatch(r"\d{4}", value):
            return value if int(value) > 0 else None
        if re.fullmatch(r"\d{4}-\d{2}", value):
            date.fromisoformat(value + "-01")
            return value
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            date.fromisoformat(value)
            return value
    except ValueError:
        return None
    return None


def instant(value: Any) -> datetime | None:
    """Parse a published timezone-aware instant. Date-only and placeholder values are omitted."""
    if not isinstance(value, str):
        return None
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})",
        value.strip(),
    ):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.year < 1900:
        return None
    return parsed.astimezone(UTC)


def parse_xml(data: bytes) -> ElementTree.Element:
    upper = data.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ProviderError("XML declarations are not supported")
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError:
        raise ProviderError("provider returned invalid XML") from None


def unique(values: list[Any]) -> list[Any]:
    result: list[Any] = []
    for value in values:
        if value is not None and value != "" and value not in result:
            result.append(value)
    return result


def present(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def source_url(provider: str, external_id: str) -> str | None:
    quoted = quote(external_id, safe="")
    templates = {
        "anilist": "https://anilist.co/anime/{}",
        "ann": "https://www.animenewsnetwork.com/encyclopedia/anime.php?id={}",
        "wikidata": "https://www.wikidata.org/wiki/{}",
        "mal": "https://myanimelist.net/anime/{}",
        "anidb": "https://anidb.net/anime/{}",
        "tvdb": "https://www.thetvdb.com/dereferrer/series/{}",
        "imdb": "https://www.imdb.com/title/{}",
        "kitsu": "https://kitsu.app/anime/{}",
        "tmdb_tv": "https://www.themoviedb.org/tv/{}",
        "tmdb_movie": "https://www.themoviedb.org/movie/{}",
        "shoboi": "https://cal.syoboi.jp/tid/{}",
        "tvmaze": "https://www.tvmaze.com/shows/{}",
        "animeschedule": "https://animeschedule.net/anime/{}",
    }
    template = templates.get(provider)
    return template.format(quoted) if template else None


@dataclass(frozen=True)
class Identifier:
    status: str
    value: str | None = None
    candidates: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)
    sources: tuple[str, ...] = ()

    @classmethod
    def of(cls, values: list[str], extra: dict[str, Any] | None = None) -> Identifier:
        distinct = tuple(sorted(set(values)))
        if not distinct:
            return cls("missing")
        if len(distinct) > 1:
            return cls("ambiguous", None, distinct)
        return cls("resolved", distinct[0], distinct, extra or {})


@dataclass(frozen=True)
class TrackedTitle:
    id: int
    anchor: str | None
    anilist_id: str | None
    name_en: str
    name_uk: str
    poster_path: str | None = None
    identifiers: dict[str, Identifier] = field(default_factory=dict)
    format: str | None = None
    year: int | None = None
    aliases: tuple[str, ...] = ()

    def identifier(self, provider: str) -> str | None:
        found = self.identifiers.get(provider)
        return found.value if found is not None and found.status == "resolved" else None


@dataclass(frozen=True)
class Episode:
    external_id: str
    episode: int
    airing_at: datetime
    url: str
    channel: str | None = None


@dataclass
class Metadata:
    external_id: str
    url: str
    fields: dict[str, Any] = field(default_factory=dict)
    popularity: int | float | None = None

    def put(self, name: str, value: Any) -> None:
        if present(value):
            self.fields[name] = value
