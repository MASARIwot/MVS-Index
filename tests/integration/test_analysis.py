from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from mvs_index.analysis.payloads import journal_payloads, latest_demo_payloads, latest_fact_payloads
from mvs_index.analysis.runner import AnalysisRunner
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import (
    CalendarEvent,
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
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

CALL_SESSION = date(2026, 12, 18)
HORIZON_END = date(2026, 12, 28)  # Five sessions after 18 Dec, skipping Christmas Day.
PRICE_DAYS = [
    date(2026, 12, 11),
    date(2026, 12, 14),
    date(2026, 12, 15),
    date(2026, 12, 16),
    date(2026, 12, 17),
    date(2026, 12, 18),
]
HORIZON_DAYS = [
    date(2026, 12, 21),
    date(2026, 12, 22),
    date(2026, 12, 23),
    date(2026, 12, 24),
    date(2026, 12, 28),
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
    await session.execute(delete(CalendarEvent))
    await session.execute(delete(TitleTicker))
    await session.execute(delete(Title))
    await session.execute(delete(NewsItem))
    await session.execute(delete(DailyPrice))
    await session.execute(delete(FxRate))
    await session.commit()


async def _nflx(session) -> Ticker:
    ticker = await session.scalar(select(Ticker).where(Ticker.symbol == "NFLX"))
    assert ticker is not None
    return ticker


async def _store_prices(session, ticker: Ticker, days: list[date], start: Decimal, step: Decimal) -> None:
    close = start
    for day in days:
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
        close += step
    await session.commit()


@pytest.mark.asyncio
async def test_analysis_stores_facts_price_only_demo_without_sentiment(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset(session)
        await seed_collection_defaults(session)
        ticker = await _nflx(session)
        await _store_prices(session, ticker, PRICE_DAYS, Decimal("100"), Decimal("2"))
        session.add(
            NewsItem(
                ticker_id=ticker.id,
                url="https://finance.yahoo.com/news/nflx-after-close.html",
                headline="Netflix after the close",
                source="Yahoo",
                published_at=datetime(2026, 12, 18, 22, 0, tzinfo=UTC),
                sentiment_score=Decimal("0.9000"),
            )
        )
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
        await AnalysisRunner().run(session)
        fact = await session.scalar(select(TickerFact).where(TickerFact.ticker_id == ticker.id))
        call = await session.scalar(select(DemoTrendCall).where(DemoTrendCall.ticker_id == ticker.id))
        payload = await latest_fact_payloads(session)
        demo = await latest_demo_payloads(session)

    await dispose_engine()

    assert fact is not None
    assert fact.session_date == CALL_SESSION
    assert fact.day_change == (Decimal("110") / Decimal("108") - Decimal("1")).quantize(
        Decimal("0.00000001")
    )
    assert fact.volume == Decimal("1000")
    assert fact.news_sentiment is None
    assert fact.news_headline_count == 1
    assert call is not None
    assert call.mode == "price_only"
    assert call.rule_version == "demo-trend-v1"
    assert call.horizon_end == HORIZON_END
    assert call.outcome is None
    stored = next(item for item in payload if item["symbol"] == "NFLX")
    assert stored["news_sentiment"] is None
    demo_row = next(item for item in demo if item["symbol"] == "NFLX")
    assert demo_row["disclaimer"] == "Demo, not a buy signal."
    assert demo_row["history_note"] == "Data is still short. Demo computed from price only."


@pytest.mark.asyncio
async def test_api_reads_stored_facts_and_demo(api_client: AsyncClient) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset(session)
        await seed_collection_defaults(session)
        ticker = await _nflx(session)
        await _store_prices(session, ticker, PRICE_DAYS, Decimal("100"), Decimal("2"))
        await AnalysisRunner().run(session)

    facts = await api_client.get("/api/v1/facts")
    demo = await api_client.get("/api/v1/demo")
    journal = await api_client.get("/api/v1/journal")
    trends = await api_client.get("/api/v1/trends")
    assert facts.status_code == 200
    assert demo.status_code == 200
    assert journal.status_code == 200
    assert trends.status_code == 200
    fact_row = next(item for item in facts.json()["items"] if item["symbol"] == "NFLX")
    demo_row = next(item for item in demo.json()["items"] if item["symbol"] == "NFLX")
    assert fact_row["session_date"] == CALL_SESSION.isoformat()
    assert fact_row["day_change"] is not None
    prices = await api_client.get("/api/v1/prices", params={"symbol": "NFLX"})
    assert prices.status_code == 200
    price_row = prices.json()["items"][0]
    assert price_row["day_change_session_date"] == fact_row["session_date"]
    assert price_row["day_change"] == fact_row["day_change"]
    assert demo_row["mode"] == "price_only"
    assert demo.json()["disclaimer"] == "Demo, not a buy signal."


@pytest.mark.asyncio
async def test_journal_records_later_result(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset(session)
        await seed_collection_defaults(session)
        ticker = await _nflx(session)
        await _store_prices(session, ticker, PRICE_DAYS, Decimal("100"), Decimal("2"))
        await AnalysisRunner().run(session)
        first = await session.scalar(select(DemoTrendCall).where(DemoTrendCall.ticker_id == ticker.id))
        assert first is not None
        assert first.outcome is None
        await _store_prices(session, ticker, HORIZON_DAYS, Decimal("112"), Decimal("1"))
        await AnalysisRunner().run(session)
        settled = await session.scalar(
            select(DemoTrendCall).where(
                DemoTrendCall.ticker_id == ticker.id,
                DemoTrendCall.session_date == CALL_SESSION,
            )
        )
        journal = await journal_payloads(session)

    await dispose_engine()

    assert settled is not None
    assert settled.outcome in {"up", "flat", "down"}
    assert settled.outcome_return is not None
    assert settled.rule_version == "demo-trend-v1"
    assert settled.inputs_json
    row = next(
        item
        for item in journal
        if item["symbol"] == "NFLX" and item["session_date"] == CALL_SESSION.isoformat()
    )
    assert row["outcome"] == settled.outcome
    assert row["horizon_end"] == HORIZON_END.isoformat()


@pytest.mark.asyncio
async def test_thin_mention_history_is_stored_as_short(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset(session)
        await seed_collection_defaults(session)
        ticker = await _nflx(session)
        title = Title(kind="anime", name_en="Demo Title", name_uk="Demo Title", external_id="demo-1")
        session.add(title)
        await session.flush()
        session.add(TitleTicker(title_id=title.id, ticker_id=ticker.id))
        session.add(
            MentionSnapshot(
                title_id=title.id,
                snapshot_date=date(2026, 12, 22),
                source="anilist_trending",
                value=Decimal("40"),
            )
        )
        await session.commit()
        await AnalysisRunner().run(session)
        rows = (await session.execute(select(MentionTrend))).scalars().all()

    await dispose_engine()

    assert rows
    assert all(row.history_status == "short" for row in rows)
    assert all(row.mention_change is None for row in rows)
