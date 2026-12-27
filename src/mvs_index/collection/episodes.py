from __future__ import annotations

import logging
from datetime import datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.episodes import (
    STATUS_NAME,
    SUCCESS_STATUS_NAME,
    EpisodeStore,
    PublishedEpisode,
    as_utc,
)
from mvs_index.collection.anilist_rate_limit import AniListCooldown
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.posters import PosterCollector
from mvs_index.db.models import ServiceStatus, Title

DEFAULT_INTERVAL_SECONDS = 3600
RETRY_SECONDS = 300
POSTER_STATUS_NAME = "episode_posters"

logger = logging.getLogger(__name__)


class EpisodeProvider(Protocol):
    async def upcoming(self, now: datetime) -> list[PublishedEpisode]: ...


class EpisodeCollector:
    """Refresh the bounded upcoming episode window independently of premiere dates."""

    name = "episode_airings"

    def __init__(
        self,
        provider: EpisodeProvider,
        clock: Clock,
        store: EpisodeStore | None = None,
        interval_seconds: int = DEFAULT_INTERVAL_SECONDS,
        *,
        posters: PosterCollector | None = None,
        cooldown: AniListCooldown | None = None,
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._store = store or EpisodeStore()
        self._interval_seconds = interval_seconds
        self._posters = posters
        self._cooldown = cooldown

    async def collect(self, session: AsyncSession) -> str:
        now = self._clock.now()
        if await self._waiting(session, now):
            return "episode_airings:skipped"
        if self._cooldown is not None and await self._cooldown.active():
            return "episode_airings:skipped"
        try:
            episodes = await self._provider.upcoming(now)
        except ProviderError:
            detail = "episode_airings:0:failed:1"
            await self._remember(session, STATUS_NAME, now, detail)
            await session.commit()
            return detail

        detail = f"episode_airings:{len(episodes)}:failed:0"
        try:
            await self._store.replace(session, episodes, collected_at=now)
            await self._remember(session, STATUS_NAME, now, detail)
            await self._remember(session, SUCCESS_STATUS_NAME, now, detail)
            if self._posters is not None:
                await self._remember(session, POSTER_STATUS_NAME, now, "episode_posters:enabled")
            await session.commit()
        except Exception:
            await session.rollback()
            raise

        if self._posters is not None:
            try:
                await self._collect_posters(session, episodes, self._posters)
                await session.commit()
            except Exception:
                await session.rollback()
                logger.exception("episode poster collection failed")
        return detail

    async def _collect_posters(
        self,
        session: AsyncSession,
        episodes: list[PublishedEpisode],
        posters: PosterCollector,
    ) -> None:
        covers: dict[str, str | None] = {}
        for item in episodes:
            external_id = str(item.media_id)
            if covers.get(external_id) is None:
                covers[external_id] = item.cover_url
        if not covers:
            return
        titles = (
            (
                await session.execute(
                    select(Title).where(Title.kind == "anime", Title.external_id.in_(covers))
                )
            )
            .scalars()
            .all()
        )
        for title in titles:
            external_id = title.external_id
            if external_id is None:
                continue
            poster_path = posters.existing(external_id, title.poster_path)
            if poster_path is None:
                try:
                    poster_path = await posters.store(external_id, covers[external_id])
                except OSError:
                    logger.exception("could not store poster for AniList title %s", external_id)
                    continue
            if poster_path is not None and title.poster_path != poster_path:
                title.poster_path = poster_path

    async def _waiting(self, session: AsyncSession, now: datetime) -> bool:
        if self._interval_seconds <= 0:
            return False
        status = await session.get(ServiceStatus, STATUS_NAME)
        if status is None:
            return False
        if (
            self._posters is not None
            and (status.detail or "").endswith(":failed:0")
            and await session.get(ServiceStatus, POSTER_STATUS_NAME) is None
        ):
            # Backfill previously collected titles on the first run with poster storage.
            return False
        interval = self._interval_seconds
        if not (status.detail or "").endswith(":failed:0"):
            interval = min(RETRY_SECONDS, self._interval_seconds)
        elapsed = (now - as_utc(status.last_seen_at)).total_seconds()
        return 0 <= elapsed < interval

    async def _remember(self, session: AsyncSession, name: str, now: datetime, detail: str) -> None:
        status = await session.get(ServiceStatus, name)
        if status is None:
            session.add(ServiceStatus(name=name, last_seen_at=now, detail=detail))
        else:
            status.last_seen_at = now
            status.detail = detail
