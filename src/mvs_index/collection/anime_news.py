from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.ann_news import article_image_url
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import AnimeNewsHeadline, AnimeNewsProvider, TextFetcher
from mvs_index.collection.store import stored_anime_news_images, upsert_anime_news_item

IMAGE_FETCH_LIMIT = 4


class AnimeNewsCollector:
    """Stores current anime headlines. Does not backfill older news."""

    name = "anime-news"

    def __init__(self, provider: AnimeNewsProvider, fetcher: TextFetcher | None = None) -> None:
        self._provider = provider
        self._fetcher = fetcher

    async def collect(self, session: AsyncSession) -> str:
        try:
            headlines = await self._provider.headlines()
        except ProviderError:
            return "anime-news:0:failed:1"
        known_images = await stored_anime_news_images(session)
        resolved = await self._with_article_images(headlines, known_images)
        stored = 0
        for item in resolved:
            if await upsert_anime_news_item(session, item):
                stored += 1
        await session.commit()
        return f"anime-news:{stored}:failed:0"

    async def _with_article_images(
        self,
        headlines: list[AnimeNewsHeadline],
        known_images: dict[str, str],
    ) -> list[AnimeNewsHeadline]:
        if self._fetcher is None:
            return headlines
        semaphore = asyncio.Semaphore(IMAGE_FETCH_LIMIT)

        async def resolve(item: AnimeNewsHeadline) -> AnimeNewsHeadline:
            if item.image_url:
                return item
            known = known_images.get(item.url)
            if known:
                return AnimeNewsHeadline(
                    url=item.url,
                    headline=item.headline,
                    source=item.source,
                    published_at=item.published_at,
                    image_url=known,
                )
            async with semaphore:
                image_url = await article_image_url(self._fetcher, item.url)
            if image_url is None:
                return item
            return AnimeNewsHeadline(
                url=item.url,
                headline=item.headline,
                source=item.source,
                published_at=item.published_at,
                image_url=image_url,
            )

        return list(await asyncio.gather(*(resolve(item) for item in headlines)))
