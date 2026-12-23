from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from mvs_index.analysis.digest import STATUS_READY, STATUS_UNAVAILABLE
from mvs_index.analysis.journal import DISCLAIMER
from mvs_index.analysis.runner import AnalysisRunner
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import (
    DailyPrice,
    DemoTrendCall,
    Digest,
    FxRate,
    IndexConstituent,
    IndexValue,
    IndexVersion,
    MentionSnapshot,
    MentionTrend,
    NewsItem,
    Ticker,
    TickerFact,
    Title,
    TitleTicker,
)

pytestmark = pytest.mark.integration

SESSION = date(2026, 12, 18)
PRICE_DAYS = [
    date(2026, 12, 11),
    date(2026, 12, 14),
    date(2026, 12, 15),
    date(2026, 12, 16),
    date(2026, 12, 17),
    date(2026, 12, 18),
]


async def _reset(session) -> None:
    await session.execute(delete(Digest))
    await session.execute(delete(DemoTrendCall))
    await session.execute(delete(TickerFact))
    await session.execute(delete(MentionTrend))
    await session.execute(delete(IndexValue))
    await session.execute(delete(IndexConstituent))
    await session.execute(delete(IndexVersion))
    await session.execute(delete(MentionSnapshot))
    await session.execute(delete(TitleTicker))
    await session.execute(delete(Title))
    await session.execute(delete(NewsItem))
    await session.execute(delete(DailyPrice))
    await session.execute(delete(FxRate))
    await session.commit()


async def _store_nflx(session) -> Ticker:
    ticker = await session.scalar(select(Ticker).where(Ticker.symbol == "NFLX"))
    assert ticker is not None
    close = Decimal("100")
    for day in PRICE_DAYS:
        session.add(
            DailyPrice(
                ticker_id=ticker.id,
                session_date=day,
                open=close,
                high=close,
                low=close,
                close=close,
                volume=Decimal("1000"),
                stale=False,
            )
        )
        close += Decimal("2")
    session.add(
        NewsItem(
            ticker_id=ticker.id,
            url="https://finance.yahoo.com/news/nflx-before-close.html",
            headline="Netflix before the close",
            source="Yahoo",
            published_at=datetime(2026, 12, 18, 20, 0, tzinfo=UTC),
        )
    )
    await session.commit()
    return ticker


def _assert_telegram_fields(payload: dict[str, object]) -> None:
    assert "as_of" in payload
    assert "session_date" in payload
    assert "currency" in payload
    assert "stale" in payload
    text = payload["text"]
    assert isinstance(text, dict)
    assert text["uk"]
    assert text["en"]
    assert payload["disclaimer"] == DISCLAIMER


@pytest.mark.asyncio
async def test_worker_analysis_stores_bilingual_digest_from_stored_rows(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset(session)
        await seed_collection_defaults(session)
        await _store_nflx(session)
        await AnalysisRunner().run(session)
        rows = (await session.execute(select(Digest).order_by(Digest.language))).scalars().all()

    assert {row.language for row in rows} == {"en", "uk"}
    english = next(row for row in rows if row.language == "en")
    ukrainian = next(row for row in rows if row.language == "uk")
    assert english.session_date == SESSION
    assert english.status == STATUS_READY
    assert "110" in english.body
    assert "Netflix before the close" in english.body
    assert DISCLAIMER in english.body
    assert "110" in ukrainian.body
    assert "не фінансова порада" in ukrainian.body

    digest = await api_client.get("/api/v1/digest")
    prices = await api_client.get("/api/v1/prices", params={"symbol": "NFLX"})
    index = await api_client.get("/api/v1/index")
    missing = await api_client.get("/api/v1/prices", params={"symbol": "NOPE"})
    assert digest.status_code == 200
    assert prices.status_code == 200
    assert index.status_code == 200
    assert missing.status_code == 404
    _assert_telegram_fields(digest.json())
    _assert_telegram_fields(prices.json())
    _assert_telegram_fields(index.json())
    assert digest.json()["status"] == STATUS_READY
    assert digest.json()["session_date"] == SESSION.isoformat()
    assert "110" in digest.json()["text"]["en"]
    assert Decimal(str(prices.json()["items"][0]["close"])) == Decimal("110")
    assert prices.json()["items"][0]["session_date"] == SESSION.isoformat()
    assert prices.json()["currency"] == "USD"
    assert index.json()["value"] is not None
    assert index.json()["currency"] == "USD"


@pytest.mark.asyncio
async def test_digest_api_reads_stored_rows_and_does_not_rewrite(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset(session)
        await seed_collection_defaults(session)
        session.add(
            Digest(
                session_date=SESSION,
                language="en",
                body="Stored English digest.",
                status=STATUS_READY,
                stale=False,
                currency="USD",
            )
        )
        session.add(
            Digest(
                session_date=SESSION,
                language="uk",
                body="Збережений український дайджест.",
                status=STATUS_READY,
                stale=False,
                currency="USD",
            )
        )
        await session.commit()

    first = await api_client.get("/api/v1/digest")
    second = await api_client.get("/api/v1/digest")
    assert first.status_code == 200
    assert first.json()["text"]["en"] == "Stored English digest."
    assert first.json()["text"]["uk"] == "Збережений український дайджест."
    assert second.json()["text"] == first.json()["text"]

    async with factory() as session:
        bodies = (await session.execute(select(Digest.body).order_by(Digest.language))).scalars().all()
    assert bodies == ["Stored English digest.", "Збережений український дайджест."]


@pytest.mark.asyncio
async def test_missing_market_data_stores_unavailable_digest(api_client: AsyncClient) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset(session)
        await seed_collection_defaults(session)
        await AnalysisRunner().run(session)
        rows = (await session.execute(select(Digest))).scalars().all()

    assert rows
    assert all(row.status == STATUS_UNAVAILABLE for row in rows)
    digest = await api_client.get("/api/v1/digest")
    prices = await api_client.get("/api/v1/prices")
    index = await api_client.get("/api/v1/index")
    assert digest.status_code == 200
    assert digest.json()["status"] == STATUS_UNAVAILABLE
    assert digest.json()["stale"] is True
    _assert_telegram_fields(digest.json())
    _assert_telegram_fields(prices.json())
    _assert_telegram_fields(index.json())
    assert prices.json()["stale"] is True
    assert index.json()["stale"] is True
    assert index.json()["value"] is None
