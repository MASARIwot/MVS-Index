from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, select
from tests.unit.fakes import FakeNewsProvider, FakeSentimentProvider, headline

from mvs_index.analysis.headlines import latest_news_payloads
from mvs_index.analysis.runner import AnalysisRunner
from mvs_index.analysis.scorer import HeadlineSentimentScorer
from mvs_index.analysis.sentiment import HeadlineSentiment
from mvs_index.collection.news import NewsCollector
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.collection.stubs import default_stub_collectors
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import NewsItem, ServiceStatus, Ticker
from mvs_index.settings import Settings
from mvs_index.worker.__main__ import run_once

pytestmark = pytest.mark.integration

NINTENDO_URL = "https://finance.yahoo.com/news/nintendo-console.html"
SONY_URL = "https://finance.yahoo.com/news/sony-holiday.html"
NINTENDO_HEADLINE = "Nintendo announces a new console"
SONY_HEADLINE = "Sony shares rise after holiday sales"


async def _store_headlines(session) -> None:
    await session.execute(delete(NewsItem))
    await session.commit()
    await seed_collection_defaults(session)
    provider = FakeNewsProvider(
        "yahoo",
        {
            "7974.T": [headline(NINTENDO_URL, NINTENDO_HEADLINE)],
            "6758.T": [
                headline(
                    SONY_URL,
                    SONY_HEADLINE,
                    source="Bloomberg",
                    published_at=datetime(2026, 12, 22, 11, 0, tzinfo=UTC),
                )
            ],
        },
    )
    await NewsCollector(provider).collect(session)


@pytest.mark.asyncio
async def test_scorer_keeps_score_with_the_news_item(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeSentimentProvider(
        {
            NINTENDO_HEADLINE: HeadlineSentiment(
                score=Decimal("0.4000"),
                reason="Positive product news.",
            )
        }
    )
    scorer = HeadlineSentimentScorer(provider, headline_limit=10)

    async with factory() as session:
        await _store_headlines(session)
        first = await scorer.score_unscored(session)
        second = await scorer.score_unscored(session)
        rows = (
            await session.execute(
                select(NewsItem, Ticker.symbol)
                .join(Ticker, Ticker.id == NewsItem.ticker_id)
                .order_by(Ticker.symbol)
            )
        ).all()
        payload = await latest_news_payloads(session)

    await dispose_engine()

    assert first == "sentiment:2:failed:0"
    assert second == "sentiment:0:failed:0"
    by_headline = {item.headline: item for item, _symbol in rows}
    nintendo = by_headline[NINTENDO_HEADLINE]
    sony = by_headline[SONY_HEADLINE]
    assert nintendo.sentiment_score == Decimal("0.4000")
    assert nintendo.sentiment_reason == "Positive product news."
    assert nintendo.sentiment_model == "fake-model"
    assert nintendo.sentiment_prompt_version == "headline-v1"
    assert nintendo.sentiment_scored_at is not None
    assert sony.sentiment_score == Decimal("0.2500")
    scored = {item["headline"]: item for item in payload}
    assert scored[NINTENDO_HEADLINE]["sentiment_score"] == "0.4000"
    assert scored[NINTENDO_HEADLINE]["sentiment_reason"] == "Positive product news."
    assert len(provider.calls) == 2


@pytest.mark.asyncio
async def test_missing_key_leaves_headlines_unscored(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeSentimentProvider(enabled=False)
    scorer = HeadlineSentimentScorer(provider)

    async with factory() as session:
        await _store_headlines(session)
        result = await scorer.score_unscored(session)
        rows = (await session.execute(select(NewsItem))).scalars().all()
        payload = await latest_news_payloads(session)

    await dispose_engine()

    assert result == "sentiment:skipped"
    assert provider.calls == []
    assert rows
    assert all(item.sentiment_score is None for item in rows)
    assert all(item["sentiment_score"] is None for item in payload)


@pytest.mark.asyncio
async def test_failed_score_leaves_that_headline_unscored(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeSentimentProvider(fail=True)
    scorer = HeadlineSentimentScorer(provider)

    async with factory() as session:
        await _store_headlines(session)
        result = await scorer.score_unscored(session)
        rows = (await session.execute(select(NewsItem))).scalars().all()

    await dispose_engine()

    assert result == "sentiment:0:failed:2"
    assert all(item.sentiment_score is None for item in rows)


@pytest.mark.asyncio
async def test_worker_without_key_keeps_running(settings: Settings) -> None:
    init_engine(settings)
    await run_once(settings, collectors=default_stub_collectors())
    factory = get_session_factory()
    async with factory() as session:
        analysis = await session.get(ServiceStatus, "analysis")
        worker = await session.get(ServiceStatus, "worker")
    await dispose_engine()
    assert analysis is not None
    assert analysis.detail.startswith("sentiment:skipped")
    assert worker is not None


@pytest.mark.asyncio
async def test_analysis_runner_records_score_detail(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    scorer = HeadlineSentimentScorer(FakeSentimentProvider())
    async with factory() as session:
        await _store_headlines(session)
        await AnalysisRunner(scorer).run(session)
        analysis = await session.get(ServiceStatus, "analysis")
        scored = await session.scalar(
            select(NewsItem.sentiment_score).where(NewsItem.headline == NINTENDO_HEADLINE)
        )
    await dispose_engine()
    assert analysis is not None
    assert analysis.detail.startswith("sentiment:")
    assert scored == Decimal("0.2500")
