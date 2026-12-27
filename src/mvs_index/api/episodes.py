"""Public reads of stored upcoming episode airings."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, Response
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mentions import visible_poster_url
from mvs_index.calendar.episodes import (
    STATUS_NAME,
    SUCCESS_STATUS_NAME,
    EpisodeStore,
    as_utc,
    visible_window,
)
from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.models import ServiceStatus
from mvs_index.sources.reader import SupplementalReader


def register_episode_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    posters: PosterLibrary,
    enabled_sources: frozenset[str] = frozenset(),
) -> None:
    store = EpisodeStore()
    supplemental = SupplementalReader(enabled_sources)

    @app.get("/api/v1/episodes")
    async def list_episodes(
        response: Response,
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, object]:
        now = datetime.now(UTC)
        start, end = visible_window(now)
        rows = await store.upcoming(session, now)
        latest = await session.get(ServiceStatus, STATUS_NAME)
        success = await session.get(ServiceStatus, SUCCESS_STATUS_NAME)
        response.headers["Cache-Control"] = "no-store"
        items: list[dict[str, Any]] = [
            {
                "id": row.id,
                "anilist_id": row.anilist_id,
                "media_id": row.media_id,
                "title_id": row.title_id,
                "title_en": row.label_en,
                "title_uk": row.label_uk,
                "episode": row.episode,
                "airing_at": as_utc(row.airing_at).isoformat(),
                "collected_at": as_utc(row.collected_at).isoformat(),
                "poster_url": (
                    visible_poster_url(poster, posters)
                    or posters.existing_public_path(str(row.media_id))
                ),
                "source": "anilist",
                "source_name": "AniList",
                "source_url": f"https://anilist.co/anime/{row.media_id}",
            }
            for row, poster in rows
        ]
        titles = await supplemental.titles(session, now)
        for item in await supplemental.episodes(session, start, end, titles):
            title = titles[item["title_id"]]
            item["poster_url"] = visible_poster_url(title.poster_path, posters)
            if item["poster_url"] is None and title.anilist_id:
                item["poster_url"] = posters.existing_public_path(title.anilist_id)
            items.append(item)
        items.sort(key=lambda item: datetime.fromisoformat(item["airing_at"]))
        return {
            "as_of": now.isoformat(),
            "from": start.isoformat(),
            "to": end.isoformat(),
            "timezone": "Europe/Oslo",
            "source": "anilist",
            "collected_at": as_utc(success.last_seen_at).isoformat() if success else None,
            "refresh_failed": bool(latest and (latest.detail or "").endswith(":failed:1")),
            "items": items,
        }
