"""Batched reads of work popularity from the Annict GraphQL API."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from datetime import date
from typing import Any

from mvs_index.collection.errors import ProviderError
from mvs_index.sources.community import CommunityWork
from mvs_index.sources.domain import as_dict, integer, numeric_id
from mvs_index.sources.http import SourceHttpClient

API_HOST = "api.annict.com"
API_URL = f"https://{API_HOST}/graphql"
PROVIDERS = ("mal", "shoboi")
PAGE_SIZE = 50
MAX_PAGES = 400
NEWEST_PAGES = 10
MAX_TITLE_SEARCHES = 60
logger = logging.getLogger(__name__)
SEASONS = ("winter", "spring", "summer", "autumn")
ANILIST_SEASONS = {"WINTER": 0, "SPRING": 1, "SUMMER": 2, "FALL": 3}
FIELDS = ("annictId", "malAnimeId", "syobocalTid", "watchersCount", "reviewsCount")
METRICS = {"watchersCount": "annict.watchers", "reviewsCount": "annict.reviews"}


def work_url(external_id: str) -> str:
    return f"https://annict.com/works/{external_id}"


def _query(
    argument: str = "", kind: str = "", field: str = "CREATED_AT", direction: str = "ASC"
) -> str:
    declared = f"$keys: [{kind}!], " if argument else ""
    chosen = f"{argument}: $keys, " if argument else ""
    return (
        f"query ({declared}$after: String) {{ searchWorks({chosen}"
        f"first: {PAGE_SIZE}, after: $after, orderBy: {{field: {field}, direction: {direction}}}) "
        f"{{ pageInfo {{ hasNextPage endCursor }} nodes {{ {' '.join(FIELDS)} }} }} }}"
    )


BY_ID = _query("annictIds", "Int")
BY_SEASON = _query("seasons", "String")
RECHECKS = (
    _query("seasons", "String", "WATCHERS_COUNT", "DESC"),
    _query("seasons", "String", "CREATED_AT", "DESC"),
)
NEWEST = _query(direction="DESC")
BY_TITLE = _query("titles", "String", direction="DESC")
SEPARATORS = re.compile(
    r"[\s\u3000~〜～:：!！?？、。,，・「」『』()（）\[\]【】<>＜＞\-－―—/／%_]+"
)


def search_term(title: str | None) -> str | None:
    """A short leading part of a native title, without season suffixes."""
    words = (title or "").split()
    if len(words) > 1 and words[0].isascii() and words[0].isalpha() and len(words[0]) < 4:
        pair = " ".join(words[:2])
        if pair.isascii() and words[1].isalpha():
            return pair[:16]
    for part in SEPARATORS.split(title or ""):
        if not part.isascii():
            part = re.sub(r"(第?[0-9０-９]+(期|章)?|[0-9]+(st|nd|rd|th))$", "", part)
            if len(part) >= 2:
                return part[:8]
        elif len(part) >= 4:
            return part[:16]
    return None


def nearby_seasons(season: str | None, year: int | None, today: date) -> set[str]:
    """Annict slugs around a title's season, since sites often disagree by one."""
    if year is None:
        center = today.year * 4 + (today.month - 1) // 3
    elif season in ANILIST_SEASONS:
        center = year * 4 + ANILIST_SEASONS[season]
    else:
        return {f"{year}-{name}" for name in SEASONS} if 1900 <= year <= today.year + 4 else set()
    return {
        f"{index // 4}-{SEASONS[index % 4]}"
        for index in (center - 1, center, center + 1)
        if 1900 <= index // 4 <= today.year + 4
    }


def _one(value: Any) -> tuple[str, ...]:
    found = numeric_id(value)
    return (found,) if found else ()


def parse_work(node: Any) -> CommunityWork:
    node = as_dict(node)
    external_id = numeric_id(node.get("annictId"))
    values = {metric: integer(node.get(name)) for name, metric in METRICS.items()}
    if external_id is None or None in values.values():
        raise ProviderError("annict: unusable work")
    ids = {"mal": _one(node.get("malAnimeId")), "shoboi": _one(node.get("syobocalTid"))}
    return CommunityWork(external_id, ids, values)


class AnnictClient:
    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def by_ids(self, ids: Iterable[str]) -> list[CommunityWork]:
        keys = sorted({int(i) for i in ids})
        works: list[CommunityWork] = []
        for start in range(0, len(keys), PAGE_SIZE):
            works += await self._search(BY_ID, keys[start : start + PAGE_SIZE])
        return works

    async def by_seasons(self, seasons: Iterable[str]) -> list[CommunityWork]:
        """Walk one season at a time. Annict pages by offset over an order with ties."""
        works: dict[str, CommunityWork] = {}
        for season in sorted(set(seasons)):
            rows = await self._search(BY_SEASON, [season])
            found = {w.external_id: w for w in rows}
            if len(found) < len(rows):
                logger.warning("annict %s walk repeated %d works", season, len(rows) - len(found))
            if len(rows) >= PAGE_SIZE:
                for query in RECHECKS:
                    again = await self._search(query, [season])
                    found.update((w.external_id, w) for w in again)
                    if len(found) >= len(rows):
                        break
                else:
                    logger.warning(
                        "annict %s walk is incomplete: %d of %d", season, len(found), len(rows)
                    )
            works.update(found)
        return list(works.values())

    async def newest(self) -> list[CommunityWork]:
        """Recently added works, including those without a full season."""
        return await self._search(NEWEST, None, NEWEST_PAGES)

    async def by_titles(self, titles: Iterable[str]) -> list[CommunityWork]:
        """One page of candidates per title; callers still match by identifier."""
        works: list[CommunityWork] = []
        for title in list(dict.fromkeys(titles))[:MAX_TITLE_SEARCHES]:
            works += await self._search(BY_TITLE, [title], 1)
        return works

    async def _search(
        self, query: str, keys: list | None, limit: int | None = None
    ) -> list[CommunityWork]:
        works: list[CommunityWork] = []
        after: str | None = None
        for _ in range(limit or MAX_PAGES):
            variables: dict[str, Any] = {"after": after}
            if keys is not None:
                variables["keys"] = keys
            body = as_dict(
                await self._http.json(
                    API_URL,
                    body={"query": query, "variables": variables},
                    accept="application/json",
                )
            )
            found = as_dict(as_dict(body.get("data")).get("searchWorks"))
            nodes = found.get("nodes")
            if body.get("errors") or not isinstance(nodes, list):
                raise ProviderError("annict: unusable response")
            works += [parse_work(node) for node in nodes if node is not None]
            page = as_dict(found.get("pageInfo"))
            if not page.get("hasNextPage"):
                return works
            cursor = page.get("endCursor")
            if not isinstance(cursor, str) or cursor == after:
                raise ProviderError("annict: unusable cursor")
            after = cursor
        if limit:
            return works
        raise ProviderError("annict: too many pages")
