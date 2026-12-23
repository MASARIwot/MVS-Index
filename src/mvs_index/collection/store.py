from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.ports import DailyBar, NewsHeadline, PublishedFxRate
from mvs_index.db.models import DailyPrice, FxRate, NewsItem, Ticker


async def upsert_daily_bar(session: AsyncSession, ticker_id: int, bar: DailyBar) -> None:
    statement = insert(DailyPrice).values(
        ticker_id=ticker_id,
        session_date=bar.session_date,
        open=bar.open,
        high=bar.high,
        low=bar.low,
        close=bar.close,
        volume=bar.volume,
        stale=False,
    )
    statement = statement.on_conflict_do_update(
        constraint="daily_prices_ticker_id_session_date_key",
        set_={
            "open": statement.excluded.open,
            "high": statement.excluded.high,
            "low": statement.excluded.low,
            "close": statement.excluded.close,
            "volume": statement.excluded.volume,
            "stale": False,
        },
    )
    await session.execute(statement)


async def upsert_fx_rate(session: AsyncSession, quote: PublishedFxRate) -> None:
    statement = insert(FxRate).values(
        base=quote.base,
        quote=quote.quote,
        rate_date=quote.rate_date,
        rate=quote.rate,
        source=quote.source,
        stale_from=None,
    )
    statement = statement.on_conflict_do_update(
        constraint="fx_rates_base_quote_rate_date_key",
        set_={
            "rate": statement.excluded.rate,
            "source": statement.excluded.source,
            "stale_from": None,
        },
    )
    await session.execute(statement)


async def insert_news_item(session: AsyncSession, ticker_id: int, item: NewsHeadline) -> bool:
    """Insert one headline. The same link for the same ticker is stored once."""
    statement = (
        insert(NewsItem)
        .values(
            ticker_id=ticker_id,
            url=item.url,
            headline=item.headline,
            source=item.source,
            published_at=item.published_at,
        )
        .on_conflict_do_nothing(constraint="news_items_url_ticker_id_key")
        .returning(NewsItem.id)
    )
    result = await session.execute(statement)
    return result.scalar_one_or_none() is not None


async def last_price_date(session: AsyncSession, ticker_id: int) -> date | None:
    result = await session.execute(
        select(DailyPrice.session_date)
        .where(DailyPrice.ticker_id == ticker_id)
        .order_by(DailyPrice.session_date.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def last_fx_date(session: AsyncSession, base: str, quote: str) -> date | None:
    result = await session.execute(
        select(FxRate.rate_date)
        .where(FxRate.base == base, FxRate.quote == quote)
        .order_by(FxRate.rate_date.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def fx_series(session: AsyncSession, base: str, quote: str) -> dict[date, Decimal]:
    rows = (
        await session.execute(
            select(FxRate.rate_date, FxRate.rate).where(FxRate.base == base, FxRate.quote == quote)
        )
    ).all()
    return {row.rate_date: row.rate for row in rows}


async def active_tickers(session: AsyncSession) -> list[Ticker]:
    result = await session.execute(select(Ticker).where(Ticker.active.is_(True)).order_by(Ticker.symbol))
    return list(result.scalars().all())
