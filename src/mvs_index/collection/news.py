from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import NewsProvider
from mvs_index.collection.store import active_tickers, insert_news_item
from mvs_index.db.models import CollectionSetting


class NewsCollector:
    """Stores current Yahoo headlines. Does not backfill older news."""

    name = "news"

    def __init__(self, provider: NewsProvider) -> None:
        self._provider = provider

    async def collect(self, session: AsyncSession) -> str:
        settings = {
            row.exchange: row
            for row in (await session.execute(select(CollectionSetting))).scalars().all()
        }
        stored = 0
        failed = 0
        for ticker in await active_tickers(session):
            setting = settings.get(ticker.exchange)
            if setting is not None and not setting.enabled:
                continue
            try:
                headlines = await self._provider.headlines(ticker.symbol)
            except ProviderError:
                failed += 1
                continue
            for item in headlines:
                if await insert_news_item(session, ticker.id, item):
                    stored += 1
        await session.commit()
        return f"news:{stored}:failed:{failed}"
