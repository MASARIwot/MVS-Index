"""AniList's MAL IDs and native titles, cached for community matching."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy.dialects.postgresql import insert

from mvs_index.collection.anilist import ANILIST_URL
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import JsonPoster
from mvs_index.db.source_models import TitleExternalId
from mvs_index.sources.domain import as_dict, numeric_id, text
from mvs_index.sources.identifiers import IdentifierRepository
from mvs_index.timeseries.community import ANILIST_SOURCE, Sessions, anilist_rows

logger = logging.getLogger(__name__)
QUERY = "query ($ids: [Int]) { Page(perPage: 50) { media(id_in: $ids, type: ANIME) { id idMal title { native } } } }"
REFRESH_AFTER = timedelta(days=7)
RETRY_AFTER = timedelta(minutes=15)


class AniListIds:
    def __init__(self, sessions: Sessions, poster: JsonPoster, interval_seconds: float = 0.0):
        self._sessions = sessions
        self._poster = poster
        self._interval = interval_seconds
        self._retry_at: datetime | None = None

    async def refresh(self, now: datetime) -> bool:
        """Fetch missing or week-old entries. Return False when AniList is unavailable."""
        if self._retry_at is not None and now < self._retry_at:
            return False
        async with self._sessions() as session:
            titles = await IdentifierRepository().load(session, now)
            rows = await anilist_rows(session)
        due = [
            t
            for t in titles
            if t.anilist_id
            and (
                (row := rows.get(t.id)) is None
                or row.anchor != t.anchor
                or now - row.collected_at >= REFRESH_AFTER
            )
        ]
        for start in range(0, len(due), 50):
            if start:
                await asyncio.sleep(self._interval)
            chunk = due[start : start + 50]
            try:
                media = await self._fetch([int(t.anilist_id) for t in chunk])
            except ProviderError as exc:
                logger.warning("anilist id lookup failed: %s", exc)
                self._retry_at = now + RETRY_AFTER
                return False
            async with self._sessions() as session:
                for title in chunk:
                    item = media.get(title.anilist_id, {})
                    mal = numeric_id(item.get("idMal"))
                    values = {
                        "anchor": title.anchor,
                        "status": "resolved" if mal else "missing",
                        "external_id": mal,
                        "candidates": [mal] if mal else [],
                        "extra": {"native": text(as_dict(item.get("title")).get("native"))},
                        "collected_at": now,
                    }
                    await session.execute(
                        insert(TitleExternalId)
                        .values(
                            title_id=title.id,
                            mapping_source=ANILIST_SOURCE,
                            provider="mal",
                            **values,
                        )
                        .on_conflict_do_update(
                            index_elements=["title_id", "mapping_source", "provider"],
                            set_=values,
                        )
                    )
                await session.commit()
        return True

    async def _fetch(self, ids: list[int]) -> dict[str, dict]:
        raw = await self._poster.post_json(ANILIST_URL, {"query": QUERY, "variables": {"ids": ids}})
        try:
            body = as_dict(json.loads(raw))
        except ValueError:
            raise ProviderError("anilist: invalid JSON") from None
        media = as_dict(as_dict(body.get("data")).get("Page")).get("media")
        if body.get("errors") or not isinstance(media, list):
            raise ProviderError("anilist: unusable id response")
        return {str(item.get("id")): item for item in map(as_dict, media)}
