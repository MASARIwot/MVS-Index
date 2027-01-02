"""Versioned 7 and 28 day aggregates, shares, percentiles and regional comparisons."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import delete, extract, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.timeseries_models import (
    TsAggregate,
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsRun,
    TsSeries,
    TsSource,
)
from mvs_index.timeseries.store import CHUNK, SUSPECT, finish_run, get_run

# Any change to the formulas, thresholds or regions below needs a new version.
METHOD_VERSION = 1
WINDOWS = (7, 28)
MIN_COVERAGE = 0.9
MIN_VIEWS_28 = 30
MIN_FRANCHISES = 20
EUROPE = ("de", "it", "pl")
COMPARISONS: dict[str, tuple[str, ...]] = {
    "europe": EUROPE,
    "ja-uk": ("ja", "uk"),
    "ja-europe": ("ja", *EUROPE),
    "uk-europe": ("uk", *EUROPE),
    "all": ("ja", "uk", *EUROPE),
}
REGIONAL_METRIC = "wikipedia.pageviews"
REGION_GEO = "region:europe"

NEGATIVE = 1
FROM_ZERO = 2
DOUBTFUL = 4
FLAG_NAMES = {NEGATIVE: "negative_growth", FROM_ZERO: "jump_from_zero", DOUBTFUL: "suspect"}

KIND = "aggregate"
RECENT_DAYS = 8
HISTORY_DAYS = 365
DAILY_KEEP = 90
REFRESH_EVERY = timedelta(hours=1)


@dataclass(frozen=True)
class Result:
    value: float
    coverage: float
    actual_days: int
    flags: int = 0


def access(source: TsSource, metric: TsMetric) -> tuple[str, bool]:
    """Effective public access and permission to derive. A metric can only narrow its source."""
    levels = ("none", "aggregate", "full")
    ranks = [
        levels.index(level) if level in levels else 0
        for level in (source.public_access, metric.public_access)
        if level is not None
    ]
    level = levels[min(ranks)] if ranks else "none"
    derived = bool(source.allow_derived) and metric.allow_derived is not False
    return level, derived and level != "none"


def window_result(
    kind: str, points: dict[date, float], day: date, window: int, suspect: frozenset = frozenset()
) -> Result | None:
    if kind == "counter":
        start = day - timedelta(days=window)
        end_day = next((d for d in (day, day - timedelta(1)) if d in points), None)
        start_day = next(
            (d for d in (start, start - timedelta(1), start + timedelta(1)) if d in points), None
        )
        if end_day is None or start_day is None:
            return None
        before, after = points[start_day], points[end_day]
        flags = NEGATIVE if after < before else FROM_ZERO if before == 0 < after else 0
        if start_day in suspect or end_day in suspect:
            flags |= DOUBTFUL
        span = (end_day - start_day).days
        return Result(after - before, min(1.0, span / window), span, flags)

    days = [d for d in (day - timedelta(i) for i in range(window - 1, -1, -1)) if d in points]
    if not days:
        return None
    coverage = len(days) / window
    values = [points[d] for d in days]
    if kind == "flow":
        if coverage < MIN_COVERAGE:
            return None
        value = sum(values)
    elif kind == "gauge":
        value = sum(values) / len(values)
    elif kind == "rank":
        value = min(values)
    elif kind == "average":
        value = values[-1]
    else:
        return None
    flags = DOUBTFUL if any(d in suspect for d in days) else 0
    return Result(value, coverage, len(days), flags)


def percentiles(values: dict[str, float]) -> dict[str, float]:
    """Share of the other subjects below each one, with ties counted half."""
    if len(values) == 1:
        return dict.fromkeys(values, 0.5)
    ordered = sorted(values, key=values.__getitem__)
    result, i = {}, 0
    while i < len(ordered):
        j = i
        while j < len(ordered) and values[ordered[j]] == values[ordered[i]]:
            j += 1
        for key in ordered[i:j]:
            result[key] = (i + (j - i - 1) / 2) / (len(ordered) - 1)
        i = j
    return result


def compare(kind: str, results: dict[str, Result]) -> dict[str, tuple[float | None, float | None]]:
    valid = {key: r.value for key, r in results.items() if not r.flags}
    ranks = percentiles({k: -v if kind == "rank" else v for k, v in valid.items()})
    total = sum(valid.values()) if kind in ("flow", "counter") else 0
    return {
        key: (valid[key] / total if key in valid and total > 0 else None, ranks.get(key))
        for key in results
    }


def regional(
    by_geo: dict[str, dict[str, Result]], languages: tuple[str, ...], window: int
) -> dict[str, dict[str, tuple[Result, float, float]]]:
    """Compare only franchises above the minimum in every selected language."""
    minimum = MIN_VIEWS_28 * window / 28
    eligible = {
        lang: {
            key: r
            for key, r in by_geo.get(f"lang:{lang}", {}).items()
            if not r.flags and r.value >= minimum
        }
        for lang in languages
    }
    common = set.intersection(*(set(items) for items in eligible.values()))
    if len(common) < MIN_FRANCHISES:
        return {}
    out: dict[str, dict[str, tuple[Result, float, float]]] = {}
    for lang, items in eligible.items():
        chosen = {key: items[key] for key in common}
        scores = compare("flow", chosen)
        out[f"lang:{lang}"] = {key: (chosen[key], *scores[key]) for key in common}
    if set(EUROPE) <= set(languages):
        mean = {key: sum(out[f"lang:{lang}"][key][1] for lang in EUROPE) / 3 for key in common}
        ranks = percentiles(mean)
        region = {}
        for key in common:
            parts = [eligible[lang][key] for lang in EUROPE]
            merged = Result(
                sum(p.value for p in parts),
                min(p.coverage for p in parts),
                min(p.actual_days for p in parts),
            )
            region[key] = (merged, mean[key], ranks[key])
        out[REGION_GEO] = region
    return out


def _row(scope, metric_id, geo, window, day, key, r: Result, share, rank) -> dict:
    return {
        "method_version": METHOD_VERSION,
        "scope": scope,
        "metric_id": metric_id,
        "geo": geo,
        "window_days": window,
        "day": day,
        "subject_key": key,
        "value": r.value,
        "share": share,
        "percentile": rank,
        "coverage": r.coverage,
        "actual_days": r.actual_days,
        "flags": r.flags,
    }


async def _subjects(session: AsyncSession, metric_id: int) -> dict[tuple[str, str, str], tuple]:
    """One series per subject and geo, so a shared article is counted once."""
    rows = await session.execute(
        select(
            TsSeries.id,
            TsSeries.geo,
            TsEntity.state,
            TsEntityLink.title_id,
            TsEntityLink.franchise_key,
        )
        .join(TsEntity, TsEntity.id == TsSeries.entity_id)
        .join(TsEntityLink, TsEntityLink.entity_id == TsEntity.id)
        .where(
            TsSeries.metric_id == metric_id,
            TsEntityLink.valid_to.is_(None),
            TsEntity.state != "gone",
        )
        .order_by(TsSeries.id.desc())
    )
    return {
        ("franchise" if franchise else "title", franchise or str(title), geo): (sid, state)
        for sid, geo, state, title, franchise in rows
    }


async def aggregate_metric(
    session: AsyncSession, metric: TsMetric, days: list[date], subjects=None
) -> int:
    """Replace this version's aggregates of one metric for the given days."""
    if not days:
        return 0
    if subjects is None:
        subjects = await _subjects(session, metric.id)
    first, last = min(days), max(days)
    points: dict[int, dict[date, float]] = defaultdict(dict)
    suspect: dict[int, set[date]] = defaultdict(set)
    rows = await session.execute(
        select(TsObservation.series_id, TsObservation.day, TsObservation.value, TsObservation.flags)
        .join(TsSeries, TsSeries.id == TsObservation.series_id)
        .where(
            TsSeries.metric_id == metric.id,
            TsObservation.day >= first - timedelta(max(WINDOWS) + 1),
            TsObservation.day <= last,
        )
    )
    for sid, day, value, flags in rows:
        points[sid][day] = value
        if flags & SUSPECT:
            suspect[sid].add(day)

    out: list[dict] = []
    for day in days:
        for window in WINDOWS:
            groups: dict[tuple[str, str], dict[str, Result]] = defaultdict(dict)
            for (scope, key, geo), (sid, state) in subjects.items():
                result = window_result(
                    metric.kind, points.get(sid, {}), day, window, suspect.get(sid, frozenset())
                )
                if result is None:
                    continue
                if state == "suspect":
                    result = Result(
                        result.value, result.coverage, result.actual_days, result.flags | DOUBTFUL
                    )
                groups[(scope, geo)][key] = result
            for (scope, geo), results in groups.items():
                for key, (share, rank) in compare(metric.kind, results).items():
                    out.append(
                        _row(scope, metric.id, geo, window, day, key, results[key], share, rank)
                    )
            if metric.code == REGIONAL_METRIC:
                by_geo = {geo: r for (scope, geo), r in groups.items() if scope == "franchise"}
                for name, languages in COMPARISONS.items():
                    for geo, scored in regional(by_geo, languages, window).items():
                        out.extend(
                            _row(f"cmp:{name}", metric.id, geo, window, day, key, *score)
                            for key, score in scored.items()
                        )

    await session.execute(
        delete(TsAggregate).where(
            TsAggregate.method_version == METHOD_VERSION,
            TsAggregate.metric_id == metric.id,
            TsAggregate.day.in_(days),
        )
    )
    for start in range(0, len(out), CHUNK):
        await session.execute(insert(TsAggregate), out[start : start + CHUNK])
    return len(out)


def _kept(day: date, today: date) -> bool:
    return day >= today - timedelta(DAILY_KEEP) or day.isoweekday() == 7


async def refresh(session: AsyncSession, now: datetime) -> None:
    """Recompute each permitted source after new collection, at most hourly."""
    today = now.date()
    sources: dict[str, list[TsMetric]] = defaultdict(list)
    for source, metric in await session.execute(
        select(TsSource, TsMetric).join(TsMetric, TsMetric.source == TsSource.code)
    ):
        if access(source, metric)[1] and metric.grain_days == 1:
            sources[source.code].append(metric)

    for code, metrics in sources.items():
        runs = (TsRun.source == code, TsRun.kind != KIND)
        if await session.scalar(
            select(func.count()).where(
                *runs, TsRun.status == "running", TsRun.started_at > now - timedelta(hours=1)
            )
        ):
            continue
        changed = await session.scalar(select(func.max(TsRun.finished_at)).where(*runs))
        last = await session.scalar(
            select(func.max(TsRun.finished_at)).where(TsRun.source == code, TsRun.kind == KIND)
        )
        remapped = last is not None and bool(
            await session.scalar(
                select(func.count()).where(
                    *runs, TsRun.kind.in_(("mapping", "backfill")), TsRun.finished_at > last
                )
            )
        )
        if (
            last is not None
            and not remapped
            and (now - last < REFRESH_EVERY or (changed or last) <= last)
        ):
            continue

        written = 0
        for metric in metrics:
            observed = (
                select(TsObservation.day)
                .join(TsSeries, TsSeries.id == TsObservation.series_id)
                .where(TsSeries.metric_id == metric.id)
            )
            latest = await session.scalar(observed.order_by(TsObservation.day.desc()).limit(1))
            if latest is None:
                continue
            stored = await session.scalar(
                select(func.max(TsAggregate.day)).where(
                    TsAggregate.metric_id == metric.id,
                    TsAggregate.method_version == METHOD_VERSION,
                )
            )
            oldest = latest - timedelta(HISTORY_DAYS)
            # Revisit recent days for revisions; rebuild history at first and after a remap or backfill.
            begin = (
                oldest
                if stored is None or remapped
                else max(oldest, stored - timedelta(RECENT_DAYS))
            )
            begin = max(begin, await session.scalar(observed.order_by(TsObservation.day).limit(1)))
            days = [
                d
                for d in (begin + timedelta(i) for i in range((latest - begin).days + 1))
                if _kept(d, today)
            ]
            subjects = await _subjects(session, metric.id)
            for start in range(0, len(days), 14):
                written += await aggregate_metric(
                    session, metric, days[start : start + 14], subjects
                )
                await session.commit()
        await session.execute(
            delete(TsAggregate).where(
                TsAggregate.day < today - timedelta(DAILY_KEEP),
                extract("isodow", TsAggregate.day) != 7,
            )
        )
        run = await get_run(session, code, KIND, today, now)
        finish_run(run, now, "ok", written, written)
        await session.commit()
