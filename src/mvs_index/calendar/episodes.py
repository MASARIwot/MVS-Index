"""Bounded store of published episode airing instants."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.week import SITE_TIMEZONE, site_today
from mvs_index.collection.store import get_or_create_title
from mvs_index.db.models import EpisodeAiring, Title

VISIBLE_DAYS = 7
COLLECTION_DAYS = 9
STATUS_NAME = "episode_airings"
SUCCESS_STATUS_NAME = "episode_airings_success"


@dataclass(frozen=True)
class PublishedEpisode:
    anilist_id: int
    media_id: int
    title: str
    episode: int
    airing_at: datetime
    # A cover change between pages does not change the published airing schedule.
    cover_url: str | None = field(default=None, compare=False)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def visible_window(now: datetime) -> tuple[datetime, datetime]:
    """From now until the end of the seventh Oslo calendar day."""
    today = site_today(now)
    end_day = today + timedelta(days=VISIBLE_DAYS)
    end = datetime.combine(end_day, time.min, tzinfo=SITE_TIMEZONE).astimezone(UTC)
    return as_utc(now), end


class EpisodeStore:
    async def replace(
        self,
        session: AsyncSession,
        episodes: list[PublishedEpisode],
        *,
        collected_at: datetime,
    ) -> None:
        """Replace the bounded window inside the caller's transaction."""
        existing = {
            row.anilist_id: row
            for row in (await session.execute(select(EpisodeAiring))).scalars().all()
        }
        kept: set[int] = set()
        titles: dict[int, Title] = {}
        for item in episodes:
            title = titles.get(item.media_id)
            if title is None:
                title = await get_or_create_title(
                    session,
                    "anime",
                    str(item.media_id),
                    item.title[:200],
                    item.title[:200],
                )
                titles[item.media_id] = title
            row = existing.get(item.anilist_id)
            if row is None:
                row = EpisodeAiring(anilist_id=item.anilist_id)
                session.add(row)
            row.media_id = item.media_id
            row.title_id = title.id
            row.label_en = item.title
            row.label_uk = item.title
            row.episode = item.episode
            row.airing_at = item.airing_at
            row.collected_at = collected_at
            kept.add(item.anilist_id)

        missing = delete(EpisodeAiring)
        if kept:
            missing = missing.where(EpisodeAiring.anilist_id.not_in(kept))
        await session.execute(missing)
        await session.flush()

    async def upcoming(
        self, session: AsyncSession, now: datetime
    ) -> list[tuple[EpisodeAiring, str | None]]:
        start, end = visible_window(now)
        result = await session.execute(
            select(EpisodeAiring, Title.poster_path)
            .outerjoin(Title, Title.id == EpisodeAiring.title_id)
            .where(EpisodeAiring.airing_at > start, EpisodeAiring.airing_at < end)
            .order_by(
                EpisodeAiring.airing_at,
                EpisodeAiring.media_id,
                EpisodeAiring.episode,
                EpisodeAiring.anilist_id,
            )
        )
        return [(row, poster) for row, poster in result.all()]
