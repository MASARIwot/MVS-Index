from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.store import CalendarStore
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import CalendarDateProvider
from mvs_index.collection.store import get_or_create_title

ANIME_KIND = "anime"
SOURCE_ANILIST = "anilist"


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
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._store = store or CalendarStore()

    async def collect(self, session: AsyncSession) -> str:
        today = self._clock.now().date()
        try:
            dates = await self._provider.upcoming(today)
        except ProviderError:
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
        await session.commit()
        return f"calendar:{stored}:failed:0"
