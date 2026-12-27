"""Read days on which AniList collection was incomplete."""

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.mentions import (
    ANILIST_DAY_STATUS_NAME,
    ANILIST_PARTIAL_PREFIX,
    ANILIST_STATUS_NAME,
    collection_failed,
)
from mvs_index.db.models import ServiceStatus


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PartialCollectionReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def read(self) -> frozenset[date]:
        session = self._session
        partial_rows = (
            await session.execute(
                select(ServiceStatus.name).where(
                    ServiceStatus.name.startswith(ANILIST_PARTIAL_PREFIX, autoescape=True)
                )
            )
        ).scalars()
        partial_days: set[date] = set()
        for name in partial_rows:
            try:
                partial_days.add(date.fromisoformat(name.removeprefix(ANILIST_PARTIAL_PREFIX)))
            except ValueError:
                continue

        status = await session.get(ServiceStatus, ANILIST_STATUS_NAME)
        marker = await session.get(ServiceStatus, ANILIST_DAY_STATUS_NAME)
        if status is not None:
            recorded = _utc(status.last_seen_at)
            tracked = (
                marker is not None
                and _utc(marker.last_seen_at) == recorded
                and (marker.detail or "").partition("|")[2] == (status.detail or "")
            )
            if not tracked:
                if collection_failed(status.detail):
                    partial_days.add(recorded.date())
                else:
                    partial_days.discard(recorded.date())
        return frozenset(partial_days)
