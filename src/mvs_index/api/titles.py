"""Public read of one stored title page."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.titles import title_page_payload
from mvs_index.collection.posters import PosterLibrary


def register_title_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    posters: PosterLibrary,
    enabled_sources: frozenset[str] = frozenset(),
) -> None:
    @app.get("/api/v1/titles/{title_id}")
    async def get_title(
        title_id: int,
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, object]:
        payload = await title_page_payload(
            session, title_id, posters=posters, enabled_sources=enabled_sources
        )
        if payload is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Title not found")
        payload["as_of"] = datetime.now(UTC).isoformat()
        return payload
