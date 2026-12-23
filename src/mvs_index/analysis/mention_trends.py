from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

HISTORY_OK = "ok"
HISTORY_SHORT = "short"


@dataclass(frozen=True)
class MentionPoint:
    snapshot_date: date
    value: Decimal


@dataclass(frozen=True)
class TrendValues:
    as_of_date: date
    previous_date: date | None
    previous_value: Decimal | None
    current_value: Decimal
    mention_change: Decimal | None
    price_change: Decimal | None
    history_status: str


def mention_change(previous: Decimal, current: Decimal) -> Decimal | None:
    if previous == 0:
        return None
    return current / previous - Decimal(1)


def price_change_on_dates(
    closes: Mapping[date, Decimal],
    start: date,
    end: date,
) -> Decimal | None:
    start_close = _close_on_or_before(closes, start)
    end_close = _close_on_or_before(closes, end)
    if start_close is None or end_close is None or start_close == 0:
        return None
    return end_close / start_close - Decimal(1)


def compute_mention_trend(
    points: Sequence[MentionPoint],
    closes: Mapping[date, Decimal] | None = None,
) -> TrendValues | None:
    if not points:
        return None
    ordered = sorted(points, key=lambda point: point.snapshot_date)
    latest = ordered[-1]
    if len(ordered) < 2:
        return TrendValues(
            as_of_date=latest.snapshot_date,
            previous_date=None,
            previous_value=None,
            current_value=latest.value,
            mention_change=None,
            price_change=None,
            history_status=HISTORY_SHORT,
        )
    previous = ordered[-2]
    change = mention_change(previous.value, latest.value)
    price = None
    if closes:
        price = price_change_on_dates(closes, previous.snapshot_date, latest.snapshot_date)
    status = HISTORY_OK if change is not None else HISTORY_SHORT
    return TrendValues(
        as_of_date=latest.snapshot_date,
        previous_date=previous.snapshot_date,
        previous_value=previous.value,
        current_value=latest.value,
        mention_change=change,
        price_change=price,
        history_status=status,
    )


def sum_series(series: Sequence[Sequence[MentionPoint]]) -> list[MentionPoint]:
    totals: dict[date, Decimal] = {}
    for points in series:
        for point in points:
            totals[point.snapshot_date] = totals.get(point.snapshot_date, Decimal(0)) + point.value
    return [
        MentionPoint(snapshot_date=day, value=totals[day])
        for day in sorted(totals)
    ]


def _close_on_or_before(closes: Mapping[date, Decimal], day: date) -> Decimal | None:
    eligible = [session for session in closes if session <= day]
    if not eligible:
        return None
    return closes[max(eligible)]
