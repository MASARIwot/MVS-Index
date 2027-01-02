from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from tests.integration.test_mikai import h  # noqa: F401

from mvs_index.analysis.trend_job import TrendJob
from mvs_index.db.models import MentionSnapshot, MentionTrend
from mvs_index.db.timeseries_models import TsAggregate, TsEntityLink, TsMetric, TsRun, WikiMapping
from mvs_index.timeseries import aggregates as agg
from mvs_index.timeseries.store import (
    Observation,
    ensure_entity,
    ensure_series,
    finish_run,
    get_run,
    link_entity,
    write_observations,
)

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 21, 8, tzinfo=UTC)
DAY = date(2026, 12, 20)


async def metric(session, code):
    return await session.scalar(select(TsMetric).filter_by(code=code))


async def add(session, code, key, titles, values, geo="community:mikai", franchise=None):
    m = await metric(session, code)
    entity = await ensure_entity(session, m.source, key, "https://example.test")
    sid = (await ensure_series(session, entity, [m.id], geo, "language"))[m.id]
    for title in titles:
        session.add(
            TsEntityLink(
                entity_id=entity,
                title_id=title,
                valid_from=DAY,
                method="t",
                franchise_key=franchise,
            )
        )
    await write_observations(
        session, None, [Observation(sid, DAY - timedelta(i), v) for i, v in enumerate(values)]
    )
    return sid


async def collected(session, source, now):
    finish_run(await get_run(session, source, "collect", now.date(), now), now, "ok", 1, 1)
    await session.commit()


async def test_aggregates_and_regional_api(h, api_client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(agg, "MIN_FRANCHISES", 2)
    a, b, c = await h.add(21), await h.add(22), await h.add(23)
    async with h.factory() as session:
        await session.execute(delete(TsAggregate))
        for lang in agg.EUROPE:
            sid = await add(
                session, agg.REGIONAL_METRIC, f"{lang}1", [a, b], [10] * 30, f"lang:{lang}", "Q1"
            )
            await add(
                session, agg.REGIONAL_METRIC, f"{lang}2", [c], [30] * 30, f"lang:{lang}", "Q2"
            )
        session.add(
            WikiMapping(
                title_id=a, status="mapped", franchise_key="Q1", label="One", checked_at=NOW
            )
        )
        await collected(session, "wikipedia", NOW)
        await agg.refresh(session, NOW)
        where = {
            "series_id": sid,
            "subject_key": "Q1",
            "window_days": 7,
            "day": DAY,
        }
        row = await session.scalar(select(TsAggregate).filter_by(**where))
        assert (row.value, row.share, row.percentile) == (70, 0.25, 0.0)

        await write_observations(session, None, [Observation(sid, DAY, 17)])
        later = NOW + timedelta(hours=2)
        await collected(session, "wikipedia", later)
        await agg.refresh(session, later)
        rows = (await session.execute(select(TsAggregate).filter_by(**where))).scalars().all()
        assert [r.value for r in rows] == [77]

    body = (await api_client.get("/api/v1/regional", params={"day": str(DAY)})).json()
    assert body["status"] == "ok" and body["source"]["attribution"]
    assert body["coverage"]["common_franchises"] == 2
    assert [i["franchise_key"] for i in body["items"]] == ["Q2", "Q1"]
    assert body["items"][1]["label"] == "One"
    assert agg.REGION_GEO in body["items"][0]["regions"]
    empty = (await api_client.get("/api/v1/regional", params={"comparison": "ja-uk"})).json()
    assert empty["status"] == "insufficient_data" and empty["day"] == str(DAY)
    assert (await api_client.get("/api/v1/regional", params={"window": "9"})).status_code == 422


async def test_retention_keeps_weekly_history_readable(h, api_client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(agg, "MIN_FRANCHISES", 2)
    a, b = await h.add(21), await h.add(22)
    async with h.factory() as session:
        await session.execute(delete(TsAggregate))
        await session.execute(delete(TsRun).where(TsRun.source == "wikipedia"))
        for lang in agg.EUROPE:
            for t, v in ((a, 10), (b, 30)):
                await add(
                    session,
                    agg.REGIONAL_METRIC,
                    f"{lang}{t}",
                    [t],
                    [v] * 150,
                    f"lang:{lang}",
                    f"Q{t}",
                )
        await collected(session, "wikipedia", NOW)
        await agg.refresh(session, NOW)
        days = set((await session.execute(select(TsAggregate.day).distinct())).scalars())
        cut = NOW.date() - timedelta(agg.DAILY_KEEP)
        old = [d for d in days if d < cut]
        assert old and all(d.isoweekday() == 7 for d in old)
        assert len(days) - len(old) == agg.DAILY_KEEP
    sunday = max(old) - timedelta(7)
    asked = sunday + timedelta(3)
    body = (await api_client.get("/api/v1/regional", params={"day": str(asked)})).json()
    assert body["status"] == "ok" and body["day"] == str(sunday)

    # Stored history survives a change of the representing series.
    async with h.factory() as session:
        await session.execute(update(TsEntityLink).values(valid_to=DAY))
        await session.commit()
    again = (await api_client.get("/api/v1/regional", params={"day": str(asked)})).json()
    assert again == body


async def test_series_api_permissions(h, api_client):  # noqa: F811
    t = await h.add(21)
    async with h.factory() as session:
        await session.execute(delete(TsAggregate))
        await add(session, "mikai.list_users", "m1", [t], [100 - i for i in range(10)])
        await add(session, "mikai.hikka_score", "m2", [t], [8] * 10)
        await add(session, "anilist.popularity", "21", [t], [5] * 10, "global")
        await collected(session, "mikai", NOW)
        await agg.refresh(session, NOW)
        hidden = [
            (await metric(session, c)).id for c in ("mikai.hikka_score", "anilist.popularity")
        ]
        for m in hidden:
            assert not await session.scalar(select(TsAggregate.series_id).where(agg.of_metric(m)))
    params = {"title_id": t, "to": str(DAY), "from": str(DAY - timedelta(19))}
    body = (await api_client.get("/api/v1/series", params=params)).json()
    [item] = body["series"]
    assert item["metric"]["code"] == "mikai.list_users"
    assert item["coverage"] == 0.5 and len(item["points"]) == 10
    assert item["source"]["attribution"] == "Дані: mikai.me"
    assert item["aggregates"][0]["value"] == 7
    for code in ("mikai.hikka_score", "anilist.popularity", "nope"):
        response = await api_client.get("/api/v1/series", params={**params, "metric": code})
        assert response.status_code == 404
    too_long = {**params, "from": "2024-01-01"}
    assert (await api_client.get("/api/v1/series", params=too_long)).status_code == 422

    change = update(TsMetric).where(TsMetric.code == "mikai.list_users")
    try:
        async with h.factory() as session:
            await session.execute(change.values(public_access="aggregate"))
            await session.commit()
        [item] = (await api_client.get("/api/v1/series", params=params)).json()["series"]
        assert "points" not in item and item["aggregates"]
    finally:
        async with h.factory() as session:
            await session.execute(change.values(public_access=None))
            await session.commit()


async def test_counter_does_not_span_relinked_entities(h):  # noqa: F811
    t = await h.add(21)
    async with h.factory() as session:
        await session.execute(delete(TsAggregate))
        m = await metric(session, "mikai.list_users")
        old = await add(session, m.code, "old", [], [0] * 10)
        new = await add(session, m.code, "new", [], [50] * 3)
        for key in ("old", "new"):
            await link_entity(
                session, "mikai", t, await ensure_entity(session, "mikai", key, None), DAY, "t"
            )
        assert old != new and await agg.aggregate_metric(session, m, [DAY]) == 0


async def test_bounded_history_reads(h, api_client):  # noqa: F811
    a, b = await h.add(21), await h.add(22)
    start = date(2026, 1, 1)
    async with h.factory() as session:
        session.add_all(
            MentionSnapshot(
                title_id=a,
                snapshot_date=start + timedelta(i),
                source="anilist_popularity",
                value=100 + i,
            )
            for i in range(100)
        )
        session.add(
            MentionSnapshot(title_id=b, snapshot_date=start, source="anilist_popularity", value=7)
        )
        await session.commit()

    body = (await api_client.get("/api/v1/mentions/history")).json()
    assert len(body["items"]) == 90 and body["truncated"]
    older = {"from": "2026-01-01", "to": "2026-01-05"}
    body = (await api_client.get("/api/v1/mentions/history", params=older)).json()
    assert len(body["items"]) == 6 and not body["truncated"]

    body = (await api_client.get("/api/v1/popularity")).json()
    assert len(body["history"]) == len(body["available_days"]) == 90
    assert body["history"][0]["change"]["total"] == 1
    assert body["selected"]["previously_seen_missing_count"] == 1
    body = (await api_client.get("/api/v1/popularity", params={"day": "2026-01-01"})).json()
    assert body["selected"]["statistics"]["total"] == 107
    assert body["latest_day"] == str(start + timedelta(99))

    body = (await api_client.get("/api/v1/popularity", params={"day": "2020-01-01"})).json()
    assert len(body["history"]) == 90 and body["selected"] is None

    job = TrendJob()
    async with h.factory() as session:
        assert await job.run(session) == "trends:2"
        ids = set((await session.execute(select(MentionTrend.id))).scalars())
        assert await job.run(session) == "trends:2"
        assert set((await session.execute(select(MentionTrend.id))).scalars()) == ids
        await session.execute(update(MentionTrend).values(current_value=0))
        await session.execute(
            update(MentionSnapshot).where(MentionSnapshot.title_id == b).values(value=8)
        )
        await session.commit()
        await job.run(session)
        row = await session.scalar(select(MentionTrend).filter_by(title_id=b))
        assert row.current_value == 8
