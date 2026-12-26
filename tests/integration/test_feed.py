from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from mvs_index.calendar.draft import CalendarDraft
from mvs_index.calendar.store import CalendarStore
from mvs_index.calendar.week import site_today
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.companies.draft import TitleLinkDraft
from mvs_index.companies.store import CompanyStore
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import CalendarEvent, DailyPrice, NewsItem, Ticker, Title, TitleTicker
from mvs_index.feed.store import FeedStore

pytestmark = pytest.mark.integration

EVENT_DAY = date(2026, 4, 5)
OTHER_DAY = date(2026, 4, 4)
NINTENDO_URL = "https://finance.yahoo.com/news/nintendo-feed-day.html"
NINTENDO_OTHER_URL = "https://finance.yahoo.com/news/nintendo-feed-other.html"
SONY_URL = "https://finance.yahoo.com/news/sony-feed-day.html"


async def _ticker_id(session, symbol: str) -> int:
    ticker = await session.scalar(select(Ticker).where(Ticker.symbol == symbol))
    assert ticker is not None
    return ticker.id


async def _reset_feed(session) -> Title:
    await session.execute(delete(CalendarEvent))
    await session.execute(delete(TitleTicker))
    await session.execute(
        delete(NewsItem).where(
            NewsItem.url.in_((NINTENDO_URL, NINTENDO_OTHER_URL, SONY_URL))
        )
    )
    await session.execute(
        delete(DailyPrice).where(DailyPrice.session_date.in_((EVENT_DAY, OTHER_DAY)))
    )
    await session.commit()
    await seed_collection_defaults(session)
    title = await session.scalar(
        select(Title).where(Title.kind == "anime", Title.external_id == "feed-1")
    )
    if title is None:
        title = Title(
            kind="anime",
            name_en="Feed Anime",
            name_uk="Feed Anime",
            external_id="feed-1",
        )
        session.add(title)
        await session.commit()
        await session.refresh(title)
    return title


async def _store_price(session, symbol: str, session_date: date, close: str) -> None:
    session.add(
        DailyPrice(
            ticker_id=await _ticker_id(session, symbol),
            session_date=session_date,
            close=Decimal(close),
            volume=Decimal("1000"),
            stale=False,
        )
    )


async def _store_headline(
    session,
    symbol: str,
    url: str,
    headline: str,
    published_at: datetime,
) -> None:
    session.add(
        NewsItem(
            ticker_id=await _ticker_id(session, symbol),
            url=url,
            headline=headline,
            source="Reuters",
            published_at=published_at,
        )
    )


@pytest.mark.asyncio
async def test_empty_calendar_makes_an_empty_feed(api_client: AsyncClient) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_feed(session)

    calendar = await api_client.get("/api/v1/calendar")
    feed = await api_client.get("/api/v1/feed")
    assert calendar.status_code == 200
    assert feed.status_code == 200
    assert calendar.json()["items"] == []
    assert feed.json()["items"] == []
    assert "as_of" in feed.json()


@pytest.mark.asyncio
async def test_unmapped_event_stays_without_invented_company_or_price(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    store = CalendarStore()
    async with factory() as session:
        title = await _reset_feed(session)
        await _store_price(session, "7974.T", EVENT_DAY, "8500")
        await _store_headline(
            session,
            "7974.T",
            NINTENDO_URL,
            "Nintendo news on the event day",
            datetime(2026, 4, 5, 3, 0, tzinfo=UTC),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=EVENT_DAY,
                kind="premiere",
                title_en="Unmapped premiere",
                title_id=title.id,
            ),
        )
        await session.commit()

    response = await api_client.get("/api/v1/feed")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["title_en"] == "Unmapped premiere"
    assert items[0]["related_title"] == "Feed Anime"
    assert items[0]["symbol"] is None
    assert items[0]["companies"] == []


@pytest.mark.asyncio
async def test_event_ticker_joins_that_day_price_and_headlines(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    store = CalendarStore()
    async with factory() as session:
        await _reset_feed(session)
        await _store_price(session, "7974.T", EVENT_DAY, "8500.5")
        await _store_price(session, "7974.T", OTHER_DAY, "8400")
        await _store_headline(
            session,
            "7974.T",
            NINTENDO_URL,
            "Nintendo announces a new season",
            datetime(2026, 4, 5, 3, 0, tzinfo=UTC),
        )
        await _store_headline(
            session,
            "7974.T",
            NINTENDO_OTHER_URL,
            "Nintendo headline from another day",
            datetime(2026, 4, 4, 3, 0, tzinfo=UTC),
        )
        await _store_headline(
            session,
            "6758.T",
            SONY_URL,
            "Sony headline must stay off this event",
            datetime(2026, 4, 5, 3, 0, tzinfo=UTC),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=EVENT_DAY,
                kind="premiere",
                title_en="Season premiere",
                symbol="7974.T",
            ),
        )
        await session.commit()
        stored = await FeedStore().list_items(session)

    response = await api_client.get("/api/v1/feed")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    company = items[0]["companies"][0]
    assert company["symbol"] == "7974.T"
    assert company["price"]["session_date"] == "2026-04-05"
    assert company["price"]["close"] == "8500.500000"
    assert [row["headline"] for row in company["headlines"]] == [
        "Nintendo announces a new season"
    ]
    assert stored[0].companies[0].price is not None
    assert stored[0].companies[0].price.close == Decimal("8500.500000")


@pytest.mark.asyncio
async def test_title_mapping_joins_company_without_using_unmapped_titles(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    calendar = CalendarStore()
    companies = CompanyStore()
    async with factory() as session:
        title = await _reset_feed(session)
        await _store_price(session, "6758.T", EVENT_DAY, "3200")
        await _store_headline(
            session,
            "6758.T",
            SONY_URL,
            "Sony headline on the mapped day",
            datetime(2026, 4, 5, 4, 0, tzinfo=UTC),
        )
        await companies.map_title(
            session,
            TitleLinkDraft.from_fields(title_id=title.id, symbol="6758.T"),
        )
        await calendar.create(
            session,
            CalendarDraft.from_fields(
                event_date=EVENT_DAY,
                kind="season_finale",
                title_en="Season finale",
                title_id=title.id,
            ),
        )
        await session.commit()

    response = await api_client.get("/api/v1/feed")
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["symbol"] is None
    assert items[0]["companies"][0]["symbol"] == "6758.T"
    assert items[0]["companies"][0]["price"]["close"] == "3200.000000"
    assert items[0]["companies"][0]["headlines"][0]["headline"] == "Sony headline on the mapped day"


@pytest.mark.asyncio
async def test_missing_day_rows_leave_price_and_headlines_empty(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    store = CalendarStore()
    async with factory() as session:
        await _reset_feed(session)
        await _store_price(session, "7974.T", OTHER_DAY, "8400")
        await _store_headline(
            session,
            "7974.T",
            NINTENDO_OTHER_URL,
            "Nintendo headline from another day",
            datetime(2026, 4, 4, 3, 0, tzinfo=UTC),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=EVENT_DAY,
                kind="studio_announcement",
                title_en="Studio announcement",
                symbol="7974.T",
            ),
        )
        await session.commit()

    response = await api_client.get("/api/v1/feed")
    company = response.json()["items"][0]["companies"][0]
    assert company["symbol"] == "7974.T"
    assert company["price"] is None
    assert company["headlines"] == []


@pytest.mark.asyncio
async def test_feed_lists_only_events_whose_stored_date_is_already_past(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    store = CalendarStore()
    today = site_today()
    async with factory() as session:
        await _reset_feed(session)
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=today - timedelta(days=1),
                kind="premiere",
                title_en="Already out",
            ),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=today,
                kind="premiere",
                title_en="Out today",
            ),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=today + timedelta(days=1),
                kind="season_finale",
                title_en="Still upcoming",
            ),
        )
        await session.commit()

    calendar = await api_client.get("/api/v1/calendar")
    feed = await api_client.get("/api/v1/feed")
    assert calendar.status_code == 200
    assert feed.status_code == 200
    assert [item["title_en"] for item in calendar.json()["items"]] == [
        "Already out",
        "Out today",
        "Still upcoming",
    ]
    assert [item["title_en"] for item in feed.json()["items"]] == ["Already out"]
