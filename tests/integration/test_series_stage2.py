from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select, update
from tests.integration.test_mikai import h  # noqa: F401

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.store import upsert_mention_snapshot
from mvs_index.db.models import MentionSnapshot, ServiceStatus, Title, TitleDetails
from mvs_index.db.source_models import TitleExternalId
from mvs_index.db.timeseries_models import (
    TitleStateHistory,
    TsAggregate,
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsObservationRevision,
    TsRun,
    WikiMapping,
)
from mvs_index.sources.http import SourceHttpClient
from mvs_index.timeseries import aggregates, mentions
from mvs_index.timeseries.franchises import Franchise
from mvs_index.timeseries.jobs import SeriesJobs
from mvs_index.timeseries.title_state import record_title_states
from mvs_index.timeseries.wikipedia import PageviewsClient, WikipediaCollector

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 20, 7, tzinfo=UTC)


class Mapper:
    def __init__(self):
        self.articles = {"uk": "One Piece", "ja": "ワンピース"}

    async def map(self, starts):
        return {
            q: Franchise("mapped", "Q673", "One Piece", None, dict(self.articles)) for q in starts
        }


class Wiki:
    def __init__(self):
        self.views = 10
        self.lag = 0
        self.gone = set()
        self.calls = []

    def handle(self, request):
        path = request.url.path
        if path == "/w/api.php":
            missing = request.url.params["titles"] in self.gone
            return httpx.Response(
                200, json={"query": {"pages": [{"missing": missing} if missing else {}]}}
            )
        parts = path.split("/")
        start, end = (datetime.strptime(p, "%Y%m%d").date() for p in parts[-2:])
        end -= timedelta(days=self.lag)
        article = "per-article" in parts
        if article:
            self.calls.append((parts[-4], start))
            if parts[-4].replace("_", " ") in self.gone:
                return httpx.Response(404)
        items = [
            {
                "timestamp": f"{start + timedelta(days=i):%Y%m%d}00",
                "views": self.views if article else 999,
            }
            for i in range((end - start).days + 1)
        ]
        return httpx.Response(200, json={"items": items})


def collector(h, mapper, wiki, budget=60.0):  # noqa: F811
    http = SourceHttpClient(
        "wikipedia",
        {"wikimedia.org", "uk.wikipedia.org", "ja.wikipedia.org"},
        interval_seconds=0,
        transport=httpx.MockTransport(wiki.handle),
    )
    return WikipediaCollector(h.factory, mapper, PageviewsClient(http), budget)


async def link(h, title_id, anilist):  # noqa: F811
    async with h.factory() as session:
        session.add(
            TitleExternalId(
                title_id=title_id,
                mapping_source="wikidata",
                provider="wikidata",
                anchor=str(anilist),
                status="resolved",
                external_id=f"Q{anilist}",
                candidates=[f"Q{anilist}"],
                extra={},
                collected_at=NOW,
            )
        )
        await session.commit()


async def rows(h, model, **where):  # noqa: F811
    async with h.factory() as session:
        return list((await session.execute(select(model).filter_by(**where))).scalars())


async def test_wikipedia_backfill_resumes_and_revises(h):  # noqa: F811
    await link(h, await h.add(21), 21)
    await link(h, await h.add(22), 22)
    bare = await h.add(23)
    mapper, wiki = Mapper(), Wiki()

    await collector(h, mapper, wiki, budget=0).run(NOW)
    assert await h.count(TsObservation) == 365
    assert (await rows(h, TsRun, kind="collect"))[0].status == "running"
    assert (await rows(h, WikiMapping, title_id=bare))[0].status == "no_mapping"
    assert len(await rows(h, TsEntityLink, franchise_key="Q673")) == 4

    await collector(h, mapper, wiki).run(NOW)
    await collector(h, mapper, wiki).run(NOW)
    assert len(wiki.calls) == 2 and await h.count(TsObservation) == 730
    run = (await rows(h, TsRun, kind="collect"))[0]
    assert (run.status, run.received, run.expected) == ("ok", 2, 2)

    wiki.views, wiki.lag = 11, 1
    later = NOW + timedelta(days=1)
    await collector(h, mapper, wiki).run(later)
    assert wiki.calls[-1][1] == date(2026, 12, 14)
    assert await h.count(TsObservationRevision) == 12
    run = (await rows(h, TsRun, kind="collect", target_day=date(2026, 12, 20)))[0]
    assert run.missing == {"not_loaded": 2}

    wiki.lag, wiki.gone = 0, {"One Piece"}
    await collector(h, mapper, wiki).run(later + timedelta(hours=2))
    assert (await rows(h, TsEntity, external_key="ukwiki:One_Piece"))[0].state == "gone"
    assert await h.count(TsObservation) == 731

    mapper.articles = {"uk": "Ван Піс", "ja": "ワンピース"}
    assert await collector(h, mapper, wiki).refresh_mapping(NOW + timedelta(days=8))
    assert len(await rows(h, TsEntityLink, valid_to=None)) == 4
    assert await h.count(TsEntityLink) == 6


async def test_title_state_history(h):  # noqa: F811
    title_id = await h.add(21)
    day = date(2026, 12, 1)
    async with h.factory() as session:
        await session.execute(update(TitleDetails).values(status="NOT_YET_RELEASED"))
        assert await record_title_states(session, day) == 1
        assert await record_title_states(session, day) == 0
        await session.execute(update(TitleDetails).values(status="RELEASING"))
        assert await record_title_states(session, day + timedelta(days=3)) == 1
        await session.commit()
    history = sorted(
        await rows(h, TitleStateHistory, title_id=title_id), key=lambda r: r.valid_from
    )
    assert [(r.status, r.valid_to, r.tracked) for r in history] == [
        ("NOT_YET_RELEASED", date(2026, 12, 4), True),
        ("RELEASING", None, True),
    ]


async def test_mentions_dual_write_backfill_reconcile(h):  # noqa: F811
    title_id = await h.add(21)
    day = date(2026, 12, 1)
    async with h.factory() as session:
        await session.execute(delete(ServiceStatus).where(ServiceStatus.name.startswith("anilist")))
        game = Title(kind="game", name_en="G", name_uk="G", external_id="570")
        session.add(game)
        await session.flush()
        await upsert_mention_snapshot(session, title_id, day, "anilist_popularity", Decimal(5))
        await upsert_mention_snapshot(session, game.id, day, "steam", Decimal(7))
        await mentions.record_run(session, "anilist", day, NOW, 0)
        await mentions.record_run(session, "steam", day, NOW, 0)
        assert await mentions.reconcile(session, NOW, frozenset()) == []

        old = day - timedelta(days=1)
        session.add(
            MentionSnapshot(
                title_id=title_id, snapshot_date=old, source="anilist_trending", value=3
            )
        )
        session.add(
            ServiceStatus(name=f"anilist_partial:{old}", last_seen_at=NOW, detail="partial")
        )
        await session.flush()
        assert await mentions.reconcile(session, NOW, frozenset({old})) == [
            "anilist.trending",
            "anilist partial days",
        ]
        await session.commit()

    h.clock.value = NOW
    await SeriesJobs(h.factory, clock=h.clock).run()
    run = (await rows(h, TsRun, source="anilist", kind="reconcile"))[0]
    assert (run.status, run.received) == ("ok", 2)
    assert (await rows(h, TsRun, source="anilist", kind="collect", target_day=old))[
        0
    ].status == "partial"
    assert (await rows(h, TsEntityLink, title_id=title_id))[0].valid_from == old
    assert (await rows(h, TsObservation, day=old))[0].collected_at is None
    assert (await rows(h, TsMetric, code="mikai.hikka_score"))[0].public_access == "none"
    async with h.factory() as session:
        await session.execute(delete(ServiceStatus).where(ServiceStatus.name.startswith("anilist")))
        await session.commit()


async def test_first_backfill_ignores_daily_slot_and_is_aggregated(h):  # noqa: F811
    from mvs_index.db.timeseries_models import TsAggregate

    await link(h, await h.add(21), 21)
    wiki = Wiki()
    wiki.lag = 1
    h.clock.value = NOW.replace(hour=1)
    async with h.factory() as session:
        await session.execute(delete(TsAggregate))
        await session.commit()
    jobs = SeriesJobs(h.factory, collector(h, Mapper(), wiki), clock=h.clock)
    await jobs.run()
    assert len(wiki.calls) == 2 and await h.count(TsObservation) == 728
    assert (await rows(h, TsRun, source="wikipedia", kind="aggregate"))[0].received > 0

    h.clock.value = NOW.replace(hour=4)
    await jobs.run()
    assert len(wiki.calls) == 2
    wiki.lag = 0
    h.clock.value = NOW.replace(hour=6)
    await jobs.run()
    assert len(wiki.calls) == 4 and await h.count(TsObservation) == 730

    # An overdue article with history must not hold an early backfill open.
    async with h.factory() as session:
        await session.execute(update(TsEntity).values(next_refresh_at=NOW))
        await session.execute(
            update(TsEntity)
            .where(TsEntity.external_key.startswith("uk"))
            .values(collected_through=None)
        )
        await session.commit()
    await collector(h, Mapper(), wiki).collect((NOW + timedelta(days=1)).replace(hour=1))
    run = (await rows(h, TsRun, kind="collect", target_day=NOW.date()))[0]
    assert run.status == "partial" and run.finished_at is not None


class Fallback:
    def __init__(self):
        self.down = False

    async def map(self, titles, pages):
        if self.down:
            raise ProviderError("down")
        found = Franchise("mapped", "Q5", "New", None, {"uk": "New"})
        return {t.id: (found, "prequel") for t in titles if t.anilist_id == "22"}


async def test_fallback_remaps_backfills_and_rebuilds(h):  # noqa: F811
    await link(h, await h.add(21), 21)
    bare = await h.add(22)
    mapper, wiki, fallback = Mapper(), Wiki(), Fallback()
    await collector(h, mapper, wiki).run(NOW)
    async with h.factory() as session:
        await aggregates.refresh(session, NOW)
        await session.execute(update(WikiMapping).values(method=None))
        await session.commit()

    job = collector(h, mapper, wiki)
    job._fallback = fallback
    later = NOW + timedelta(minutes=5)
    assert await job.refresh_mapping(later)
    async with h.factory() as session:
        await aggregates.refresh(session, later)
    later += timedelta(minutes=5)
    await job.run(later)
    assert {r.method for r in await rows(h, WikiMapping)} == {"direct", "prequel"}
    assert not await job.refresh_mapping(later)
    async with h.factory() as session:
        await aggregates.refresh(session, later)
    old = await rows(h, TsAggregate, subject_key="Q5", day=NOW.date() - timedelta(days=60))
    assert old

    fallback.down = True
    week = later + timedelta(days=8)
    await job.run(week)
    assert (await rows(h, WikiMapping, title_id=bare))[0].method == "prequel"
    assert (await rows(h, TsRun, kind="mapping", target_day=week.date()))[0].status == "partial"
    fallback.down = False
    job = collector(h, mapper, wiki)
    job._fallback = fallback
    assert not await job.refresh_mapping(week + timedelta(minutes=30))
    await job.run(week + timedelta(hours=1))
    assert (await rows(h, TsRun, kind="mapping", target_day=week.date()))[0].status == "ok"
