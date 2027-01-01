"""Schedule supplemental collection with independent provider failures and cooldowns."""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.errors import HttpRateLimitError, ProviderError
from mvs_index.collection.posters import PosterLibrary, fallback_poster
from mvs_index.db.models import Title
from mvs_index.db.source_models import SourceCollection, SourcePoster, SourceStatus
from mvs_index.sources.base import FetchContext, SourceProvider
from mvs_index.sources.domain import TrackedTitle, retry_after, utc
from mvs_index.sources.identifiers import IdentifierRepository
from mvs_index.sources.japanese_storage import load_matching_context
from mvs_index.sources.mapping import FribbProvider
from mvs_index.sources.mikai import CACHE_KEY
from mvs_index.sources.mikai_storage import MikaiStorage
from mvs_index.sources.registration import ClientRegistry
from mvs_index.sources.storage import SourceStorage
from mvs_index.timeseries import mikai as mikai_series

logger = logging.getLogger(__name__)


class SupplementalRunner:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        providers: list[SourceProvider],
        posters: PosterLibrary,
        *,
        enabled: frozenset[str] = frozenset(),
        clock: Clock | None = None,
        provider_budget_seconds: float = 60.0,
        jitter: bool = True,
    ) -> None:
        self._sessions = sessions
        self._providers = providers
        self._posters = posters
        self._enabled = enabled
        self._clock = clock or SystemClock()
        self._budget = provider_budget_seconds
        self._jitter = jitter
        self._storage = SourceStorage(posters)
        self._identifiers = IdentifierRepository()
        self._registry = ClientRegistry(sessions)
        self._series_synced = None

    def _now(self) -> datetime:
        return utc(self._clock.now())

    async def run(self) -> dict[str, str]:
        outcomes: dict[str, str] = {}
        try:
            await self._maintenance()
        except Exception as exc:
            logger.warning("supplemental maintenance failed: %s", type(exc).__name__)

        await self._sync_series()

        for provider in self._providers:
            try:
                outcomes[provider.name] = await self._run_provider(provider)
            except Exception as exc:
                logger.warning(
                    "supplemental collection failed provider=%s error=%s",
                    provider.name,
                    type(exc).__name__,
                )
                outcomes[provider.name] = "failed"
                try:
                    await self._failure(provider, [], exc)
                except Exception as record_exc:
                    logger.warning(
                        "supplemental failure could not be recorded provider=%s error=%s",
                        provider.name,
                        type(record_exc).__name__,
                    )
        return outcomes

    async def _sync_series(self) -> None:
        """Copy legacy Mikai snapshots and reconcile, at start and once per UTC day."""
        now = self._now()
        if self._series_synced == now.date():
            return
        if not any(provider.stores_mikai for provider in self._providers):
            return
        try:
            async with self._sessions() as session:
                await mikai_series.backfill(session, now)
                mismatched = await mikai_series.reconcile(session, now)
                await session.commit()
            if mismatched:
                logger.warning("mikai series mismatch metrics=%s", ",".join(mismatched))
            self._series_synced = now.date()
        except Exception as exc:
            logger.warning("mikai series sync failed: %s", type(exc).__name__)

    async def _maintenance(self) -> None:
        now = self._now()
        async with self._sessions() as session:
            titles = await self._identifiers.load(session, now, self._enabled)
            await self._storage.sync_local(session, titles, now)
            obsolete = await self._storage.cleanup(session, now, self._enabled)
            await session.commit()
        self._delete_files(obsolete)

        # Remove fallback files left behind by deleted titles or interrupted writes.
        async with self._sessions() as session:
            referenced = set((await session.execute(select(SourcePoster.path))).scalars())
            referenced.update(
                path
                for path in (
                    await session.execute(
                        select(Title.poster_path).where(Title.poster_path.is_not(None))
                    )
                ).scalars()
                if path
            )
        orphans = [
            path
            for path in self._posters.fallback_files()
            if path not in referenced and fallback_poster(path) is not None
        ]
        self._delete_files(orphans)

    def _delete_files(self, paths: list[str]) -> None:
        for path in paths:
            try:
                self._posters.delete_fallback(path)
            except OSError:
                logger.warning("could not delete an obsolete fallback poster")

    async def _due(self, provider: SourceProvider) -> list[TrackedTitle]:
        now = self._now()
        async with self._sessions() as session:
            titles = await self._identifiers.load(session, now, self._enabled)
            states = {
                row.title_id: row
                for row in (
                    await session.execute(
                        select(SourceCollection).where(SourceCollection.collector == provider.name)
                    )
                ).scalars()
            }
            if provider.stores_japanese:
                titles = await load_matching_context(session, titles)
            due: list[TrackedTitle] = []
            for title in titles:
                if not provider.applicable(title):
                    continue
                state = states.get(title.id)
                if (
                    state is None
                    or state.mapping_key != provider.mapping_key(title)
                    or utc(state.next_refresh_at) <= now
                ):
                    due.append(title)
            return due

    async def _context(self, provider: SourceProvider, batch: list[TrackedTitle]) -> FetchContext:
        context = FetchContext(self._now())
        if provider.stores_mikai:
            async with self._sessions() as session:
                context.extra[CACHE_KEY] = await MikaiStorage().validators(session, batch)
        return context

    async def _run_provider(self, provider: SourceProvider) -> str:
        async with self._sessions() as session:
            status = await session.get(SourceStatus, provider.name)
            if (
                status is not None
                and status.cooldown_until is not None
                and utc(status.cooldown_until) > self._now()
            ):
                return "cooldown"

        due = await self._due(provider)
        if not due:
            return "skipped"
        await self._registry.ensure(provider, self._now())
        started = time.monotonic()
        processed = 0
        try:
            for offset in range(0, len(due), provider.batch_size):
                batch = due[offset : offset + provider.batch_size]
                try:
                    results = await provider.fetch(batch, await self._context(provider, batch))
                    now = self._now()
                    interval = provider.refresh_interval
                    if self._jitter:
                        interval += timedelta(
                            seconds=random.uniform(0, min(3600, interval.total_seconds() * 0.05))
                        )
                    if provider.stores_mikai:
                        next_refresh = mikai_series.next_refresh(now)
                    else:
                        next_refresh = now + interval
                    async with self._sessions() as session:
                        obsolete = await self._storage.save(
                            session, provider, batch, results, now, next_refresh
                        )
                        if provider.stores_mikai:
                            remaining = [title.id for title in due[offset + len(batch) :]]
                            await mikai_series.record_collection(session, now, remaining)
                            if not remaining:
                                await mikai_series.reconcile(session, now)
                        status = await session.get(SourceStatus, provider.name)
                        if status is None:
                            status = SourceStatus(provider=provider.name, failures=0)
                            session.add(status)
                        status.cooldown_until = None
                        status.failures = 0
                        status.last_success_at = now
                        status.last_attempt_at = now
                        status.last_error = None
                        await session.commit()
                    self._delete_files(obsolete)
                    processed += len(batch)
                except Exception as exc:
                    await self._failure(provider, batch, exc)
                    if provider.stores_mikai:
                        async with self._sessions() as session:
                            await mikai_series.record_collection(
                                session,
                                self._now(),
                                [title.id for title in due[offset:]],
                                type(exc).__name__,
                            )
                            await session.commit()
                    logger.warning(
                        "supplemental collection failed provider=%s error=%s status=%s",
                        provider.name,
                        type(exc).__name__,
                        exc.status_code if isinstance(exc, ProviderError) else None,
                    )
                    return "failed"
                if time.monotonic() - started >= self._budget:
                    break
        finally:
            if isinstance(provider, FribbProvider) and processed == len(due):
                provider.release()
        return f"collected:{processed}"

    async def _failure(
        self,
        provider: SourceProvider,
        batch: list[TrackedTitle],
        exc: Exception,
    ) -> None:
        now = self._now()
        async with self._sessions() as session:
            status = await session.get(SourceStatus, provider.name)
            if status is None:
                status = SourceStatus(provider=provider.name, failures=0)
                session.add(status)
            failures = (status.failures or 0) + 1
            delay = timedelta(minutes=min(15 * (2 ** min(failures - 1, 6)), 24 * 60))
            if self._jitter:
                delay += timedelta(seconds=random.uniform(0, 60))
            if isinstance(exc, HttpRateLimitError):
                requested = retry_after(exc.retry_after, now)
                if requested is not None and requested > delay:
                    delay = requested
            if isinstance(exc, ProviderError) and exc.status_code in (400, 401, 403):
                delay = max(delay, timedelta(hours=6))
            status.failures = failures
            status.cooldown_until = now + delay
            status.last_attempt_at = now
            status.last_error = type(exc).__name__[:120]

            # A persistent error for one batch should not prevent other titles
            # from being collected after the provider recovers.
            if batch and not isinstance(exc, HttpRateLimitError):
                existing = set(
                    (
                        await session.execute(
                            select(Title.id)
                            .where(Title.id.in_([title.id for title in batch]))
                            .order_by(Title.id)
                            .with_for_update(read=True, key_share=True)
                        )
                    ).scalars()
                )
                for title in batch:
                    if title.id in existing:
                        await self._storage.schedule(
                            session, provider, title, now + delay, "failed"
                        )
            await session.commit()
