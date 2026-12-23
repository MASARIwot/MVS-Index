from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import AnimeNewsProvider
from mvs_index.collection.store import insert_anime_news_item


class AnimeNewsCollector:
    """Stores current anime headlines. Does not backfill older news."""

    name = "anime-news"

    def __init__(self, provider: AnimeNewsProvider) -> None:
        self._provider = provider

    async def collect(self, session: AsyncSession) -> str:
        try:
            headlines = await self._provider.headlines()
        except ProviderError:
            return "anime-news:0:failed:1"
        stored = 0
        for item in headlines:
            if await insert_anime_news_item(session, item):
                stored += 1
        await session.commit()
        return f"anime-news:{stored}:failed:0"
