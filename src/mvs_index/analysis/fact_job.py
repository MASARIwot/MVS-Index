from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.facts import PricePoint, ScoredHeadline, compute_fact
from mvs_index.analysis.index_job import IndexJob
from mvs_index.analysis.trading_day import get_exchange
from mvs_index.db.models import DailyPrice, NewsItem, Ticker, TickerFact


class FactJob:
    """Stores checkable facts for each ticker's latest session."""

    def __init__(self, index_job: IndexJob | None = None) -> None:
        self._index_job = index_job or IndexJob()

    async def run(self, session: AsyncSession) -> str:
        tickers = (
            await session.execute(select(Ticker).where(Ticker.active.is_(True)).order_by(Ticker.symbol))
        ).scalars().all()
        stored = 0
        for ticker in tickers:
            prices = (
                await session.execute(
                    select(DailyPrice)
                    .where(DailyPrice.ticker_id == ticker.id)
                    .order_by(DailyPrice.session_date)
                )
            ).scalars().all()
            if not prices:
                continue
            news = (
                await session.execute(select(NewsItem).where(NewsItem.ticker_id == ticker.id))
            ).scalars().all()
            try:
                exchange = get_exchange(ticker.exchange)
            except KeyError:
                continue
            latest = prices[-1].session_date
            index_day = await self._index_job.day_change_on(session, latest)
            fact = compute_fact(
                [
                    PricePoint(price.session_date, price.close, price.volume)
                    for price in prices
                ],
                [
                    ScoredHeadline(item.published_at, item.sentiment_score)
                    for item in news
                ],
                exchange,
                index_day_change=index_day,
            )
            if fact is None:
                continue
            statement = insert(TickerFact).values(
                ticker_id=ticker.id,
                session_date=fact.session_date,
                close=fact.close,
                volume=fact.volume,
                day_change=fact.day_change,
                period_change=fact.period_change,
                period_sessions=fact.period_sessions,
                news_sentiment=fact.news_sentiment,
                news_headline_count=fact.news_headline_count,
                vs_index=fact.vs_index,
            )
            statement = statement.on_conflict_do_update(
                constraint="ticker_facts_ticker_id_session_date_key",
                set_={
                    "close": statement.excluded.close,
                    "volume": statement.excluded.volume,
                    "day_change": statement.excluded.day_change,
                    "period_change": statement.excluded.period_change,
                    "period_sessions": statement.excluded.period_sessions,
                    "news_sentiment": statement.excluded.news_sentiment,
                    "news_headline_count": statement.excluded.news_headline_count,
                    "vs_index": statement.excluded.vs_index,
                },
            )
            await session.execute(statement)
            stored += 1
        await session.commit()
        return f"facts:{stored}"
