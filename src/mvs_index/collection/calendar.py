from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.store import CalendarStore
from mvs_index.collection.anilist_rate_limit import AniListCooldown
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import CalendarDateProvider
from mvs_index.collection.store import get_or_create_title
from mvs_index.db.models import ServiceStatus

ANIME_KIND = "anime"
SOURCE_ANILIST = "anilist"
STATUS_NAME = "calendar"
DEFAULT_INTERVAL_SECONDS = 21600


def collected_external_id(media_id: int, kind: str) -> str:
    return f"{media_id}:{kind}"


class CalendarCollector:
    """Stores upcoming AniList premieres and finales. Does not invent dates or titles."""

    name = "calendar"

    def __init__(
        self,
        provider: CalendarDateProvider,
        clock: Clock,
        store: CalendarStore | None = None,
        interval_seconds: int = DEFAULT_INTERVAL_SECONDS,
        cooldown: AniListCooldown | None = None,
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._store = store or CalendarStore()
        self._interval_seconds = interval_seconds
        self._cooldown = cooldown

    async def collect(self, session: AsyncSession) -> str:
        now = self._clock.now()
        if await self._recent_success(session, now):
            return "calendar:skipped"
        if self._cooldown is not None and await self._cooldown.active():
            return "calendar:skipped"
        today = now.date()
        try:
            dates = await self._provider.upcoming(today)
        except ProviderError:
            await self._remember(session, now, "calendar:0:failed:1")
            await session.commit()
            return "calendar:0:failed:1"

        kept: set[str] = set()
        stored = 0
        for item in dates:
            title = await get_or_create_title(
                session,
                ANIME_KIND,
                str(item.media_id),
                item.title_en[:200],
                item.title_en[:200],
            )
            external_id = collected_external_id(item.media_id, item.kind)
            await self._store.upsert_collected(
                session,
                source=SOURCE_ANILIST,
                external_id=external_id,
                event_date=item.event_date,
                kind=item.kind,
                title_en=item.title_en,
                title_uk=item.title_en,
                title_id=title.id,
            )
            kept.add(external_id)
            stored += 1

        await self._store.delete_missing_upcoming(
            session,
            source=SOURCE_ANILIST,
            today=today,
            keep_external_ids=kept,
        )
        detail = f"calendar:{stored}:failed:0"
        await self._remember(session, now, detail)
        await session.commit()
        return detail

    async def _recent_success(self, session: AsyncSession, now: datetime) -> bool:
        if self._interval_seconds <= 0:
            return False
        status = await session.get(ServiceStatus, STATUS_NAME)
        if status is None or status.detail is None or not status.detail.endswith(":failed:0"):
            return False
        last_seen = status.last_seen_at
        if last_seen.tzinfo is None:
            return False
        return (now - last_seen).total_seconds() < self._interval_seconds

    async def _remember(self, session: AsyncSession, now: datetime, detail: str) -> None:
        status = await session.get(ServiceStatus, STATUS_NAME)
        if status is None:
            session.add(ServiceStatus(name=STATUS_NAME, last_seen_at=now, detail=detail))
            return
        status.last_seen_at = now
        status.detail = detail
