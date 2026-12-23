from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, func, select
from tests.unit.fakes import FakeNewsProvider, headline

from mvs_index.analysis.headlines import latest_news_payloads
from mvs_index.collection.news import NewsCollector
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import NewsItem, Ticker
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

NINTENDO_URL = "https://finance.yahoo.com/news/nintendo-console.html"
SONY_URL = "https://finance.yahoo.com/news/sony-holiday.html"


@pytest.mark.asyncio
async def test_news_collector_stores_current_headlines_once(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeNewsProvider(
        "yahoo",
        {
            "7974.T": [
                headline(NINTENDO_URL, "Nintendo announces a new console"),
                headline(NINTENDO_URL, "Nintendo announces a new console"),
            ],
            "6758.T": [
                headline(
                    SONY_URL,
                    "Sony shares rise after holiday sales",
                    source="Bloomberg",
                    published_at=datetime(2026, 12, 22, 11, 0, tzinfo=UTC),
                )
            ],
        },
    )

    async with factory() as session:
        await session.execute(delete(NewsItem))
        await session.commit()
        await seed_collection_defaults(session)
        first = await NewsCollector(provider).collect(session)
        second = await NewsCollector(provider).collect(session)
        rows = (
            await session.execute(
                select(NewsItem, Ticker.symbol)
                .join(Ticker, Ticker.id == NewsItem.ticker_id)
                .order_by(Ticker.symbol, NewsItem.url)
            )
        ).all()
        payload = await latest_news_payloads(session)
        stored_count = await session.scalar(select(func.count()).select_from(NewsItem))

    await dispose_engine()

    assert first == "news:2:failed:0"
    assert second == "news:0:failed:0"
    assert stored_count == 2
    by_symbol = {symbol: item for item, symbol in rows}
    nintendo = by_symbol["7974.T"]
    sony = by_symbol["6758.T"]
    assert nintendo.headline == "Nintendo announces a new console"
    assert nintendo.url == NINTENDO_URL
    assert nintendo.source == "Reuters"
    assert nintendo.published_at == datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    assert sony.headline == "Sony shares rise after holiday sales"
    assert sony.source == "Bloomberg"
    assert {item["url"] for item in payload} == {NINTENDO_URL, SONY_URL}
    assert provider.calls.count("7974.T") == 2
    assert all(isinstance(symbol, str) for symbol in provider.calls)


@pytest.mark.asyncio
async def test_same_link_can_belong_to_two_tickers(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    shared = headline(NINTENDO_URL, "Shared industry headline")
    provider = FakeNewsProvider("yahoo", {"7974.T": [shared], "6758.T": [shared]})

    async with factory() as session:
        await session.execute(delete(NewsItem))
        await session.commit()
        await seed_collection_defaults(session)
        result = await NewsCollector(provider).collect(session)
        stored_count = await session.scalar(select(func.count()).select_from(NewsItem))

    await dispose_engine()

    assert result == "news:2:failed:0"
    assert stored_count == 2
