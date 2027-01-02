"""Whole-database exports of the aniSearch Database API."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from mvs_index.collection.errors import ProviderError
from mvs_index.sources.community import CommunityWork
from mvs_index.sources.domain import as_dict, integer, number, numeric_id
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.mapping import normalize_ids

API_HOST = "api.anisearch.com"
API_URL = f"https://{API_HOST}/v1/anime"
PROVIDERS = ("mal", "anidb")
ASSOCIATED, RATINGS, SLUGS = "associated", "ratings", "slugs"


class SchemaError(ProviderError):
    """An export no longer has the documented shape."""


def work_url(external_id: str, slug: str | None = None) -> str:
    url = f"https://www.anisearch.com/anime/{external_id}"
    return f"{url},{quote(slug, safe='-_.~')}" if slug else url


def parse_associated(export: dict[str, Any]) -> list[CommunityWork]:
    works = [
        CommunityWork(key, {p: tuple(normalize_ids(p, as_dict(row).get(p))) for p in PROVIDERS})
        for key, row in export.items()
        if numeric_id(key)
    ]
    if not any(work.ids["mal"] for work in works):
        raise SchemaError("anisearch: unusable associated export")
    return works


def parse_rating(external_id: str, row: Any) -> CommunityWork:
    row = as_dict(row)
    members, ratings = integer(row.get("member_count")), integer(row.get("rating_count"))
    if members is None or ratings is None:
        raise SchemaError("anisearch: unusable ratings export")
    values: dict[str, float] = {"anisearch.members": members, "anisearch.ratings": ratings}
    sizes: dict[str, int] = {}
    score = number(row.get("score"), 0, 100)
    if score and ratings:
        values["anisearch.score"], sizes["anisearch.score"] = score, ratings
    if rank := integer(row.get("rank"), 1):
        values["anisearch.rank"] = rank
    return CommunityWork(external_id, {}, values, sizes)


def parse_ratings(export: dict[str, Any], wanted: Iterable[str]) -> list[CommunityWork]:
    """Keep only the requested titles."""
    parse_rating("0", next(iter(export.values())))
    return [parse_rating(key, export[key]) for key in wanted if key in export]


def parse_slugs(export: dict[str, Any], wanted: Iterable[str]) -> dict[str, str]:
    if not isinstance(next(iter(export.values())), str):
        raise SchemaError("anisearch: unusable slugs export")
    return {
        key: slug
        for key in wanted
        if isinstance(slug := export.get(key), str) and re.fullmatch(r"[^\s/?#]{1,300}", slug)
    }


class AniSearchClient:
    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def export(self, endpoint: str) -> dict[str, Any]:
        data = await self._http.get(
            f"{API_URL}/{endpoint}", accept="application/json", max_bytes=50_000_000
        )
        try:
            export = self._http.decode(data)
        except ProviderError:
            raise SchemaError("anisearch: invalid JSON") from None
        if not isinstance(export, dict) or not export or "error" in export:
            raise SchemaError(f"anisearch: unusable {endpoint} export")
        return export
