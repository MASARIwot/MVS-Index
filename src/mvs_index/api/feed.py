"""Public what-came-out feed. Reads stored calendar events and mapped company rows."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.feed.payloads import feed_item_payload
from mvs_index.feed.store import FeedStore


def register_feed_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
) -> None:
    store = FeedStore()

    @app.get("/api/v1/feed")
    async def list_feed(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        items = await store.list_items(session)
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": [feed_item_payload(item) for item in items],
        }
