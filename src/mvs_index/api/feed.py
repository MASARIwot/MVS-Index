"""Public what-came-out feed. Reads stored calendar events and mapped company rows."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mentions import visible_poster_url
from mvs_index.calendar.week import site_today
from mvs_index.collection.posters import PosterLibrary
from mvs_index.feed.payloads import feed_item_payload
from mvs_index.feed.store import FeedStore
from mvs_index.sources.reader import SupplementalReader


def register_feed_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    posters: PosterLibrary,
    enabled_sources: frozenset[str] = frozenset(),
) -> None:
    store = FeedStore(supplemental=SupplementalReader(enabled_sources))

    @app.get("/api/v1/feed")
    async def list_feed(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        items = await store.list_items(session, today=site_today())
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": [
                feed_item_payload(
                    item,
                    poster_url=visible_poster_url(item.event.poster_path, posters),
                )
                for item in items
            ],
        }
