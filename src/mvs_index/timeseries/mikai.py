"""Mirror mikai_stats into the shared time series and reconcile both."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.source_models import MikaiRecord, MikaiStats, SourceCollection
from mvs_index.db.timeseries_models import TsEntity, TsMetric, TsObservation, TsSeries
from mvs_index.sources.mikai_domain import LIST_STATUSES
from mvs_index.timeseries.store import (
    BACKFILLED,
    CARRIED_FORWARD,
    Observation,
    ensure_entity,
    ensure_series,
    finish_run,
    get_run,
    link_entity,
    write_observations,
)

SOURCE = "mikai"
GEO = "community:mikai"
METHOD = "anilist_id"
REFRESH_AT = time(1, 0)

Key = tuple[str, str, date]
Value = tuple[float, int | None]


def next_refresh(now: datetime) -> datetime:
    """A fixed time on the next UTC day, so the schedule cannot drift past a day."""
    return datetime.combine(now.date() + timedelta(days=1), REFRESH_AT, now.tzinfo)


def _values(row: Any) -> dict[str, Value]:
    get = row.get if isinstance(row, dict) else lambda name: getattr(row, name)
    pairs = {
        "mikai.views": (get("views"), None),
        "mikai.list_users": (get("list_users"), None),
        "mikai.score": (get("mikai_score"), get("mikai_votes")),
        "mikai.hikka_score": (get("hikka_score"), get("hikka_votes")),
    }
    lists = get("lists") or {}
    for status in LIST_STATUSES:
        pairs[f"mikai.list.{status}"] = (lists.get(status), None)
    return {code: (float(v), n) for code, (v, n) in pairs.items() if v is not None}


async def _metrics(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(
        select(TsMetric.code, TsMetric.id).where(TsMetric.source == SOURCE, TsMetric.version == 1)
    )
    return dict(rows.all())


async def _store(
    session: AsyncSession,
    metrics: dict[str, int],
    entity_id: int,
    snapshots: list[tuple[date, datetime, dict[str, Value]]],
    run_id: int,
    flags: int,
    overwrite: bool,
) -> int:
    wanted = {metrics[code] for _, _, values in snapshots for code in values}
    series = await ensure_series(session, entity_id, wanted, GEO, "community")
    rows = []
    for day, collected_at, values in snapshots:
        present = {series[metrics[code]]: pair for code, pair in values.items()}
        gone = set(series.values()) - present.keys()
        if overwrite and gone:
            await session.execute(
                delete(TsObservation).where(
                    TsObservation.day == day, TsObservation.series_id.in_(gone)
                )
            )
        rows.extend(
            Observation(sid, day, value, collected_at, size, flags)
            for sid, (value, size) in present.items()
        )
    return await write_observations(session, run_id, rows, overwrite=overwrite)


async def mirror(session: AsyncSession, values: dict[str, Any], *, carried: bool = False) -> None:
    """Write one mikai_stats snapshot in the caller's transaction."""
    day, now = values["snapshot_date"], values["collected_at"]
    run = await get_run(session, SOURCE, "collect", day, now)
    record = await session.get(MikaiRecord, values["title_id"])
    entity = await ensure_entity(
        session, SOURCE, str(values["mikai_id"]), record.url if record else None
    )
    await link_entity(session, SOURCE, values["title_id"], entity, day, METHOD)
    snapshot = (day, now, _values(values))
    flags = CARRIED_FORWARD if carried else 0
    await _store(session, await _metrics(session), entity, [snapshot], run.id, flags, True)


async def unlink(session: AsyncSession, title_id: int, day: date) -> None:
    await link_entity(session, SOURCE, title_id, None, day, METHOD)


async def backfill(session: AsyncSession, now: datetime) -> int:
    """Copy snapshots missing from the shared series. Safe to repeat."""
    legacy = (
        await session.execute(select(MikaiStats).order_by(MikaiStats.snapshot_date))
    ).scalars()
    stored = await _stored(session)
    pending: dict[str, list] = defaultdict(list)
    links: dict[int, tuple[str, date]] = {}
    for row in legacy:
        key = str(row.mikai_id)
        values = _values(row)
        if row.title_id not in links or links[row.title_id][0] != key:
            links[row.title_id] = (key, row.snapshot_date)
        if any((key, code, row.snapshot_date) not in stored for code in values):
            pending[key].append((row.snapshot_date, row.collected_at, values))
    if not pending:
        return 0

    run = await get_run(session, SOURCE, "backfill", now.date(), now)
    metrics = await _metrics(session)
    records = {r.title_id: r for r in (await session.execute(select(MikaiRecord))).scalars()}
    urls = {str(r.mikai_id): r.url for r in records.values()}
    written = 0
    for key, snapshots in pending.items():
        entity = await ensure_entity(session, SOURCE, key, urls.get(key))
        written += await _store(session, metrics, entity, snapshots, run.id, BACKFILLED, False)
    for title_id, (key, first_day) in links.items():
        record = records.get(title_id)
        if record is not None and str(record.mikai_id) == key:
            entity = await ensure_entity(session, SOURCE, key, record.url)
            await link_entity(session, SOURCE, title_id, entity, first_day, METHOD)
    total = run.received + written
    finish_run(run, now, "ok", total, total)
    return written


async def _stored(session: AsyncSession) -> dict[Key, Value]:
    rows = await session.execute(
        select(
            TsEntity.external_key,
            TsMetric.code,
            TsObservation.day,
            TsObservation.value,
            TsObservation.sample_size,
        )
        .select_from(TsObservation)
        .join(TsSeries, TsSeries.id == TsObservation.series_id)
        .join(TsMetric, TsMetric.id == TsSeries.metric_id)
        .join(TsEntity, TsEntity.id == TsSeries.entity_id)
        .where(TsMetric.source == SOURCE, TsSeries.geo == GEO)
    )
    return {(key, code, day): (value, size) for key, code, day, value, size in rows}


async def reconcile(session: AsyncSession, now: datetime) -> list[str]:
    """Compare counts and sums per metric. History kept only for remapped entities is ignored."""
    expected: dict[Key, Value] = {}
    covered: set[tuple[str, date]] = set()
    for row in (await session.execute(select(MikaiStats))).scalars():
        key = str(row.mikai_id)
        covered.add((key, row.snapshot_date))
        for code, pair in _values(row).items():
            expected[(key, code, row.snapshot_date)] = pair
    actual = {k: v for k, v in (await _stored(session)).items() if (k[0], k[2]) in covered}

    def totals(data: dict[Key, Value]) -> dict[str, list[float]]:
        result: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0])
        for (_, code, _), (value, size) in data.items():
            entry = result[code]
            entry[0] += 1
            entry[1] += value
            entry[2] += size or 0
        return result

    left, right = totals(expected), totals(actual)
    mismatched = sorted(
        code
        for code in left.keys() | right.keys()
        if left[code][0] != right[code][0]
        or left[code][2] != right[code][2]
        or abs(left[code][1] - right[code][1]) > 0.005
    )
    differing = sum(
        1 for key in expected.keys() | actual.keys() if expected.get(key) != actual.get(key)
    )
    run = await get_run(session, SOURCE, "reconcile", now.date(), now)
    matched = sum(1 for key, pair in expected.items() if actual.get(key) == pair)
    error = None
    if differing:
        error = "mismatch: " + (", ".join(mismatched) or "individual values")
    finish_run(
        run,
        now,
        "failed" if differing else "ok",
        len(expected),
        matched,
        {"mismatch": differing},
        error,
    )
    return mismatched or (["values"] if differing else [])


async def record_collection(
    session: AsyncSession, now: datetime, remaining: int, error: str | None = None
) -> None:
    """Summarize today's collection from per-title state, so retries are not double counted."""
    day = now.date()
    run = await get_run(session, SOURCE, "collect", day, now)
    counts = dict(
        (
            await session.execute(
                select(SourceCollection.status, func.count())
                .where(SourceCollection.collector == SOURCE)
                .group_by(SourceCollection.status)
            )
        ).all()
    )
    received = await session.scalar(
        select(func.count()).select_from(MikaiStats).where(MikaiStats.snapshot_date == day)
    )
    absent = counts.get("missing", 0)
    failed = counts.get("failed", 0)
    expected = max(counts.get("stored", 0), received + remaining)
    if error:
        status = "partial" if received else "failed"
        missing = {"error": max(failed, remaining)}
    elif remaining:
        status = "running"
        missing = {"pending": remaining}
    else:
        status = "partial" if failed else "ok"
        empty = max(expected - received - failed, 0)
        missing = {"not_in_source": absent, "error": failed, "no_stats": empty}
    finish_run(run, now, status, expected, received, missing, error)
    if status == "running":
        run.finished_at = None
