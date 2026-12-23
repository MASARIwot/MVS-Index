from __future__ import annotations

from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist import POPULARITY_SORT, TRENDING_SORT
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import AniListMedia, AniListProvider, SteamPlayersProvider
from mvs_index.collection.posters import PosterCollector
from mvs_index.collection.store import (
    get_or_create_title,
    mapped_titles,
    titles_with_external_id,
    upsert_mention_snapshot,
)

ANIME_KIND = "anime"
GAME_KIND = "game"
SOURCE_TRENDING = "anilist_trending"
SOURCE_POPULARITY = "anilist_popularity"
SOURCE_STEAM = "steam"


def _media_id(value: str | None) -> int | None:
    if value is None or not value.isdigit():
        return None
    return int(value)


class AniListCollector:
    """Stores today's AniList trending and popularity. Earlier days are not filled."""

    name = "anilist"

    def __init__(
        self,
        provider: AniListProvider,
        clock: Clock,
        posters: PosterCollector | None = None,
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._posters = posters

    async def collect(self, session: AsyncSession) -> str:
        today = self._clock.now().date()
        stored = 0
        failed = 0
        media_by_id: dict[int, AniListMedia] = {}

        for sort in (TRENDING_SORT, POPULARITY_SORT):
            try:
                for item in await self._provider.chart(sort):
                    media_by_id[item.media_id] = item
            except ProviderError:
                failed += 1

        known_ids = [
            media_id
            for title in await titles_with_external_id(session, ANIME_KIND)
            if (media_id := _media_id(title.external_id)) is not None
            and media_id not in media_by_id
        ]
        if known_ids:
            try:
                for item in await self._provider.media_by_ids(known_ids):
                    media_by_id[item.media_id] = item
            except ProviderError:
                failed += 1

        for item in media_by_id.values():
            title = await get_or_create_title(
                session,
                ANIME_KIND,
                str(item.media_id),
                item.name_en,
                item.name_en,
            )
            await upsert_mention_snapshot(
                session, title.id, today, SOURCE_TRENDING, Decimal(item.trending)
            )
            await upsert_mention_snapshot(
                session, title.id, today, SOURCE_POPULARITY, Decimal(item.popularity)
            )
            if self._posters is not None and title.external_id:
                poster_path = await self._posters.store(title.external_id, item.cover_url)
                if poster_path is not None:
                    title.poster_path = poster_path
            stored += 2

        await session.commit()
        return f"anilist:{stored}:failed:{failed}"


class SteamCollector:
    """Stores today's Steam player counts for admin-mapped games. No backfill."""

    name = "steam"

    def __init__(self, provider: SteamPlayersProvider, clock: Clock) -> None:
        self._provider = provider
        self._clock = clock

    async def collect(self, session: AsyncSession) -> str:
        today = self._clock.now().date()
        stored = 0
        failed = 0
        # Plan and starter seed data name companies, not game titles.
        # An empty mapping therefore stores no Steam rows.
        for title in await mapped_titles(session, GAME_KIND):
            app_id = title.external_id
            if app_id is None or not app_id.isdigit():
                continue
            try:
                players = await self._provider.current_players(app_id)
            except ProviderError:
                failed += 1
                continue
            await upsert_mention_snapshot(
                session, title.id, today, SOURCE_STEAM, Decimal(players)
            )
            stored += 1
        await session.commit()
        return f"steam:{stored}:failed:{failed}"
