"""Read-only database access for stored anime popularity."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.collection_days import PartialCollectionReader
from mvs_index.collection.anilist_details import anilist_id
from mvs_index.db.models import (
    AnimeNewsItem,
    EpisodeAiring,
    MentionSnapshot,
    Title,
    TitleDetails,
)
from mvs_index.popularity.domain import (
    AnimeTitle,
    PopularityData,
    PopularityQuery,
    Snapshot,
    StoredNews,
    matching_titles,
)

POPULARITY_SOURCE = "anilist_popularity"
TRENDING_SOURCE = "anilist_trending"
HISTORY_DAYS = 90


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

    async def load(self, now: datetime, query: PopularityQuery | None = None) -> PopularityData:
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

        query = query or PopularityQuery()
        day_col = MentionSnapshot.snapshot_date
        stored = (
            select(day_col)
            .join(Title, Title.id == MentionSnapshot.title_id)
            .where(Title.kind == "anime", MentionSnapshot.source == POPULARITY_SOURCE)
        )
        recent = list(
            (await session.execute(stored.distinct().order_by(day_col.desc()).limit(HISTORY_DAYS)))
            .scalars()
        )
        latest_day = recent[0] if recent else None
        selected = query.day or latest_day
        if recent and selected < recent[-1] and len(recent) == HISTORY_DAYS:
            # An older requested day gets the window that ends on it.
            recent = (
                list(
                (
                    await session.execute(
                        stored.where(day_col <= selected)
                        .distinct()
                        .order_by(day_col.desc())
                        .limit(HISTORY_DAYS)
                    )
                ).scalars()
                )
                or recent
            )

        popularity: list[Snapshot] = []
        trending: list[Snapshot] = []
        earlier_day = None
        earlier_titles: frozenset[int] = frozenset()
        if recent:
            columns = (MentionSnapshot.title_id, day_col, MentionSnapshot.value)
            anime = (Title.kind == "anime",)
            days = list(recent)
            if len(recent) == HISTORY_DAYS:
                before = (day_col < recent[-1],)
                if query.filters:
                    ids = list(matching_titles({t.id: t for t in titles}, query.filters))
                    before += (MentionSnapshot.title_id.in_(ids),)
                earlier_day = await session.scalar(
                    stored.where(*before).order_by(day_col.desc()).limit(1)
                )
                if earlier_day is not None:
                    days.append(earlier_day)
                    earlier_titles = frozenset(
                        (
                            await session.execute(
                                select(func.distinct(MentionSnapshot.title_id))
                                .join(Title, Title.id == MentionSnapshot.title_id)
                                .where(
                                    *anime, *before, MentionSnapshot.source == POPULARITY_SOURCE
                                )
                            )
                        ).scalars()
                    )
            for source, wanted, target in (
                (POPULARITY_SOURCE, days, popularity),
                (TRENDING_SOURCE, [selected], trending),
            ):
                found = await session.execute(
                    select(*columns)
                    .join(Title, Title.id == MentionSnapshot.title_id)
                    .where(*anime, MentionSnapshot.source == source, day_col.in_(wanted))
                    .order_by(day_col, MentionSnapshot.title_id)
                )
                target.extend(Snapshot(*row) for row in found)

        partial_days = await PartialCollectionReader(session).read()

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
            latest_day=latest_day,
            earlier_day=earlier_day,
            earlier_titles=earlier_titles,
        )
