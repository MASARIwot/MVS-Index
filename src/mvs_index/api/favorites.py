"""Public favorites catalog. Marks stay in the browser; this route only reads stored data."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.favorites.payloads import favorite_catalog_payload
from mvs_index.favorites.store import FavoriteCatalogStore


def register_favorite_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
) -> None:
    store = FavoriteCatalogStore()

    @app.get("/api/v1/favorites")
    async def list_favorites(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        catalog = await store.load(session)
        payload = favorite_catalog_payload(catalog)
        payload["as_of"] = datetime.now(UTC).isoformat()
        return payload
