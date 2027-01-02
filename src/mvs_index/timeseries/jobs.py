"""Background upkeep of the shared time series."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mvs_index.analysis.collection_days import PartialCollectionReader
from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.errors import ProviderError
from mvs_index.sources.domain import retry_after, utc
from mvs_index.timeseries import aggregates, mentions
from mvs_index.timeseries.community import DailyCollector
from mvs_index.timeseries.title_state import record_title_states
from mvs_index.timeseries.wikipedia import WikipediaCollector

logger = logging.getLogger(__name__)
STATE_EVERY = timedelta(minutes=10)
PAUSE = timedelta(minutes=15)


class SeriesJobs:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        wikipedia: WikipediaCollector | None = None,
        clock: Clock | None = None,
        daily: Sequence[DailyCollector] = (),
    ) -> None:
        self._daily = tuple(daily)
        self._sessions = sessions
        self._wikipedia = wikipedia
        self._clock = clock or SystemClock()
        self._synced: date | None = None
        self._states_at: datetime | None = None
        self._paused_until: datetime | None = None
        self._aggregated_at: datetime | None = None

    async def run(self) -> None:
        now = utc(self._clock.now())
        if self._states_at is None or now >= self._states_at:
            self._states_at = now + STATE_EVERY
            try:
                async with self._sessions() as session:
                    await record_title_states(session, now.date())
                    await session.commit()
            except Exception as exc:
                logger.warning("title state history failed: %s", type(exc).__name__)
            if self._synced != now.date():
                try:
                    await self._sync(now)
                    self._synced = now.date()
                except Exception as exc:
                    logger.warning("mention series sync failed: %s", type(exc).__name__)
        await self._collect(now)
        for collector in self._daily:
            try:
                await collector.run(now)
            except Exception as exc:
                logger.warning("%s collection failed: %s", collector.source, type(exc).__name__)
        if self._aggregated_at is None or now >= self._aggregated_at:
            self._aggregated_at = now + STATE_EVERY
            try:
                async with self._sessions() as session:
                    await aggregates.refresh(session, utc(self._clock.now()))
            except Exception as exc:
                logger.warning("series aggregation failed: %s", type(exc).__name__)

    async def _collect(self, now: datetime) -> None:
        if self._wikipedia is None or (self._paused_until and now < self._paused_until):
            return
        try:
            await self._wikipedia.run(now)
        except Exception as exc:
            wait = retry_after(exc.retry_after, now) if isinstance(exc, ProviderError) else None
            self._paused_until = now + max(wait or PAUSE, timedelta(seconds=5))
            logger.warning("wikipedia collection failed: %s", type(exc).__name__)

    async def _sync(self, now: datetime) -> None:
        async with self._sessions() as session:
            partial = await PartialCollectionReader(session).read()
            await mentions.backfill(session, now, partial)
            await session.commit()
        async with self._sessions() as session:
            # One snapshot of both stores while the collector may be writing.
            await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            partial = await PartialCollectionReader(session).read()
            problems = await mentions.reconcile(session, now, partial)
            await session.commit()
        if problems:
            logger.warning("mention series mismatch: %s", ",".join(problems))
