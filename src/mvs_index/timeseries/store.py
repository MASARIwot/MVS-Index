"""Idempotent writes for shared time series and their run log."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.timeseries_models import (
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsObservationRevision,
    TsRun,
    TsSeries,
    TsSource,
)

CARRIED_FORWARD = 1
BACKFILLED = 2
INFERRED_ZERO = 4
SUSPECT = 8
CHUNK = 2000


@dataclass(frozen=True)
class Observation:
    series_id: int
    day: date
    value: float
    collected_at: datetime | None = None
    sample_size: int | None = None
    flags: int = 0


async def write_observations(
    session: AsyncSession,
    run_id: int | None,
    rows: Iterable[Observation],
    *,
    overwrite: bool = True,
) -> int:
    """Insert new values and apply changes under each metric's policy. Return rows written."""
    unique = {(row.series_id, row.day): row for row in rows}
    keys = sorted(unique)
    written = 0
    for start in range(0, len(keys), CHUNK):
        chunk = [unique[key] for key in keys[start : start + CHUNK]]
        written += await _write_chunk(session, run_id, chunk, overwrite)
    return written


async def _write_chunk(
    session: AsyncSession, run_id: int | None, rows: list[Observation], overwrite: bool
) -> int:
    inserted = await session.execute(
        insert(TsObservation)
        .values([{**row.__dict__, "run_id": run_id} for row in rows])
        .on_conflict_do_nothing()
        .returning(TsObservation.series_id, TsObservation.day)
    )
    new = {(series_id, day) for series_id, day in inserted}
    existing = {
        (row.series_id, row.day): row for row in rows if (row.series_id, row.day) not in new
    }
    if not overwrite or not existing:
        return len(new)

    stored = await session.execute(
        select(TsObservation, TsMetric.revision_policy)
        .join(TsSeries, TsSeries.id == TsObservation.series_id)
        .join(TsMetric, TsMetric.id == TsSeries.metric_id)
        .where(tuple_(TsObservation.series_id, TsObservation.day).in_(list(existing)))
        .order_by(TsObservation.series_id, TsObservation.day)
        .with_for_update(of=TsObservation)
        .execution_options(populate_existing=True)
    )
    changed = 0
    for current, policy in stored:
        row = existing[(current.series_id, current.day)]
        if current.value == row.value and current.sample_size == row.sample_size:
            continue
        if policy == "revise":
            session.add(
                TsObservationRevision(
                    series_id=current.series_id,
                    day=current.day,
                    revision=current.revision,
                    value=current.value,
                    sample_size=current.sample_size,
                    collected_at=current.collected_at,
                    run_id=current.run_id,
                )
            )
            current.revision += 1
        current.value = row.value
        current.sample_size = row.sample_size
        current.collected_at = row.collected_at
        current.run_id = run_id
        current.flags = row.flags
        changed += 1
    await session.flush()
    return len(new) + changed


async def _get_or_create(session: AsyncSession, model: Any, key: dict, extra: dict) -> int:
    found = await session.scalar(select(model.id).filter_by(**key))
    if found is not None:
        return found
    await session.execute(insert(model).values(**key, **extra).on_conflict_do_nothing())
    return await session.scalar(select(model.id).filter_by(**key))


async def ensure_entity(session: AsyncSession, source: str, key: str, url: str | None) -> int:
    return await _get_or_create(
        session, TsEntity, {"source": source, "external_key": key}, {"url": url}
    )


async def ensure_series(
    session: AsyncSession, entity_id: int, metric_ids: Iterable[int], geo: str, basis: str
) -> dict[int, int]:
    wanted = set(metric_ids)
    query = select(TsSeries.metric_id, TsSeries.id).where(
        TsSeries.entity_id == entity_id, TsSeries.geo == geo
    )
    found = dict((await session.execute(query)).all())
    absent = wanted - found.keys()
    if absent:
        await session.execute(
            insert(TsSeries)
            .values(
                [
                    {"metric_id": m, "entity_id": entity_id, "geo": geo, "geo_basis": basis}
                    for m in sorted(absent)
                ]
            )
            .on_conflict_do_nothing()
        )
        found = dict((await session.execute(query)).all())
    return found


async def link_entity(
    session: AsyncSession, source: str, title_id: int, entity_id: int | None, day: date, method: str
) -> None:
    """Keep one open link per title and source. Closed links preserve history."""
    entities = select(TsEntity.id).where(TsEntity.source == source)
    stale = update(TsEntityLink).where(
        TsEntityLink.title_id == title_id,
        TsEntityLink.valid_to.is_(None),
        TsEntityLink.entity_id.in_(entities),
    )
    if entity_id is not None:
        stale = stale.where(TsEntityLink.entity_id != entity_id)
    await session.execute(stale.values(valid_to=day))
    if entity_id is None:
        return
    current = await session.scalar(
        select(TsEntityLink.entity_id).where(
            TsEntityLink.title_id == title_id,
            TsEntityLink.entity_id == entity_id,
            TsEntityLink.valid_to.is_(None),
        )
    )
    if current is None:
        await session.execute(
            insert(TsEntityLink)
            .values(entity_id=entity_id, title_id=title_id, valid_from=day, method=method)
            .on_conflict_do_update(
                index_elements=["entity_id", "title_id", "valid_from"], set_={"valid_to": None}
            )
        )


async def get_run(session: AsyncSession, source: str, kind: str, day: date, now: datetime) -> TsRun:
    """Return the single run for a source, kind and UTC day, locked for update."""
    await session.execute(
        insert(TsRun)
        .values(source=source, kind=kind, target_day=day, started_at=now, status="running")
        .on_conflict_do_nothing()
    )
    return await session.scalar(
        select(TsRun)
        .filter_by(source=source, kind=kind, target_day=day)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def finish_run(
    run: TsRun,
    now: datetime,
    status: str,
    expected: int,
    received: int,
    missing: dict[str, int] | None = None,
    error: str | None = None,
) -> None:
    run.finished_at = now
    run.status = status
    run.expected = expected
    run.received = received
    run.missing = {key: count for key, count in (missing or {}).items() if count}
    run.error = error[:300] if error else None


async def recent_runs(session: AsyncSession, limit: int = 20) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(TsRun, TsSource.name)
        .join(TsSource, TsSource.code == TsRun.source)
        .order_by(TsRun.target_day.desc(), TsRun.id.desc())
        .limit(limit)
    )
    return [
        {
            "source": run.source,
            "name": name,
            "kind": run.kind,
            "target_day": run.target_day.isoformat(),
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "status": run.status,
            "expected": run.expected,
            "received": run.received,
            "missing": run.missing,
            "error": run.error,
        }
        for run, name in rows
    ]
