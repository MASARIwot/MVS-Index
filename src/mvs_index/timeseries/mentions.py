"""Mirror AniList and Steam mention_snapshots into the shared time series."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import MentionSnapshot, Title
from mvs_index.db.timeseries_models import (
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsRun,
    TsSeries,
)
from mvs_index.timeseries.store import (
    BACKFILLED,
    SUSPECT,
    Observation,
    ensure_entity,
    ensure_series,
    finish_run,
    get_run,
    link_entity,
    write_observations,
)

METRICS = {
    "anilist_popularity": ("anilist", "anilist.popularity"),
    "anilist_trending": ("anilist", "anilist.trending"),
    "steam": ("steam", "steam.players"),
}
URLS = {"anilist": "https://anilist.co/anime/", "steam": "https://store.steampowered.com/app/"}
SOURCES = ("anilist", "steam")
GEO = "global"


def _key(title_id: int, external_id: str | None) -> str:
    return external_id if external_id and external_id.isdigit() else f"title:{title_id}"


def _url(source: str, key: str) -> str | None:
    return URLS[source] + key if key.isdigit() else None


def _flags(code: str, value: float) -> int:
    return SUSPECT if code == "anilist.popularity" and value == 0 else 0


async def _metrics(session: AsyncSession) -> dict[str, int]:
    codes = [code for _, code in METRICS.values()]
    rows = await session.execute(
        select(TsMetric.code, TsMetric.id).where(TsMetric.code.in_(codes), TsMetric.version == 1)
    )
    return dict(rows.all())


async def mirror(
    session: AsyncSession, title_id: int, day: date, legacy: str, value: Decimal
) -> None:
    """Write one snapshot in the caller's transaction."""
    if legacy not in METRICS:
        return
    source, code = METRICS[legacy]
    now = datetime.now(UTC)
    run = await get_run(session, source, "collect", day, now)
    key = _key(
        title_id, await session.scalar(select(Title.external_id).where(Title.id == title_id))
    )
    entity = await ensure_entity(session, source, key, _url(source, key))
    await link_entity(session, source, title_id, entity, day, f"{source}_id")
    metric = (await _metrics(session))[code]
    series = await ensure_series(session, entity, [metric], GEO, "global")
    number = float(value)
    await write_observations(
        session, run.id, [Observation(series[metric], day, number, now, flags=_flags(code, number))]
    )


def _legacy_sources(source: str) -> list[str]:
    return [legacy for legacy, (owner, _) in METRICS.items() if owner == source]


async def _legacy_count(session: AsyncSession, source: str, day: date) -> int:
    return await session.scalar(
        select(func.count(func.distinct(MentionSnapshot.title_id))).where(
            MentionSnapshot.snapshot_date == day,
            MentionSnapshot.source.in_(_legacy_sources(source)),
        )
    )


async def record_run(
    session: AsyncSession, source: str, day: date, now: datetime, failed: int
) -> None:
    """Any failed request marks the day partial, matching the legacy partial-day markers."""
    received = await _legacy_count(session, source, day)
    run = await get_run(session, source, "collect", day, now)
    status = "partial" if failed else "ok"
    finish_run(run, now, status, received + failed, received, {"error": failed})


async def _legacy(session: AsyncSession, source: str):
    return (
        await session.execute(
            select(MentionSnapshot, Title.external_id)
            .join(Title, Title.id == MentionSnapshot.title_id)
            .where(MentionSnapshot.source.in_(_legacy_sources(source)))
            .order_by(MentionSnapshot.snapshot_date)
        )
    ).all()


def _stored_query(source: str):
    return (
        select(TsEntity.external_key, TsMetric.code, TsObservation.day, TsObservation.value)
        .select_from(TsObservation)
        .join(TsSeries, TsSeries.id == TsObservation.series_id)
        .join(TsMetric, TsMetric.id == TsSeries.metric_id)
        .join(TsEntity, TsEntity.id == TsSeries.entity_id)
        .where(TsMetric.source == source, TsSeries.geo == GEO)
    )


async def _stored(session: AsyncSession, source: str) -> dict[tuple[str, str, date], float]:
    rows = await session.execute(_stored_query(source))
    return {(key, code, day): value for key, code, day, value in rows}


async def _collect_runs(session: AsyncSession, source: str) -> dict[date, TsRun]:
    rows = await session.execute(select(TsRun).filter_by(source=source, kind="collect"))
    return {run.target_day: run for run in rows.scalars()}


async def backfill(session: AsyncSession, now: datetime, partial_days: frozenset[date]) -> int:
    """Copy snapshots and partial days missing from the shared series. Safe to repeat."""
    metrics = await _metrics(session)
    total = 0
    for source in SOURCES:
        stored = await _stored(session, source)
        pending: dict[tuple[int, str], list[MentionSnapshot]] = defaultdict(list)
        per_day: dict[date, set[int]] = defaultdict(set)
        for row, external_id in await _legacy(session, source):
            key = _key(row.title_id, external_id)
            per_day[row.snapshot_date].add(row.title_id)
            if (key, METRICS[row.source][1], row.snapshot_date) not in stored:
                pending[(row.title_id, key)].append(row)
        if pending:
            run = await get_run(session, source, "backfill", now.date(), now)
            written = 0
            for (title_id, key), rows in pending.items():
                entity = await ensure_entity(session, source, key, _url(source, key))
                link = await session.scalar(
                    select(TsEntityLink).filter_by(entity_id=entity, title_id=title_id).limit(1)
                )
                if link is None:
                    await link_entity(
                        session, source, title_id, entity, rows[0].snapshot_date, f"{source}_id"
                    )
                elif link.valid_from > rows[0].snapshot_date:
                    link.valid_from = rows[0].snapshot_date
                series = await ensure_series(
                    session, entity, {metrics[METRICS[r.source][1]] for r in rows}, GEO, "global"
                )
                batch = []
                for row in rows:
                    code = METRICS[row.source][1]
                    value = float(row.value)
                    batch.append(
                        Observation(
                            series[metrics[code]],
                            row.snapshot_date,
                            value,
                            row.collected_at,
                            flags=BACKFILLED | _flags(code, value),
                        )
                    )
                written += await write_observations(session, run.id, batch, overwrite=False)
            count = run.received + written
            finish_run(run, now, "ok", count, count)
            total += written

        partial = partial_days if source == "anilist" else frozenset()
        known = await _collect_runs(session, source)
        for day in sorted((per_day.keys() | partial) - known.keys()):
            run = await get_run(session, source, "collect", day, now)
            count = len(per_day.get(day, ()))
            failed = int(day in partial)
            finish_run(
                run, now, "partial" if failed else "ok", count + failed, count, {"error": failed}
            )
    return total


async def reconcile(
    session: AsyncSession, now: datetime, partial_days: frozenset[date]
) -> list[str]:
    problems: list[str] = []
    for source in SOURCES:
        expected = {
            (_key(row.title_id, ext), METRICS[row.source][1], row.snapshot_date): float(row.value)
            for row, ext in await _legacy(session, source)
        }
        # History of an entity whose external ID was later changed stays only in the series.
        keys = {key for key, _, _ in expected}
        actual = {k: v for k, v in (await _stored(session, source)).items() if k[0] in keys}
        if not expected and source == "steam":
            continue
        differing = [k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k)]
        issues = sorted({code for _, code, _ in differing})
        count = len(differing)
        if source == "anilist":
            runs = await _collect_runs(session, source)
            recorded = {day for day, run in runs.items() if run.status == "partial"}
            if recorded != set(partial_days):
                issues.append("anilist partial days")
                count += len(recorded ^ set(partial_days))
        run = await get_run(session, source, "reconcile", now.date(), now)
        matched = sum(1 for k, v in expected.items() if actual.get(k) == v)
        finish_run(
            run,
            now,
            "failed" if issues else "ok",
            len(expected),
            matched,
            {"mismatch": count},
            "mismatch: " + ", ".join(issues) if issues else None,
        )
        problems.extend(issues)
    return problems
