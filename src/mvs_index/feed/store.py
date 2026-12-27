"""Read stored calendar events and join mapped prices and headlines when those rows exist."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.store import CalendarStore, StoredCalendarEvent
from mvs_index.calendar.week import date_is_past, site_today
from mvs_index.db.models import DailyPrice, NewsItem, Ticker, TitleTicker
from mvs_index.feed.day import headline_matches_event_day, price_matches_event_day
from mvs_index.feed.mapping import MappedCompany, mapped_companies
from mvs_index.sources.reader import SupplementalReader


@dataclass(frozen=True)
class FeedPrice:
    session_date: date
    close: Decimal
    volume: Decimal | None
    stale: bool


@dataclass(frozen=True)
class FeedHeadline:
    headline: str
    url: str
    source: str
    published_at: datetime
    sentiment_score: Decimal | None


@dataclass(frozen=True)
class FeedCompany:
    symbol: str
    name_en: str
    name_uk: str
    currency: str
    price: FeedPrice | None
    headlines: tuple[FeedHeadline, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class FeedItem:
    event: StoredCalendarEvent
    companies: tuple[FeedCompany, ...] = field(default_factory=tuple)


class FeedStore:
    """Joins stored calendar events to stored company rows. Does not invent events or prices."""

    def __init__(
        self,
        calendar: CalendarStore | None = None,
        supplemental: SupplementalReader | None = None,
    ) -> None:
        self._calendar = calendar or CalendarStore()
        self._supplemental = supplemental

    async def list_items(
        self,
        session: AsyncSession,
        *,
        today: date | None = None,
    ) -> list[FeedItem]:
        cutoff = today or site_today()
        stored = await self._calendar.list_events(session)
        if self._supplemental is not None:
            stored = await self._supplemental.calendar_events(session, stored)
        events = [event for event in stored if date_is_past(event.event_date, cutoff)]
        if not events:
            return []

        tickers = await self._tickers(session)
        title_ticker_ids = await self._title_ticker_ids(session)
        mapped_by_event = {
            event.id: mapped_companies(
                event_ticker_id=event.ticker_id,
                event_title_id=event.title_id,
                tickers=tickers,
                title_ticker_ids=title_ticker_ids,
            )
            for event in events
        }
        ticker_ids = {
            company.ticker_id
            for companies in mapped_by_event.values()
            for company in companies
        }
        event_dates = {event.event_date for event in events}
        prices = await self._prices(session, ticker_ids, event_dates)
        headlines = await self._headlines(session, ticker_ids)

        items: list[FeedItem] = []
        for event in sorted(events, key=lambda row: (row.event_date, row.id), reverse=True):
            companies = tuple(
                self._company_row(company, event.event_date, prices, headlines)
                for company in mapped_by_event[event.id]
            )
            items.append(FeedItem(event=event, companies=companies))
        return items

    def _company_row(
        self,
        company: MappedCompany,
        event_date: date,
        prices: dict[tuple[int, date], FeedPrice],
        headlines: dict[int, list[tuple[NewsItem, FeedHeadline]]],
    ) -> FeedCompany:
        price = prices.get((company.ticker_id, event_date))
        if price is not None and not price_matches_event_day(price.session_date, event_date):
            price = None
        day_headlines = tuple(
            stored
            for item, stored in headlines.get(company.ticker_id, ())
            if headline_matches_event_day(item.published_at, event_date, company.exchange)
        )
        return FeedCompany(
            symbol=company.symbol,
            name_en=company.name_en,
            name_uk=company.name_uk,
            currency=company.currency,
            price=price,
            headlines=day_headlines,
        )

    async def _tickers(self, session: AsyncSession) -> dict[int, MappedCompany]:
        rows = (await session.execute(select(Ticker).order_by(Ticker.symbol))).scalars().all()
        return {
            ticker.id: MappedCompany(
                ticker_id=ticker.id,
                symbol=ticker.symbol,
                name_en=ticker.name_en,
                name_uk=ticker.name_uk,
                currency=ticker.currency,
                exchange=ticker.exchange,
            )
            for ticker in rows
        }

    async def _title_ticker_ids(self, session: AsyncSession) -> dict[int, tuple[int, ...]]:
        rows = (
            await session.execute(
                select(TitleTicker.title_id, TitleTicker.ticker_id).order_by(
                    TitleTicker.title_id, TitleTicker.ticker_id
                )
            )
        ).all()
        grouped: dict[int, list[int]] = {}
        for title_id, ticker_id in rows:
            grouped.setdefault(title_id, []).append(ticker_id)
        return {title_id: tuple(ticker_ids) for title_id, ticker_ids in grouped.items()}

    async def _prices(
        self,
        session: AsyncSession,
        ticker_ids: set[int],
        event_dates: set[date],
    ) -> dict[tuple[int, date], FeedPrice]:
        if not ticker_ids or not event_dates:
            return {}
        rows = (
            await session.execute(
                select(DailyPrice).where(
                    DailyPrice.ticker_id.in_(ticker_ids),
                    DailyPrice.session_date.in_(event_dates),
                )
            )
        ).scalars().all()
        return {
            (row.ticker_id, row.session_date): FeedPrice(
                session_date=row.session_date,
                close=row.close,
                volume=row.volume,
                stale=bool(row.stale),
            )
            for row in rows
        }

    async def _headlines(
        self,
        session: AsyncSession,
        ticker_ids: set[int],
    ) -> dict[int, list[tuple[NewsItem, FeedHeadline]]]:
        if not ticker_ids:
            return {}
        rows = (
            await session.execute(
                select(NewsItem)
                .where(NewsItem.ticker_id.in_(ticker_ids))
                .order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
            )
        ).scalars().all()
        grouped: dict[int, list[tuple[NewsItem, FeedHeadline]]] = {}
        for item in rows:
            grouped.setdefault(item.ticker_id, []).append(
                (
                    item,
                    FeedHeadline(
                        headline=item.headline,
                        url=item.url,
                        source=item.source,
                        published_at=item.published_at,
                        sentiment_score=item.sentiment_score,
                    ),
                )
            )
        return grouped
