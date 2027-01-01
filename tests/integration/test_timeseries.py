from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, select, update
from tests.integration.test_mikai import h  # noqa: F401

from mvs_index.collection.ports import AnimeNewsHeadline
from mvs_index.collection.store import store_unique_anime_news, upsert_mention_snapshot
from mvs_index.db.models import AnimeNewsItem, MentionSnapshot
from mvs_index.db.source_models import MikaiRecord, MikaiStats, SourceCollection
from mvs_index.db.timeseries_models import (
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsObservationRevision,
    TsRun,
)
from mvs_index.timeseries import mikai
from mvs_index.timeseries.store import CARRIED_FORWARD, Observation, write_observations

pytestmark = pytest.mark.integration


async def _runs(h):  # noqa: F811
    async with h.factory() as session:
        rows = (await session.execute(select(TsRun).order_by(TsRun.target_day))).scalars()
        return {row.kind: row for row in rows}


async def test_dual_write_schedule_and_runs(h):  # noqa: F811
    title_id = await h.add(21)
    await h.add(22)
    await h.run()
    count = await h.count(TsObservation)
    assert count > 0
    runs = await _runs(h)
    assert (runs["collect"].status, runs["collect"].expected, runs["collect"].received) == (
        "ok",
        1,
        1,
    )
    assert runs["collect"].missing == {"not_in_source": 1}
    assert runs["reconcile"].status == "ok"
    async with h.factory() as session:
        state = await session.get(SourceCollection, (title_id, "mikai"))
        assert state.next_refresh_at.astimezone(UTC).time() == time(1, 0)

    await h.run(days=1)
    async with h.factory() as session:
        flags = await session.scalar(
            select(TsObservation.flags).where(TsObservation.day == h.clock.now().date())
        )
        assert flags == CARRIED_FORWARD

    h.limited = True
    assert await h.run(days=1) == "failed"
    run = (await _runs(h))["collect"]
    assert run.status == "failed" and run.missing["error"] == 2

    h.limited, h.known = False, False
    await h.run(days=1)
    async with h.factory() as session:
        assert (await session.scalar(select(TsEntityLink))).valid_to == h.clock.now().date()
    assert await h.count(TsObservation) == 2 * count


async def test_backfill_and_reconcile(h):  # noqa: F811
    await h.add(21)
    await h.run()
    count = await h.count(TsObservation)
    now = h.clock.now()
    async with h.factory() as session:
        await session.execute(delete(TsEntity))
        assert await mikai.reconcile(session, now)
        assert await mikai.backfill(session, now) == count
        assert await mikai.backfill(session, now) == 0
        assert await mikai.reconcile(session, now) == []
        await session.execute(update(MikaiStats).values(views=1))
        assert await mikai.reconcile(session, now) == ["mikai.views"]
        await session.commit()
    assert (await _runs(h))["reconcile"].status == "failed"


async def test_write_policies(h):  # noqa: F811
    await h.add(21)
    await h.run()
    async with h.factory() as session:
        row = await session.scalar(select(TsObservation).limit(1))
        key = (row.series_id, row.day)
        same = Observation(*key, row.value, sample_size=row.sample_size)
        assert await write_observations(session, None, [same]) == 0
        assert await write_observations(session, None, [Observation(*key, 5.0)]) == 1
        await session.execute(update(TsMetric).values(revision_policy="revise"))
        assert await write_observations(session, None, [Observation(*key, 6.0)]) == 1
        old = await session.scalar(select(TsObservationRevision))
        assert (old.value, old.revision, row.revision) == (5.0, 0, 1)
        await session.rollback()


async def test_collection_timestamps(h):  # noqa: F811
    title_id = await h.add(21)
    now = datetime.now(UTC)
    url = "https://example.com/first-seen-test"
    async with h.factory() as session:
        await upsert_mention_snapshot(
            session, title_id, now.date(), "anilist_popularity", Decimal(1)
        )
        assert await session.scalar(select(MentionSnapshot.collected_at)) is not None
        item = AnimeNewsHeadline(
            url=url, headline="Unique first seen headline", source="X", published_at=now
        )
        await store_unique_anime_news(session, [item])
        seen = await session.scalar(
            select(AnimeNewsItem.first_seen_at).where(AnimeNewsItem.url == url)
        )
        assert seen is not None
        await session.rollback()


async def test_links_without_stats(h):  # noqa: F811
    await h.add(21)
    for field in ("views", "lists", "scores"):
        h.card.pop(field, None)
    await h.run()
    assert await h.count(MikaiStats) == 0
    assert await h.count(TsEntityLink) == 1
    assert (await _runs(h))["collect"].missing == {"no_stats": 1}


async def test_backfill_keeps_removed_links(h):  # noqa: F811
    await h.add(21)
    await h.run()
    async with h.factory() as session:
        await session.execute(delete(TsEntity))
        await session.execute(delete(MikaiRecord))
        await mikai.backfill(session, h.clock.now())
        assert (await session.scalar(select(TsEntityLink))).valid_to is not None


async def test_run_counts_each_title_once(h):  # noqa: F811
    first, second = await h.add(21), await h.add(22)
    await h.run()
    now = h.clock.now()
    async with h.factory() as session:
        await session.execute(
            update(SourceCollection)
            .where(SourceCollection.title_id == first)
            .values(status="failed")
        )
        await mikai.record_collection(session, now, [first], "Error")
        await session.commit()
    run = (await _runs(h))["collect"]
    assert (run.status, run.expected, run.received) == ("ok", 1, 1)
    async with h.factory() as session:
        await mikai.record_collection(session, now, [second])
        await mikai.record_collection(session, now + timedelta(days=1), [])
        await session.commit()
        old = await session.scalar(select(TsRun).filter_by(kind="collect", target_day=now.date()))
        assert (old.status, old.missing["next_day"]) == ("partial", 1)
    run = (await _runs(h))["collect"]
    assert (run.status, run.expected) == ("ok", 0)
