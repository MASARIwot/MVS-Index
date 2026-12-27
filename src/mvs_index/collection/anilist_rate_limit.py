from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Protocol, TypeVar

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import AniListCooldownError, HttpRateLimitError, ProviderError
from mvs_index.collection.ports import BytesFetcher, JsonPoster
from mvs_index.db.models import ServiceStatus

logger = logging.getLogger(__name__)

COOLDOWN_STATUS_NAME = "anilist_cooldown"
DEFAULT_COOLDOWN_SECONDS = 60
T = TypeVar("T")


def utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def retry_deadline(header: str | None, now: datetime) -> datetime:
    """Parse Retry-After as delay seconds or an HTTP date; default to one minute."""
    fallback = now + timedelta(seconds=DEFAULT_COOLDOWN_SECONDS)
    if header is None:
        return fallback
    value = header.strip()
    if not value:
        return fallback
    try:
        if re.fullmatch(r"[0-9]+", value):
            return now + timedelta(seconds=int(value))
        parsed = parsedate_to_datetime(value)
        return max(now, utc(parsed))
    except (ValueError, TypeError, OverflowError):
        return fallback


class CooldownStore(Protocol):
    async def load(self) -> datetime | None: ...

    async def save(self, until: datetime) -> None: ...


class PostgresCooldownStore:
    """Commits the cooldown independently so collector rollbacks cannot erase it."""

    def __init__(self, sessions: Callable[[], async_sessionmaker[AsyncSession]]) -> None:
        self._sessions = sessions

    async def load(self) -> datetime | None:
        async with self._sessions()() as session:
            status = await session.get(ServiceStatus, COOLDOWN_STATUS_NAME)
            return utc(status.last_seen_at) if status is not None else None

    async def save(self, until: datetime) -> None:
        statement = insert(ServiceStatus).values(
            name=COOLDOWN_STATUS_NAME,
            last_seen_at=until,
            detail="anilist:rate_limited:429",
        )
        statement = statement.on_conflict_do_update(
            index_elements=[ServiceStatus.name],
            set_={
                "last_seen_at": statement.excluded.last_seen_at,
                "detail": statement.excluded.detail,
            },
            where=ServiceStatus.last_seen_at < statement.excluded.last_seen_at,
        )
        async with self._sessions()() as session:
            await session.execute(statement)
            await session.commit()


class AniListCooldown:
    """One cooldown shared by every collector that requests AniList data."""

    def __init__(self, store: CooldownStore, clock: Clock) -> None:
        self._store = store
        self._clock = clock
        self._lock = asyncio.Lock()
        self._until: datetime | None = None

    async def active(self) -> bool:
        stored = await self._store.load()
        deadlines = [deadline for deadline in (stored, self._until) if deadline is not None]
        return bool(deadlines) and self._clock.now() < max(deadlines)

    async def execute(self, collector: str, request: Callable[[], Awaitable[T]]) -> T:
        async with self._lock:
            if await self.active():
                raise AniListCooldownError("anilist requests are paused by rate-limit cooldown")
            try:
                return await request()
            except HttpRateLimitError as exc:
                until = retry_deadline(exc.retry_after, utc(self._clock.now()))
                self._until = until
                logger.warning(
                    "AniList rate limited collector=%s status=429 retry_at=%s",
                    collector,
                    until.isoformat(),
                )
                await self._store.save(until)
                raise AniListCooldownError("anilist returned HTTP 429") from None
            except ProviderError as exc:
                logger.warning(
                    "AniList request failed collector=%s status=%s",
                    collector,
                    exc.status_code if exc.status_code is not None else "unavailable",
                )
                exc.logged = True
                raise


class AniListTransport(JsonPoster, BytesFetcher, Protocol):
    """HTTP operations used by AniList collectors."""


class AniListRateLimitedClient:
    """Applies the shared cooldown and identifies the collector in logs."""

    def __init__(self, transport: AniListTransport, cooldown: AniListCooldown, collector: str):
        self._transport = transport
        self._cooldown = cooldown
        self._collector = collector

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        return await self._cooldown.execute(
            self._collector, lambda: self._transport.post_json(url, payload)
        )

    async def get_bytes(self, url: str) -> bytes:
        return await self._cooldown.execute(self._collector, lambda: self._transport.get_bytes(url))
