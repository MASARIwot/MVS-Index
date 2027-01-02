from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import AniListMedia, JsonPoster
from mvs_index.collection.posters import cover_url_from_image

ANILIST_URL = "https://graphql.anilist.co"
# Charts contain only the current top titles. Saved titles are fetched separately.
CHART_PAGE_SIZE = 10
ID_BATCH_SIZE = 50
# Twenty requests a minute, below AniList's reduced limit of thirty.
REQUEST_INTERVAL_SECONDS = 3.0
TRENDING_SORT = "TRENDING_DESC"
POPULARITY_SORT = "POPULARITY_DESC"
ALLOWED_SORTS = frozenset({TRENDING_SORT, POPULARITY_SORT})

# Current Media fields only. The historical `trends` connection is omitted on purpose.
CHART_QUERY = """
query ($page: Int, $perPage: Int, $sort: [MediaSort]) {
  Page(page: $page, perPage: $perPage) {
    media(type: ANIME, sort: $sort, isAdult: false) {
      id
      title { romaji english }
      trending
      popularity
      coverImage { extraLarge large medium }
    }
  }
}
"""

IDS_QUERY = """
query ($ids: [Int], $perPage: Int) {
  Page(page: 1, perPage: $perPage) {
    media(id_in: $ids, type: ANIME) {
      id
      title { romaji english }
      trending
      popularity
      coverImage { extraLarge large medium }
    }
  }
}
"""


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _non_negative_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0:
        return None
    return value


def parse_anilist_media(row: Any) -> AniListMedia | None:
    if not isinstance(row, dict):
        return None
    media_id = row.get("id")
    if isinstance(media_id, bool) or not isinstance(media_id, int) or media_id <= 0:
        return None
    title = row.get("title") if isinstance(row.get("title"), dict) else {}
    english = _text(title.get("english"))
    romaji = _text(title.get("romaji"))
    name = english or romaji
    if name is None:
        return None
    trending = _non_negative_int(row.get("trending"))
    popularity = _non_negative_int(row.get("popularity"))
    if trending is None or popularity is None:
        return None
    return AniListMedia(
        media_id=media_id,
        name_en=name[:200],
        name_romaji=(romaji or name)[:200],
        trending=trending,
        popularity=popularity,
        cover_url=cover_url_from_image(row.get("coverImage")),
    )


def media_from_payload(payload: str) -> list[AniListMedia]:
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ProviderError("anilist returned invalid JSON") from exc
    if not isinstance(body, dict):
        raise ProviderError("anilist returned an unusable payload")
    if body.get("errors"):
        raise ProviderError("anilist returned GraphQL errors")
    data = body.get("data")
    page = data.get("Page") if isinstance(data, dict) else None
    rows = page.get("media") if isinstance(page, dict) else None
    if not isinstance(rows, list):
        raise ProviderError("anilist returned no media page")
    media: list[AniListMedia] = []
    seen: set[int] = set()
    for row in rows:
        item = parse_anilist_media(row)
        if item is None or item.media_id in seen:
            continue
        seen.add(item.media_id)
        media.append(item)
    return media


class AniListChartProvider:
    """Current AniList trending and popularity pages. Does not request trend history."""

    name = "anilist"

    def __init__(
        self, poster: JsonPoster, url: str = ANILIST_URL, interval_seconds: float = 0.0
    ) -> None:
        self._poster = poster
        self._url = url
        self._interval = interval_seconds
        self._last: float | None = None

    async def _post(self, body: dict[str, Any]) -> str:
        if self._interval and self._last is not None:
            wait = self._last + self._interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
        try:
            return await self._poster.post_json(self._url, body)
        finally:
            self._last = time.monotonic()

    async def chart(self, sort: str) -> list[AniListMedia]:
        if sort not in ALLOWED_SORTS:
            raise ProviderError(f"unsupported AniList sort {sort}")
        payload = await self._post(
            {
                "query": CHART_QUERY,
                "variables": {"page": 1, "perPage": CHART_PAGE_SIZE, "sort": [sort]},
            },
        )
        return media_from_payload(payload)

    async def media_by_ids(self, media_ids: list[int]) -> list[AniListMedia]:
        unique_ids = list(dict.fromkeys(media_id for media_id in media_ids if media_id > 0))
        media: dict[int, AniListMedia] = {}
        for offset in range(0, len(unique_ids), ID_BATCH_SIZE):
            batch = unique_ids[offset : offset + ID_BATCH_SIZE]
            payload = await self._post(
                {
                    "query": IDS_QUERY,
                    "variables": {"ids": batch, "perPage": len(batch)},
                }
            )
            for item in media_from_payload(payload):
                media[item.media_id] = item
        return list(media.values())
