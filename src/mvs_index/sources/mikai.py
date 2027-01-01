"""Mikai Ukrainian localization for titles MVS-Index already tracks."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from mvs_index.collection.errors import ProviderError
from mvs_index.sources.base import FetchContext, SourceProvider, SourceResult
from mvs_index.sources.domain import DAY, TrackedTitle, as_dict, numeric_id, unique
from mvs_index.sources.http import USER_AGENT, SourceHttpClient
from mvs_index.sources.mikai_domain import MikaiCached, MikaiFetch, mikai_id, parse_title

logger = logging.getLogger(__name__)

API_HOST = "api.mikai.me"
BASE_URL = f"https://{API_HOST}/public/v1"
MAX_RESOLVE_IDS = 100
ANNOUNCE_TIMEOUT_SECONDS = 3.0
CLIENT_NAME = USER_AGENT.split("/", 1)[0]
CLIENT_DESCRIPTION = {
    "name": CLIENT_NAME,
    "task": (
        "Щодня оновлює українські назви, описи, команди озвучення й субтитрів "
        "та статистику популярності для аніме, які вже відстежує MVS-Index."
    ),
    "usedIn": "https://github.com/MASARIwot/MVS-Index",
    "purpose": (
        "Показувати відвідувачам MVS-Index українські відомості про аніме "
        "поруч з індексом популярності та новинами."
    ),
}
CACHE_KEY = "mikai_cache"


def _result(payload: Any) -> dict[str, Any]:
    body = as_dict(payload)
    if body.get("ok") is not True or not isinstance(body.get("result"), dict):
        raise ProviderError("mikai: unusable response")
    return body["result"]


def _matches(ids: Any, anilist: str) -> int | None:
    """Accept a mapping only when Mikai confirms the requested AniList ID."""
    ids = as_dict(ids)
    return mikai_id(ids.get("mikai")) if numeric_id(ids.get("al")) == anilist else None


class MikaiClient:
    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def announce(self) -> bool:
        """Introduce the application. Mikai asks clients to continue if this fails."""
        try:
            async with asyncio.timeout(ANNOUNCE_TIMEOUT_SECONDS):
                payload = await self._http.json(
                    f"{BASE_URL}/client",
                    body=CLIENT_DESCRIPTION,
                    accept="application/json",
                    timeout_seconds=ANNOUNCE_TIMEOUT_SECONDS,
                )
            _result(payload)
        except (ProviderError, TimeoutError) as exc:
            logger.warning("mikai client announcement failed: %s", type(exc).__name__)
            return False
        return True

    async def resolve(self, anilist_ids: list[str]) -> dict[str, int]:
        payload = await self._http.json(
            f"{BASE_URL}/resolve",
            params={"source": "al", "ids": ",".join(anilist_ids)},
            accept="application/json",
        )
        resolved = _result(payload)
        matched: dict[str, int] = {}
        for anilist in anilist_ids:
            if anilist not in resolved:
                raise ProviderError("mikai: incomplete resolve response")
            identifier = _matches(resolved[anilist], anilist)
            if identifier is not None:
                matched[anilist] = identifier
        return matched

    async def title(self, identifier: int, anilist: str, etag: str | None = None) -> MikaiFetch:
        response = await self._http.conditional(
            f"{BASE_URL}/anime/{identifier}",
            etag=etag,
            params={"include": "releases"},
            accept="application/json",
            allow_404=True,
        )
        if response.not_modified:
            return MikaiFetch(unchanged=True)
        if response.data is None:
            return MikaiFetch()
        card = _result(self._http.decode(response.data))
        if _matches(card.get("ids"), anilist) != identifier:
            return MikaiFetch()
        return MikaiFetch(parse_title(card, identifier, response.etag))


class MikaiProvider(SourceProvider):
    name = "mikai"
    batch_size = 10
    refresh_interval = DAY
    stores_mikai = True
    client_name = CLIENT_NAME

    def __init__(self, client: MikaiClient) -> None:
        self._client = client
        self._announced = False

    async def announce(self) -> bool:
        # At most one attempt per worker process.
        if self._announced:
            return False
        self._announced = True
        return await self._client.announce()

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        wanted = unique([title.anilist_id for title in titles if title.anilist_id])
        if not wanted:
            return {}
        resolved: dict[str, int] = {}
        for offset in range(0, len(wanted), MAX_RESOLVE_IDS):
            resolved.update(await self._client.resolve(wanted[offset : offset + MAX_RESOLVE_IDS]))

        cache = as_dict(context.extra.get(CACHE_KEY))
        results: dict[int, SourceResult] = {}
        for title in titles:
            if title.anilist_id is None:
                continue
            identifier = resolved.get(title.anilist_id)
            outcome = MikaiFetch()
            if identifier is not None:
                cached = cache.get(title.id)
                etag = (
                    cached.etag
                    if isinstance(cached, MikaiCached) and cached.mikai_id == identifier
                    else None
                )
                outcome = await self._client.title(identifier, title.anilist_id, etag)
            results[title.id] = SourceResult(mikai=outcome)
        return results
