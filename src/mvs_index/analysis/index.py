from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from mvs_index.analysis.fx import convert_via_usd


@dataclass(frozen=True)
class IndexConstituentWeight:
    symbol: str
    weight: Decimal
    currency: str


@dataclass(frozen=True)
class IndexVersionSpec:
    valid_from: date
    constituents: tuple[IndexConstituentWeight, ...]


@dataclass(frozen=True)
class ClosePoint:
    session_date: date
    close: Decimal
    currency: str


@dataclass(frozen=True)
class IndexPoint:
    session_date: date
    value: Decimal
    stale: bool


def daily_return(previous_close: Decimal, current_close: Decimal) -> Decimal:
    if previous_close == 0:
        raise ValueError("previous close must not be zero")
    return current_close / previous_close - Decimal(1)


def weighted_return(
    returns: Mapping[str, Decimal], weights: Mapping[str, Decimal]
) -> Decimal:
    total_weight = sum(weights.values(), Decimal(0))
    if total_weight == 0:
        raise ValueError("index weights must not sum to zero")
    weighted = sum((weights[symbol] * returns[symbol] for symbol in weights), Decimal(0))
    return weighted / total_weight


def next_index_value(previous_value: Decimal, period_return: Decimal) -> Decimal:
    return previous_value * (Decimal(1) + period_return)


def version_on(versions: Sequence[IndexVersionSpec], day: date) -> IndexVersionSpec:
    eligible = [version for version in versions if version.valid_from <= day]
    if not eligible:
        raise ValueError(f"no index version on {day.isoformat()}")
    return max(eligible, key=lambda version: version.valid_from)


def compute_index_series(
    *,
    start_date: date,
    base_value: Decimal,
    base_currency: str,
    versions: Sequence[IndexVersionSpec],
    closes: Mapping[str, Sequence[ClosePoint]],
    usd_rates: Mapping[str, Mapping[date, Decimal]],
    session_dates: Sequence[date],
) -> list[IndexPoint]:
    """Weighted index of daily returns in one base currency.

    Starts at `base_value` on `start_date`. A later version applies from its
    `valid_from` date and does not rewrite earlier points. If a constituent
    has no close on a session, the last close is carried forward and the
    point is marked stale.
    """
    ordered_dates = [day for day in session_dates if day >= start_date]
    if not ordered_dates or ordered_dates[0] != start_date:
        raise ValueError("session_dates must include the start date")

    last_close: dict[str, ClosePoint] = {}
    previous_base_close: dict[str, Decimal] = {}
    points: list[IndexPoint] = []
    current_value = base_value

    for day in ordered_dates:
        version = version_on(versions, day)
        stale = False
        today_base: dict[str, Decimal] = {}

        for constituent in version.constituents:
            point, carried = _close_on_or_before(closes[constituent.symbol], day)
            last_close[constituent.symbol] = point
            stale = stale or carried or point.session_date != day
            converted, _, fx_stale = convert_via_usd(
                point.close,
                constituent.currency,
                base_currency,
                day,
                usd_rates,
            )
            stale = stale or fx_stale
            today_base[constituent.symbol] = converted

        if day == start_date:
            previous_base_close = today_base
            points.append(IndexPoint(session_date=day, value=current_value, stale=stale))
            continue

        returns = {
            symbol: daily_return(previous_base_close[symbol], today_base[symbol])
            for symbol in today_base
        }
        weights = {item.symbol: item.weight for item in version.constituents}
        current_value = next_index_value(current_value, weighted_return(returns, weights))
        previous_base_close = today_base
        points.append(IndexPoint(session_date=day, value=current_value, stale=stale))

    return points


def _close_on_or_before(points: Sequence[ClosePoint], day: date) -> tuple[ClosePoint, bool]:
    eligible = [point for point in points if point.session_date <= day]
    if not eligible:
        raise ValueError(f"no close on or before {day.isoformat()}")
    chosen = max(eligible, key=lambda point: point.session_date)
    return chosen, chosen.session_date != day
