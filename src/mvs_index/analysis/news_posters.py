"""Match news items to stored catalog posters, only when one franchise is clearly named."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from html import unescape

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mentions import visible_poster_url
from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.models import Title

MIN_LENGTH = 8
MIN_WORD_LENGTH = 9
MIN_PREFIX_LENGTH = 10
MIN_SUBTITLE_LENGTH = 15
_SEASON = re.compile(
    r"(?: (?:(?:the )?(?:final|second|third) season|season \d+|\d+(?:st|nd|rd|th) (?:season|cour)"
    r"|(?:part|cour) \d+|(?:19|20)\d\d))+$"
)
_NUMBER = re.compile(r" (?:\d{1,2}|ii|iii|iv|v)$")
_MENTIONED_SEASON = re.compile(
    r"\b(?:season|temporada) (\d+)|\b(\d+)(?:st|nd|rd|th|a)? (?:season|temporada)"
)


def _tokens(text: str) -> list[tuple[str, bool]]:
    """Normalized words, each with whether it starts like a proper name."""
    text = unicodedata.normalize("NFKD", unescape(text or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"['’]s\b", "", text)
    text = re.sub(r"['’`´]", "", text)
    return [(word.casefold(), not word[0].islower()) for word in re.findall(r"[^\W_]+", text)]


def _key(text: str) -> str:
    return " ".join(word for word, _ in _tokens(text))


def _base(key: str) -> str:
    return _NUMBER.sub("", _SEASON.sub("", key))


def _usable(key: str, minimum: int = MIN_LENGTH, words: int = 1) -> bool:
    if " " not in key:
        minimum = max(minimum, MIN_WORD_LENGTH)
    return len(key) >= minimum and len(key.split()) >= words


@dataclass(frozen=True)
class CatalogTitle:
    id: int
    name: str
    poster_url: str | None


def _aliases(name: str) -> tuple[str, set[str]]:
    full = _key(name)
    base = _base(full)
    aliases = {key for key in (full, base) if _usable(key)}
    franchise = base
    prefix, colon, _ = name.partition(":")
    prefix_key = _base(_key(prefix))
    if colon and _usable(prefix_key, MIN_PREFIX_LENGTH, 2):
        aliases.add(prefix_key)
        franchise = prefix_key
    _, dash, subtitle = name.rpartition(" - ")
    subtitle_key = _base(_key(subtitle))
    if dash and ":" in subtitle and _usable(subtitle_key, MIN_SUBTITLE_LENGTH, 2):
        aliases.add(subtitle_key)
    return franchise, aliases


class NewsPosterMatcher:
    def __init__(self, titles: Iterable[CatalogTitle]) -> None:
        self._index: dict[str, dict[str, set[str]]] = {}
        self._franchises: dict[str, list[CatalogTitle]] = {}
        for title in titles:
            franchise, aliases = _aliases(title.name)
            if not aliases:
                continue
            self._franchises.setdefault(franchise, []).append(title)
            for alias in aliases:
                self._index.setdefault(alias.split()[0], {}).setdefault(alias, set()).add(franchise)

    def _find(self, text: str) -> dict[str, str]:
        tokens = _tokens(text)
        words = [word for word, _ in tokens]
        found: dict[str, str] = {}
        start = 0
        while start < len(words):
            best = ""
            if tokens[start][1]:
                for alias in self._index.get(words[start], {}):
                    parts = alias.split()
                    if len(alias) > len(best) and words[start : start + len(parts)] == parts:
                        best = alias
            if not best:
                start += 1
                continue
            for franchise in self._index[words[start]][best]:
                if len(best) > len(found.get(franchise, "")):
                    found[franchise] = best
            start += len(best.split())
        return found

    def match(self, headline: str, summary: str = "") -> CatalogTitle | None:
        found = self._find(headline) or self._find(summary)
        if len(found) != 1:
            return None
        ((franchise, alias),) = found.items()
        mentioned = _MENTIONED_SEASON.search(_key(f"{headline} {summary}"))
        season = (mentioned.group(1) or mentioned.group(2)) if mentioned else None

        def rank(title: CatalogTitle) -> tuple[bool, bool, bool, bool, int, int]:
            key = _key(title.name)
            named = _MENTIONED_SEASON.search(key)
            same_season = bool(season and named and season in named.groups())
            return (
                not same_season,
                key != alias,
                alias not in key,
                title.poster_url is None,
                len(key),
                title.id,
            )

        chosen = min(self._franchises[franchise], key=rank)
        return chosen if chosen.poster_url else None


async def attach_news_posters(
    session: AsyncSession, items: list[dict[str, object]], posters: PosterLibrary | None
) -> list[dict[str, object]]:
    if not items:
        return items
    rows = await session.execute(
        select(Title.id, Title.name_en, Title.poster_path).where(Title.kind == "anime")
    )
    matcher = NewsPosterMatcher(
        CatalogTitle(title_id, name, visible_poster_url(path, posters))
        for title_id, name, path in rows
    )
    for item in items:
        summary = item.get("summary")
        english = str(summary.get("en") or "") if isinstance(summary, dict) else ""
        title = matcher.match(str(item.get("headline") or ""), english)
        item["poster"] = (
            {"title_id": title.id, "title": title.name, "url": title.poster_url} if title else None
        )
    return items
