"""Read-only database access for stored anime popularity."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist_details import anilist_id
from mvs_index.collection.mentions import (
    ANILIST_DAY_STATUS_NAME,
    ANILIST_PARTIAL_PREFIX,
    ANILIST_STATUS_NAME,
    collection_failed,
)
from mvs_index.db.models import (
    AnimeNewsItem,
    EpisodeAiring,
    MentionSnapshot,
    ServiceStatus,
    Title,
    TitleDetails,
)
from mvs_index.popularity.domain import AnimeTitle, PopularityData, Snapshot, StoredNews

POPULARITY_SOURCE = "anilist_popularity"
TRENDING_SOURCE = "anilist_trending"


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _strings(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item.strip() for item in value if isinstance(item, str) and item.strip())


def _studios(value: Any) -> tuple[tuple[int, str], ...]:
    if not isinstance(value, list):
        return ()
    result = []
    for item in value:
        if not isinstance(item, dict):
            continue
        studio_id = item.get("anilist_id")
        name = item.get("name")
        if (
            isinstance(studio_id, int)
            and not isinstance(studio_id, bool)
            and studio_id > 0
            and isinstance(name, str)
            and name.strip()
        ):
            result.append((studio_id, name.strip()))
    return tuple(result)


class SqlPopularityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def load(self, now: datetime) -> PopularityData:
        session = self._session
        # Read every table from one consistent snapshot while the worker collects.
        await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        await session.execute(text("SET TRANSACTION READ ONLY"))

        rows = (
            await session.execute(
                select(
                    Title.id,
                    Title.name_en,
                    Title.name_uk,
                    Title.external_id,
                    TitleDetails.anilist_id,
                    TitleDetails.format,
                    TitleDetails.status,
                    TitleDetails.season,
                    TitleDetails.season_year,
                    TitleDetails.episodes,
                    TitleDetails.average_score,
                    TitleDetails.genres,
                    TitleDetails.studios,
                )
                .select_from(Title)
                .outerjoin(TitleDetails, TitleDetails.title_id == Title.id)
                .where(Title.kind == "anime")
                .order_by(Title.id)
            )
        ).all()

        titles: list[AnimeTitle] = []
        for row in rows:
            expected = anilist_id(row.external_id)
            if expected is None or row.anilist_id != expected:
                titles.append(AnimeTitle(id=row.id, name_en=row.name_en, name_uk=row.name_uk))
                continue
            titles.append(
                AnimeTitle(
                    id=row.id,
                    name_en=row.name_en,
                    name_uk=row.name_uk,
                    format=row.format,
                    status=row.status,
                    season=row.season,
                    season_year=row.season_year,
                    episodes=row.episodes,
                    average_score=row.average_score,
                    genres=_strings(row.genres),
                    studios=_studios(row.studios),
                )
            )

        snapshots = (
            await session.execute(
                select(
                    MentionSnapshot.title_id,
                    MentionSnapshot.snapshot_date,
                    MentionSnapshot.source,
                    MentionSnapshot.value,
                )
                .join(Title, Title.id == MentionSnapshot.title_id)
                .where(
                    Title.kind == "anime",
                    MentionSnapshot.source.in_((POPULARITY_SOURCE, TRENDING_SOURCE)),
                )
                .order_by(MentionSnapshot.snapshot_date, MentionSnapshot.title_id)
            )
        ).all()
        popularity: list[Snapshot] = []
        trending: list[Snapshot] = []
        for row in snapshots:
            snapshot = Snapshot(row.title_id, row.snapshot_date, row.value)
            if row.source == POPULARITY_SOURCE:
                popularity.append(snapshot)
            else:
                trending.append(snapshot)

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

        airings = (
            (
                await session.execute(
                    select(EpisodeAiring.title_id)
                    .join(Title, Title.id == EpisodeAiring.title_id)
                    .where(Title.kind == "anime", EpisodeAiring.airing_at > now)
                )
            )
            .scalars()
            .all()
        )
        news = (await session.execute(select(AnimeNewsItem.id, AnimeNewsItem.headline))).all()

        return PopularityData(
            titles=tuple(titles),
            popularity=tuple(popularity),
            trending=tuple(trending),
            partial_days=frozenset(partial_days),
            upcoming_airings=tuple(title_id for title_id in airings if title_id is not None),
            news=tuple(StoredNews(row.id, row.headline) for row in news),
        )
