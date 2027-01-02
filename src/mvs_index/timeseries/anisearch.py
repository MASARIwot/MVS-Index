"""aniSearch snapshots from whole-database exports, at most one request a day each."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import update

from mvs_index.collection.errors import HttpRateLimitError, ProviderError
from mvs_index.db.timeseries_models import TsEntity
from mvs_index.sources import anisearch as api
from mvs_index.sources.community import has_ids, match_works
from mvs_index.sources.domain import TrackedTitle, retry_after
from mvs_index.timeseries.anilist_ids import AniListIds
from mvs_index.timeseries.community import (
    LOOKUP_VERSION,
    CommunityStore,
    FetchSchedule,
    Sessions,
    StoredMatch,
    missing_counts,
)
from mvs_index.timeseries.store import get_run

logger = logging.getLogger(__name__)
MIN_WAIT = timedelta(hours=24, minutes=15)
MAPPING_EVERY = timedelta(days=7)
SLUGS_EVERY = timedelta(days=30)

Handler = Callable[[dict[str, Any], datetime], Awaitable[None]]


class _Stopped(Exception):
    pass


class AniSearchCollector:
    source = "anisearch"

    def __init__(
        self,
        sessions: Sessions,
        client: api.AniSearchClient,
        credential: str = "",
        anilist: AniListIds | None = None,
    ) -> None:
        self._anilist = anilist
        self._sessions = sessions
        self._client = client
        self._store = CommunityStore(self.source, api.work_url)
        self._schedule = FetchSchedule(sessions, self.source, credential)

    async def run(self, now: datetime) -> None:
        if await self._schedule.blocked(now):
            return
        titles, stored = await self._load(now)
        if not any(has_ids(t, api.PROVIDERS) or (self._anilist and t.anilist_id) for t in titles):
            return
        try:
            if await self._mapping_ready(stored, now):
                await self._fetch(api.ASSOCIATED, "mapping", now, self._map)
            if not await self._mapped(now):
                return
            await self._fetch(api.RATINGS, "collect", now, self._collect)
            await self._fetch(api.SLUGS, "links", now, self._link)
        except _Stopped:
            return

    async def _mapping_ready(self, stored: dict[int, StoredMatch], now: datetime) -> bool:
        """Load AniList IDs before spending the daily mapping request."""
        schedule = await self._schedule.get(api.ASSOCIATED)
        if (
            schedule is not None
            and schedule.last_attempt_at is not None
            and any(m.outdated for m in stored.values())
            and await self._schedule.claim(f"remap-{LOOKUP_VERSION}", now, timedelta(days=3650))
        ):
            earliest = min(schedule.next_allowed_at, schedule.last_attempt_at + MIN_WAIT)
            await self._schedule.postpone(api.ASSOCIATED, earliest)
            schedule = await self._schedule.get(api.ASSOCIATED)
        if schedule is not None and now < schedule.next_allowed_at:
            return False
        if self._anilist is not None and not await self._anilist.refresh(now):
            return False
        titles, _ = await self._load(now)
        return any(has_ids(title, api.PROVIDERS) for title in titles)

    async def _load(self, now: datetime) -> tuple[list[TrackedTitle], dict[int, StoredMatch]]:
        async with self._sessions() as session:
            return await self._store.load(session, now)

    async def _mapped(self, now: datetime) -> list[str]:
        _, stored = await self._load(now)
        return sorted({m.match.value for m in stored.values() if m.match.value})

    async def _fetch(self, endpoint: str, kind: str, now: datetime, handle: Handler) -> None:
        if not await self._schedule.claim(endpoint, now, MIN_WAIT):
            return
        try:
            await handle(await self._client.export(endpoint), now)
        except ProviderError as exc:
            await self._fail(kind, now, exc)
            raise _Stopped from None

    async def _fail(self, kind: str, now: datetime, exc: ProviderError) -> None:
        status = exc.status_code
        reason = f"HTTP {status}" if status else str(exc)
        earliest = now + MIN_WAIT
        if isinstance(exc, HttpRateLimitError) and status == 429:
            wait = retry_after(exc.retry_after, now) or MIN_WAIT
            await self._schedule.pause(max(earliest, now + wait))
        elif isinstance(exc, api.SchemaError) or (status and 400 <= status < 500):
            await self._schedule.disable(earliest, reason)
            reason = f"disabled: {reason}"
        logger.warning("anisearch %s failed: %s", kind, reason)
        async with self._sessions() as session:
            await self._store.record(session, kind, now, 0, 0, error=reason)
            await session.commit()

    async def _map(self, export: dict[str, Any], now: datetime) -> None:
        works = api.parse_associated(export)
        titles, _ = await self._load(now)
        matches = match_works(titles, works, api.PROVIDERS)
        mapped = sum(1 for m in matches.values() if m.value)
        async with self._sessions() as session:
            await self._store.save_matches(session, titles, matches, now)
            await self._store.record(
                session, "mapping", now, len(titles), mapped, missing_counts(matches.values())
            )
            await session.commit()
        await self._schedule.postpone(api.ASSOCIATED, now + MAPPING_EVERY)

    async def _collect(self, export: dict[str, Any], now: datetime) -> None:
        titles, stored = await self._load(now)
        matches = [stored[t.id].match if t.id in stored else None for t in titles]
        wanted = [m.value for m in matches if m and m.value]
        works = api.parse_ratings(export, wanted)
        missing = missing_counts(matches)
        missing["not_in_source"] = len(wanted) - len(works)
        async with self._sessions() as session:
            run = await get_run(session, self.source, "collect", now.date(), now)
            await self._store.save_values(session, run.id, works, now)
            await self._store.record(session, "collect", now, len(titles), len(works), missing)
            await session.commit()

    async def _link(self, export: dict[str, Any], now: datetime) -> None:
        wanted = await self._mapped(now)
        slugs = api.parse_slugs(export, wanted)
        async with self._sessions() as session:
            for key, slug in slugs.items():
                await session.execute(
                    update(TsEntity)
                    .where(TsEntity.source == self.source, TsEntity.external_key == key)
                    .values(url=api.work_url(key, slug))
                )
            await self._store.record(session, "links", now, len(wanted), len(slugs))
            await session.commit()
        await self._schedule.postpone(api.SLUGS, now + SLUGS_EVERY)
