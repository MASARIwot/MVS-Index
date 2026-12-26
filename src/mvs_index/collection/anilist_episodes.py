"""Read a bounded window of published AniList episode airings."""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from mvs_index.calendar.episodes import COLLECTION_DAYS, PublishedEpisode
from mvs_index.collection.anilist import ANILIST_URL
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import JsonPoster
from mvs_index.collection.posters import safe_anilist_cover_url

PAGE_SIZE = 50
MAX_PAGES = 10
MAX_INT = 2_147_483_647

EPISODES_QUERY = """
query Episodes($from: Int, $to: Int, $page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { hasNextPage }
    airingSchedules(
      airingAt_greater: $from
      airingAt_lesser: $to
      sort: [TIME]
    ) {
      id
      airingAt
      episode
      mediaId
      media {
        id
        type
        status
        isAdult
        title { romaji english }
        coverImage { extraLarge large medium }
      }
    }
  }
}
"""


def _integer(value: Any, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= MAX_INT:
        raise ProviderError("anilist returned an incomplete episode airing")
    return value


def _text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _cover_url(cover: object) -> str | None:
    if not isinstance(cover, dict):
        return None
    for key in ("extraLarge", "large", "medium"):
        try:
            url = safe_anilist_cover_url(cover.get(key))
        except ValueError:
            continue
        if url is None:
            continue
        # AniList can return its own generic image when a title has no cover.
        if re.search(
            r"/cover/(?:large|medium|small)/default\.(?:jpg|jpeg|png|webp)$", urlparse(url).path
        ):
            continue
        return url
    return None


def parse_episode(row: Any) -> PublishedEpisode | None:
    if not isinstance(row, dict):
        raise ProviderError("anilist returned an unusable episode airing")
    media = row.get("media")
    if not isinstance(media, dict):
        raise ProviderError("anilist returned an episode without media")
    if media.get("type") not in ("ANIME", "MANGA"):
        raise ProviderError("anilist returned an episode with unknown media type")
    if (
        media.get("isAdult") is True
        or media.get("status") == "CANCELLED"
        or media.get("type") != "ANIME"
    ):
        return None

    anilist_id = _integer(row.get("id"))
    media_id = _integer(row.get("mediaId"))
    episode = _integer(row.get("episode"), minimum=0)
    timestamp = _integer(row.get("airingAt"))
    if media.get("id") != media_id:
        raise ProviderError("anilist returned mismatched episode media")
    titles = media.get("title")
    if not isinstance(titles, dict):
        raise ProviderError("anilist returned an episode without a title")
    title = _text(titles.get("english")) or _text(titles.get("romaji"))
    try:
        airing_at = datetime.fromtimestamp(timestamp, tz=UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise ProviderError("anilist returned an invalid airing time") from exc
    if title is None:
        # Match the premiere calendar: omit a title AniList did not publish in English or romaji.
        return None
    return PublishedEpisode(
        anilist_id=anilist_id,
        media_id=media_id,
        title=title[:300],
        episode=episode,
        airing_at=airing_at,
        cover_url=_cover_url(media.get("coverImage")),
    )


def episodes_from_payload(payload: str) -> tuple[list[PublishedEpisode], bool]:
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
    if not isinstance(page, dict) or not isinstance(page.get("airingSchedules"), list):
        raise ProviderError("anilist returned no episode page")
    info = page.get("pageInfo")
    has_next = info.get("hasNextPage") if isinstance(info, dict) else None
    if not isinstance(has_next, bool):
        raise ProviderError("anilist returned no episode pagination")
    episodes: list[PublishedEpisode] = []
    for row in page["airingSchedules"]:
        item = parse_episode(row)
        if item is not None:
            episodes.append(item)
    return episodes, has_next


class AniListEpisodeProvider:
    name = "anilist"

    def __init__(self, poster: JsonPoster, url: str = ANILIST_URL) -> None:
        self._poster = poster
        self._url = url

    async def upcoming(self, now: datetime) -> list[PublishedEpisode]:
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        now = now.astimezone(UTC)
        end = now + timedelta(days=COLLECTION_DAYS)
        collected: dict[int, PublishedEpisode] = {}
        for page in range(1, MAX_PAGES + 1):
            payload = await self._poster.post_json(
                self._url,
                {
                    "query": EPISODES_QUERY,
                    "variables": {
                        "from": int(now.timestamp()),
                        "to": math.ceil(end.timestamp()),
                        "page": page,
                        "perPage": PAGE_SIZE,
                    },
                },
            )
            episodes, has_next = episodes_from_payload(payload)
            for item in episodes:
                if not now < item.airing_at < end:
                    continue
                previous = collected.get(item.anilist_id)
                if previous is not None and previous != item:
                    raise ProviderError("anilist episode schedule changed during collection")
                collected[item.anilist_id] = item
            if not has_next:
                return list(collected.values())
        raise ProviderError("anilist episode window exceeded the page limit")
