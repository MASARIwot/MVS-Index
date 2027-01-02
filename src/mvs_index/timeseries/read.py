"""Public reads of time series and aggregates under each source's terms."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.timeseries_models import (
    TsAggregate,
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsSeries,
    TsSource,
    WikiMapping,
)
from mvs_index.timeseries import aggregates as agg
from mvs_index.timeseries import store

POINT_FLAGS = {
    store.CARRIED_FORWARD: "carried_forward",
    store.BACKFILLED: "backfilled",
    store.INFERRED_ZERO: "inferred_zero",
    store.SUSPECT: "suspect",
}


def _flags(value: int, names: dict[int, str]) -> list[str]:
    return [name for bit, name in names.items() if value & bit]


LOOKBACK_DAYS = 14


def _ratio(value: float | None) -> float | None:
    """Hide single-precision storage noise."""
    return None if value is None else float(f"{value:.6g}")


def _source(source: TsSource) -> dict[str, Any]:
    return {
        "code": source.code,
        "name": source.name,
        "attribution": source.attribution,
        "terms_url": source.terms_url,
    }


def _metric(metric: TsMetric) -> dict[str, Any]:
    return {
        "code": metric.code,
        "version": metric.version,
        "origin": metric.origin,
        "unit": metric.unit,
        "kind": metric.kind,
        "rounding": metric.rounding,
        "definition": metric.definition,
    }


async def _permitted(session: AsyncSession, code: str | None) -> dict[int, tuple]:
    query = select(TsSource, TsMetric).join(TsMetric, TsMetric.source == TsSource.code)
    if code is not None:
        query = query.where(TsMetric.code == code)
    result = {}
    for source, metric in await session.execute(query):
        level, derived = agg.access(source, metric)
        if level == "full" or derived:
            result[metric.id] = (source, metric, level, derived)
    return result


async def read_series(
    session: AsyncSession, title_id: int, code: str | None, start: date, end: date
) -> dict[str, Any] | None:
    """None when the requested metric is unknown or hidden."""
    permitted = await _permitted(session, code)
    if code is not None and not permitted:
        return None
    rows = (
        await session.execute(
            select(TsSeries, TsEntity, TsEntityLink.franchise_key)
            .join(TsEntity, TsEntity.id == TsSeries.entity_id)
            .join(TsEntityLink, TsEntityLink.entity_id == TsEntity.id)
            .where(
                TsEntityLink.title_id == title_id,
                TsEntityLink.valid_to.is_(None),
                TsSeries.metric_id.in_(list(permitted)),
            )
            .order_by(TsSeries.metric_id, TsSeries.geo)
        )
    ).all()
    raw = [s.id for s, _, _ in rows if permitted[s.metric_id][2] == "full"]
    points: dict[int, list] = defaultdict(list)
    if raw:
        for o in (
            await session.execute(
                select(TsObservation)
                .where(TsObservation.series_id.in_(raw), TsObservation.day.between(start, end))
                .order_by(TsObservation.day)
            )
        ).scalars():
            points[o.series_id].append(
                {
                    "day": o.day.isoformat(),
                    "value": o.value,
                    "sample_size": o.sample_size,
                    "flags": _flags(o.flags, POINT_FLAGS),
                }
            )

    latest: dict[tuple, dict] = defaultdict(dict)
    derived = [m for m in {s.metric_id for s, _, _ in rows} if permitted[m][3]]
    if derived:
        keys = {f or str(title_id) for _, _, f in rows}
        found = await session.execute(
            select(TsAggregate, TsSeries.metric_id, TsSeries.geo)
            .join(TsSeries, TsSeries.id == TsAggregate.series_id)
            .where(
                TsAggregate.method_version == agg.METHOD_VERSION,
                TsSeries.metric_id.in_(derived),
                TsSeries.geo.in_({s.geo for s, _, _ in rows}),
                TsAggregate.day.between(max(start, end - timedelta(agg.DAILY_KEEP)), end),
                TsAggregate.subject_key.in_(keys),
            )
            .order_by(TsAggregate.day.desc())
        )
        for a, metric_id, geo in found:
            latest[(metric_id, geo, a.subject_key)].setdefault(
                a.window_days,
                {
                    "window_days": a.window_days,
                    "day": a.day.isoformat(),
                    "actual_days": a.actual_days,
                    "value": a.value,
                    "share": _ratio(a.share),
                    "percentile": _ratio(a.percentile),
                    "coverage": a.coverage,
                    "flags": _flags(a.flags, agg.FLAG_NAMES),
                },
            )

    length = (end - start).days + 1
    items = []
    for s, entity, franchise in rows:
        source, metric, level, _ = permitted[s.metric_id]
        scope = "franchise" if franchise else "title"
        item = {
            "source": _source(source),
            "metric": _metric(metric),
            "access": level,
            "scope": scope,
            "franchise_key": franchise,
            "geo": s.geo,
            "geo_basis": s.geo_basis,
            "entity": {"key": entity.external_key, "url": entity.url, "state": entity.state},
            "aggregates": [
                v
                for _, v in sorted(
                    latest.get((s.metric_id, s.geo, franchise or str(title_id)), {}).items()
                )
            ],
        }
        if level == "full":
            item["points"] = points[s.id]
            item["coverage"] = min(1.0, len(points[s.id]) * metric.grain_days / length)
        items.append(item)
    return {
        "title_id": title_id,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "method_version": agg.METHOD_VERSION,
        "series": items,
    }


async def read_regional(
    session: AsyncSession, comparison: str, window: int, day: date | None, limit: int
) -> dict[str, Any] | None:
    permitted = [p for p in (await _permitted(session, agg.REGIONAL_METRIC)).values() if p[3]]
    if not permitted:
        return None
    source, metric, _, _ = max(permitted, key=lambda p: p[1].version)
    languages = agg.COMPARISONS[comparison]
    geos = [f"lang:{lang}" for lang in languages]
    geo_of = dict(
        (
            await session.execute(
                select(TsSeries.id, TsSeries.geo).where(
                    TsSeries.metric_id == metric.id, TsSeries.geo.in_(geos)
                )
            )
        ).all()
    )
    base = (
        TsAggregate.method_version == agg.METHOD_VERSION,
        TsAggregate.series_id.in_(list(geo_of)),
        TsAggregate.window_days == window,
        agg.franchise_rows(),
    )

    async def load(first: date, last: date) -> dict[date, dict[str, dict[str, agg.Result]]]:
        days: dict[date, dict] = defaultdict(lambda: defaultdict(dict))
        for a in (
            await session.execute(
                select(TsAggregate).where(*base, TsAggregate.day.between(first, last))
            )
        ).scalars():
            days[a.day][geo_of[a.series_id]][a.subject_key] = agg.Result(
                a.value, a.coverage, a.actual_days, a.flags
            )
        return days

    by_geo: dict[str, dict[str, agg.Result]] = {}
    scores: dict = {}
    newest = await session.scalar(
        select(func.max(TsAggregate.day)).where(
            TsAggregate.method_version == agg.METHOD_VERSION,
            agg.of_metric(metric.id),
            TsAggregate.window_days == window,
        )
    )
    if day is None:
        if newest is not None:
            # Prefer the latest recent day with enough shared franchises.
            recent = await load(newest - timedelta(LOOKBACK_DAYS - 1), newest)
            day, by_geo = newest, recent.get(newest, {})
            for candidate in sorted(recent, reverse=True):
                scores = agg.regional(recent[candidate], languages, window)
                if scores:
                    day, by_geo = candidate, recent[candidate]
                    break
    else:
        if newest is not None and day <= newest - timedelta(agg.DAILY_KEEP - 7):
            # Older history keeps one result a week.
            day = (
                await session.scalar(
                    select(func.max(TsAggregate.day)).where(
                        *base, TsAggregate.day.between(day - timedelta(6), day)
                    )
                )
                or day
            )
        by_geo = (await load(day, day)).get(day, {})
        scores = agg.regional(by_geo, languages, window)

    available = {geo: len(by_geo.get(geo, {})) for geo in geos}
    grouped: dict[str, dict[str, dict]] = defaultdict(dict)
    for geo, scored in scores.items():
        for key, (r, share, rank) in scored.items():
            grouped[key][geo] = {
                "value": r.value,
                "share": share,
                "percentile": rank,
                "coverage": r.coverage,
            }

    order = agg.REGION_GEO if set(agg.EUROPE) <= set(languages) else geos[0]
    ranked = sorted(grouped, key=lambda k: (-grouped[k][order]["share"], k))[:limit]
    labels: dict[str, str | None] = {}
    titles: dict[str, list[int]] = defaultdict(list)
    if ranked:
        for m in (
            await session.execute(
                select(WikiMapping)
                .where(WikiMapping.franchise_key.in_(ranked), WikiMapping.status == "mapped")
                .order_by(WikiMapping.title_id)
            )
        ).scalars():
            labels.setdefault(m.franchise_key, m.label)
            titles[m.franchise_key].append(m.title_id)
    statuses = dict(
        (
            await session.execute(
                select(WikiMapping.status, func.count()).group_by(WikiMapping.status)
            )
        ).all()
    )
    return {
        "method_version": agg.METHOD_VERSION,
        "comparison": comparison,
        "comparisons": list(agg.COMPARISONS),
        "languages": list(languages),
        "window_days": window,
        "day": day.isoformat() if day else None,
        "status": "ok" if grouped else "insufficient_data",
        "source": _source(source),
        "metric": _metric(metric),
        "thresholds": {
            "min_views": agg.MIN_VIEWS_28 * window / 28,
            "min_franchises": agg.MIN_FRANCHISES,
            "min_coverage": agg.MIN_COVERAGE,
        },
        "coverage": {
            "titles": statuses,
            "franchises_by_geo": available,
            "common_franchises": len(grouped),
        },
        "items": [
            {
                "franchise_key": k,
                "label": labels.get(k),
                "title_ids": titles[k],
                "regions": grouped[k],
            }
            for k in ranked
        ],
    }
