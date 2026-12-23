from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import NewsItem, Ticker

DEFAULT_HEADLINE_LIMIT = 50


async def latest_news_payloads(
    session: AsyncSession,
    limit: int = DEFAULT_HEADLINE_LIMIT,
) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(NewsItem, Ticker.symbol)
            .join(Ticker, Ticker.id == NewsItem.ticker_id)
            .order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "symbol": symbol,
            "headline": item.headline,
            "url": item.url,
            "source": item.source,
            "published_at": item.published_at.isoformat(),
            "sentiment_score": None if item.sentiment_score is None else str(item.sentiment_score),
            "sentiment_reason": item.sentiment_reason,
        }
        for item, symbol in rows
    ]
