from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.ports import AnimeNewsHeadline, DailyBar, NewsHeadline, PublishedFxRate
from mvs_index.db.models import (
    AnimeNewsItem,
    DailyPrice,
    FxRate,
    MentionSnapshot,
    NewsItem,
    Ticker,
    Title,
    TitleTicker,
)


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


async def stored_anime_news_images(session: AsyncSession) -> dict[str, str]:
    rows = (
        await session.execute(
            select(AnimeNewsItem.url, AnimeNewsItem.image_url).where(
                AnimeNewsItem.image_url.is_not(None)
            )
        )
    ).all()
    return {url: image_url for url, image_url in rows if image_url}


async def upsert_anime_news_item(session: AsyncSession, item: AnimeNewsHeadline) -> bool:
    """Insert one anime headline. The same link is stored once. A later image can fill in."""
    statement = (
        insert(AnimeNewsItem)
        .values(
            url=item.url,
            headline=item.headline,
            source=item.source,
            published_at=item.published_at,
            image_url=item.image_url,
        )
        .on_conflict_do_nothing(constraint="anime_news_items_url_key")
        .returning(AnimeNewsItem.id)
    )
    result = await session.execute(statement)
    inserted = result.scalar_one_or_none() is not None
    if inserted or not item.image_url:
        return inserted
    existing = await session.scalar(select(AnimeNewsItem).where(AnimeNewsItem.url == item.url))
    if existing is not None and not existing.image_url:
        existing.image_url = item.image_url
    return False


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


async def titles_with_external_id(session: AsyncSession, kind: str) -> list[Title]:
    result = await session.execute(
        select(Title)
        .where(Title.kind == kind, Title.external_id.is_not(None))
        .order_by(Title.id)
    )
    return list(result.scalars().all())


async def mapped_titles(session: AsyncSession, kind: str) -> list[Title]:
    """Titles an admin linked to a ticker. Mapping is not inferred from a public API."""
    result = await session.execute(
        select(Title)
        .join(TitleTicker, TitleTicker.title_id == Title.id)
        .where(Title.kind == kind, Title.external_id.is_not(None))
        .order_by(Title.id)
    )
    return list(result.scalars().unique().all())


async def get_or_create_title(
    session: AsyncSession,
    kind: str,
    external_id: str,
    name_en: str,
    name_uk: str,
) -> Title:
    existing = await session.scalar(
        select(Title).where(Title.kind == kind, Title.external_id == external_id)
    )
    if existing is not None:
        return existing
    title = Title(kind=kind, name_en=name_en, name_uk=name_uk, external_id=external_id)
    session.add(title)
    await session.flush()
    return title


async def upsert_mention_snapshot(
    session: AsyncSession,
    title_id: int,
    snapshot_date: date,
    source: str,
    value: Decimal,
) -> None:
    statement = insert(MentionSnapshot).values(
        title_id=title_id,
        snapshot_date=snapshot_date,
        source=source,
        value=value,
    )
    statement = statement.on_conflict_do_update(
        constraint="mention_snapshots_title_id_snapshot_date_source_key",
        set_={"value": statement.excluded.value},
    )
    await session.execute(statement)
