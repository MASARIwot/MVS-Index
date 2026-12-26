from __future__ import annotations

from datetime import datetime
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.episodes import (
    STATUS_NAME,
    SUCCESS_STATUS_NAME,
    EpisodeStore,
    PublishedEpisode,
    as_utc,
)
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import ProviderError
from mvs_index.db.models import ServiceStatus

DEFAULT_INTERVAL_SECONDS = 3600
RETRY_SECONDS = 300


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
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._store = store or EpisodeStore()
        self._interval_seconds = interval_seconds

    async def collect(self, session: AsyncSession) -> str:
        now = self._clock.now()
        if await self._waiting(session, now):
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
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        return detail

    async def _waiting(self, session: AsyncSession, now: datetime) -> bool:
        if self._interval_seconds <= 0:
            return False
        status = await session.get(ServiceStatus, STATUS_NAME)
        if status is None:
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
