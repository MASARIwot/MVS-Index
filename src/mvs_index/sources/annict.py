"""Batched reads of work popularity from the Annict GraphQL API."""

from __future__ import annotations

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
SEASONS = ("winter", "spring", "summer", "autumn")
ANILIST_SEASONS = {"WINTER": 0, "SPRING": 1, "SUMMER": 2, "FALL": 3}
FIELDS = ("annictId", "malAnimeId", "syobocalTid", "watchersCount", "reviewsCount")
METRICS = {"watchersCount": "annict.watchers", "reviewsCount": "annict.reviews"}


def work_url(external_id: str) -> str:
    return f"https://annict.com/works/{external_id}"


def _query(argument: str, kind: str) -> str:
    return (
        f"query ($keys: [{kind}!], $after: String) {{ searchWorks({argument}: $keys, "
        f"first: {PAGE_SIZE}, after: $after, orderBy: {{field: CREATED_AT, direction: ASC}}) "
        f"{{ pageInfo {{ hasNextPage endCursor }} nodes {{ {' '.join(FIELDS)} }} }} }}"
    )


BY_ID = _query("annictIds", "Int")
BY_SEASON = _query("seasons", "String")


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
        keys = sorted(set(seasons))
        # An empty filter would return the whole Annict catalog.
        return await self._search(BY_SEASON, keys) if keys else []

    async def _search(self, query: str, keys: list) -> list[CommunityWork]:
        works: list[CommunityWork] = []
        after: str | None = None
        for _ in range(MAX_PAGES):
            body = as_dict(
                await self._http.json(
                    API_URL,
                    body={"query": query, "variables": {"keys": keys, "after": after}},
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
        raise ProviderError("annict: too many pages")
