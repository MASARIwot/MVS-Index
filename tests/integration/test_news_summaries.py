import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from tests.unit.test_news_summaries import response

from mvs_index.analysis.anime_news import latest_anime_news_payloads
from mvs_index.analysis.news_summarizer import (
    KNOWN_PRICES,
    OpenAiNewsSummarizer,
    SummaryInput,
)
from mvs_index.analysis.news_summary_job import NewsSummaryJob, SummaryLimits
from mvs_index.collection.anime_news import AnimeNewsCollector
from mvs_index.collection.errors import NewsLicenseError
from mvs_index.collection.news_summary_queue import queue_news_summary
from mvs_index.collection.ports import AnimeNewsHeadline
from mvs_index.collection.store import store_unique_anime_news
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import AnimeNewsItem, NewsSummary, NewsSummaryUsage
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)


class MutableClock:
    def __init__(self) -> None:
        self.moment = NOW

    def now(self) -> datetime:
        return self.moment


class Poster:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = False
        self.include_usage = True

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        self.calls += 1
        await asyncio.sleep(0)
        if self.fail:
            raise RuntimeError("provider unavailable")
        return response(usage=self.include_usage)


def article(
    slug: str,
    source: str = "Yomimono",
    *,
    license_name: str | None = "CC BY 4.0",
) -> AnimeNewsHeadline:
    hosts = {
        "Yomimono": "yomimono.id",
        "Cosmonauta Geek": "cosmonautageek.com",
        "Anime Newswire": "animenewswire.com",
        "Anime News Network": "www.animenewsnetwork.com",
        "Yahoo": "finance.yahoo.com",
    }
    return AnimeNewsHeadline(
        url=f"https://{hosts[source]}/news/{slug}",
        headline=f"Distinct report {slug}",
        source=source,
        published_at=NOW - timedelta(hours=1),
        summary_text=f"Licensed reporting describes the production of {slug}.",
        summary_license=license_name,
    )


def job(
    poster: Poster,
    clock: MutableClock,
    limits: SummaryLimits | None = None,
    editorial: str = "",
) -> NewsSummaryJob:
    return NewsSummaryJob(
        OpenAiNewsSummarizer(poster, "gpt-6-luna", KNOWN_PRICES["gpt-6-luna"]),
        limits or SummaryLimits(batch_size=20),
        clock=clock,
        ann_original_content=editorial,
    )


@pytest.fixture
async def database(settings: Settings) -> AsyncIterator[None]:
    init_engine(settings)
    factory = get_session_factory()

    async def clear() -> None:
        async with factory() as session:
            await session.execute(delete(NewsSummaryUsage))
            await session.execute(delete(AnimeNewsItem))
            await session.commit()

    await clear()
    try:
        yield
    finally:
        await clear()
        await dispose_engine()


async def store(*items: AnimeNewsHeadline) -> None:
    async with get_session_factory()() as session:
        await store_unique_anime_news(session, items)
        await session.commit()


async def test_stores_once_and_preserves_original_articles(database: None) -> None:
    items = [
        article("alpha"),
        article("bravo", "Cosmonauta Geek"),
        article("charlie", "Anime Newswire"),
        article("delta", "Yahoo"),
        article("echo", "Anime News Network", license_name=None),
        article("foxtrot", "Cosmonauta Geek", license_name=None),
    ]
    await store(*items)
    factory = get_session_factory()
    poster = Poster()
    clock = MutableClock()

    async with factory() as session:
        assert await NewsSummaryJob(None, clock=clock).run(session) == 0
        before = await latest_anime_news_payloads(session)
        assert all(item["summary"] is None for item in before)

    async def run() -> int:
        async with factory() as session:
            return await job(poster, clock).run(session)

    results = await asyncio.gather(run(), run())
    assert sum(results) == 2
    assert poster.calls == 2
    await store(*items)
    assert await run() == 0
    assert poster.calls == 2

    async with factory() as session:
        payload = {item["url"]: item for item in await latest_anime_news_payloads(session)}
        for original in items:
            shown = payload[original.url]
            assert shown["headline"] == original.headline
            assert shown["source"] == original.source
            assert shown["attribution"]
        assert payload[items[0].url]["summary"] is not None
        assert payload[items[1].url]["summary"] is not None
        for excluded in items[2:]:
            assert payload[excluded.url]["summary"] is None
        usage = list((await session.execute(select(NewsSummaryUsage))).scalars())
        assert len(usage) == 2
        assert all(row.input_tokens == 200 and row.output_tokens == 80 for row in usage)
        assert all(0 < row.charged_cost_nano < row.reserved_cost_nano for row in usage)
        stored = list((await session.execute(select(NewsSummary))).scalars())
        assert all(row.source_text is None for row in stored if row.status == "completed")


async def test_existing_article_receives_text_on_later_collection(database: None) -> None:
    item = article("existing")
    await store(replace(item, summary_text=None, summary_license=None))
    await store(item)
    async with get_session_factory()() as session:
        assert await job(Poster(), MutableClock()).run(session) == 1


async def test_retries_are_limited_and_unknown_usage_keeps_reservation(database: None) -> None:
    await store(article("retry"))
    poster = Poster()
    poster.fail = True
    clock = MutableClock()
    factory = get_session_factory()
    async with factory() as session:
        for attempt in range(3):
            assert await job(poster, clock).run(session) == 0
            assert poster.calls == attempt + 1
            await job(poster, clock).run(session)
            assert poster.calls == attempt + 1
            clock.moment += timedelta(hours=1)
        await job(poster, clock).run(session)
        assert poster.calls == 3
        summary = (await session.execute(select(NewsSummary))).scalar_one()
        assert summary.status == "failed"
        assert summary.attempts == 3
        usage = list((await session.execute(select(NewsSummaryUsage))).scalars())
        assert len(usage) == 3
        assert all(row.input_tokens is None for row in usage)
        assert all(row.charged_cost_nano == row.reserved_cost_nano for row in usage)


async def test_daily_budget_and_request_limit_persist(database: None) -> None:
    await store(article("alpha"), article("bravo"), article("charlie"))
    poster = Poster()
    poster.include_usage = False
    clock = MutableClock()
    factory = get_session_factory()
    model = OpenAiNewsSummarizer(poster, "gpt-6-luna", KNOWN_PRICES["gpt-6-luna"])
    first = article("alpha")
    maximum = model.prepare(
        SummaryInput(first.headline, first.summary_text or "", first.source)
    ).max_cost_nano

    async with factory() as session:
        limits = SummaryLimits(daily_budget_nano=maximum + 10, batch_size=20)
        assert await job(poster, clock, limits).run(session) == 1
        assert await job(poster, clock, limits).run(session) == 0
        assert poster.calls == 1

        clock.moment = NOW + timedelta(days=1)
        request_limits = SummaryLimits(daily_requests=1, batch_size=20)
        assert await job(poster, clock, request_limits).run(session) == 1
        assert await job(poster, clock, request_limits).run(session) == 0
        assert poster.calls == 2

        assert await job(poster, clock, SummaryLimits(daily_budget_nano=0)).run(session) == 0
        assert poster.calls == 2


async def test_ann_generation_requires_all_conditions(database: None) -> None:
    ann = article("alpha", "Anime News Network", license_name=None)
    await store(ann, article("bravo"), article("charlie", "Cosmonauta Geek"))
    poster = Poster()
    clock = MutableClock()
    editorial = " ".join(["Редакційний"] * 200)
    async with get_session_factory()() as session:
        assert await job(poster, clock).run(session) == 2
        assert await job(poster, clock, editorial=editorial).run(session) == 1
        enabled = await latest_anime_news_payloads(session, ann_original_content=editorial)
        assert next(item for item in enabled if item["url"] == ann.url)["summary"] is not None
        disabled = await latest_anime_news_payloads(session)
        assert next(item for item in disabled if item["url"] == ann.url)["summary"] is None


async def test_license_change_prevents_pending_summary(database: None) -> None:
    item = article("license", "Cosmonauta Geek")
    await store(item)

    class Revoked:
        name = "cosmonautageek"

        async def headlines(self) -> list[AnimeNewsHeadline]:
            raise NewsLicenseError("license changed")

    class Empty:
        name = "ann"

        async def headlines(self) -> list[AnimeNewsHeadline]:
            return []

    poster = Poster()
    async with get_session_factory()() as session:
        await AnimeNewsCollector(Empty(), additional_providers=[Revoked()]).collect(session)
        assert await job(poster, MutableClock()).run(session) == 0
        assert poster.calls == 0

    await store(item)
    async with get_session_factory()() as session:
        assert await job(poster, MutableClock()).run(session) == 1


async def test_summarizes_legacy_duplicate_shown_by_news_api(database: None) -> None:
    older = article("older", "Anime News Network", license_name=None)
    newer = replace(article("newer"), headline=older.headline)
    async with get_session_factory()() as session:
        session.add(
            AnimeNewsItem(
                url=older.url,
                headline=older.headline,
                source=older.source,
                published_at=older.published_at,
            )
        )
        await session.commit()
        # Insert directly to represent legacy rows stored before deduplication.
        row = AnimeNewsItem(
            url=newer.url,
            headline=newer.headline,
            source=newer.source,
            published_at=newer.published_at,
        )
        session.add(row)
        await session.flush()
        await queue_news_summary(session, row, newer)
        await session.commit()

        # Push the older ANN article outside the API's per-source window.
        for index in range(50):
            session.add(
                AnimeNewsItem(
                    url=f"https://www.animenewsnetwork.com/news/recent-{index}",
                    headline=f"Unrelated bulletin number {index} topic{index}",
                    source="Anime News Network",
                    published_at=NOW - timedelta(minutes=index),
                )
            )
        await session.commit()
        payload = await latest_anime_news_payloads(session)
        assert newer.url in {item["url"] for item in payload}
        assert older.url not in {item["url"] for item in payload}
        assert await job(Poster(), MutableClock()).run(session) == 1


async def test_recovers_interrupted_request_after_license_revocation(database: None) -> None:
    item = article("interrupted", "Cosmonauta Geek")
    await store(item)
    clock = MutableClock()
    poster = Poster()
    async with get_session_factory()() as session:
        claim = await job(poster, clock)._claim(session)
        assert claim is not None
        await session.execute(update(NewsSummary).values(source_text=None, license=None))
        await session.commit()
        clock.moment += timedelta(minutes=6)
        assert await job(poster, clock).run(session) == 0
        summary = (await session.execute(select(NewsSummary))).scalar_one()
        assert summary.status == "pending"
        assert summary.attempts == 1

    await store(item)
    async with get_session_factory()() as session:
        assert await job(poster, clock).run(session) == 1
        assert poster.calls == 1
