from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from mvs_index.analysis.trading_day import (
    ExchangeCalendar,
    previous_trading_day,
    session_close_utc,
)

PERIOD_SESSIONS = 20


@dataclass(frozen=True)
class PricePoint:
    session_date: date
    close: Decimal
    volume: Decimal | None


@dataclass(frozen=True)
class ScoredHeadline:
    published_at: datetime
    score: Decimal | None


@dataclass(frozen=True)
class FactValues:
    session_date: date
    close: Decimal
    volume: Decimal | None
    day_change: Decimal | None
    period_change: Decimal | None
    period_sessions: int
    news_sentiment: Decimal | None
    news_headline_count: int
    vs_index: Decimal | None


RATIO = Decimal("0.00000001")


def day_change(previous_close: Decimal, current_close: Decimal) -> Decimal:
    if previous_close == 0:
        raise ValueError("previous close must not be zero")
    return (current_close / previous_close - Decimal(1)).quantize(RATIO)


def period_change(
    closes: Sequence[Decimal],
    period: int = PERIOD_SESSIONS,
) -> tuple[Decimal, int] | None:
    """Return the change over up to `period` sessions, and the sessions used."""
    if period < 1:
        raise ValueError("period must be >= 1")
    if len(closes) < 2:
        return None
    sessions = min(period, len(closes) - 1)
    start = closes[-(sessions + 1)]
    if start == 0:
        raise ValueError("starting close must not be zero")
    return (closes[-1] / start - Decimal(1)).quantize(RATIO), sessions


def move_versus_index(ticker_day_change: Decimal, index_day_change: Decimal) -> Decimal:
    return (ticker_day_change - index_day_change).quantize(RATIO)


def average_sentiment(scores: Sequence[Decimal]) -> Decimal | None:
    if not scores:
        return None
    total = sum(scores, Decimal(0))
    return (total / Decimal(len(scores))).quantize(Decimal("0.0001"))


def session_news_window(
    exchange: ExchangeCalendar,
    session_date: date,
) -> tuple[datetime | None, datetime]:
    """News for a session is after the previous close and at or before this close."""
    close_at = session_close_utc(exchange, session_date)
    previous = previous_trading_day(exchange, session_date)
    return session_close_utc(exchange, previous), close_at


def headlines_in_session(
    headlines: Sequence[ScoredHeadline],
    exchange: ExchangeCalendar,
    session_date: date,
) -> list[ScoredHeadline]:
    start, end = session_news_window(exchange, session_date)
    selected: list[ScoredHeadline] = []
    for item in headlines:
        if item.published_at.tzinfo is None:
            raise ValueError("published_at must be timezone-aware")
        if start is not None and item.published_at <= start:
            continue
        if item.published_at <= end:
            selected.append(item)
    return selected


def compute_fact(
    prices: Sequence[PricePoint],
    headlines: Sequence[ScoredHeadline],
    exchange: ExchangeCalendar,
    *,
    index_day_change: Decimal | None = None,
) -> FactValues | None:
    if not prices:
        return None
    ordered = sorted(prices, key=lambda point: point.session_date)
    latest = ordered[-1]
    closes = [point.close for point in ordered]
    day = None
    if len(ordered) >= 2:
        day = day_change(ordered[-2].close, latest.close)
    period = period_change(closes)
    in_session = headlines_in_session(headlines, exchange, latest.session_date)
    scored = [item.score for item in in_session if item.score is not None]
    vs_index = None
    if day is not None and index_day_change is not None:
        vs_index = move_versus_index(day, index_day_change)
    return FactValues(
        session_date=latest.session_date,
        close=latest.close,
        volume=latest.volume,
        day_change=day,
        period_change=None if period is None else period[0],
        period_sessions=0 if period is None else period[1],
        news_sentiment=average_sentiment(scored),
        news_headline_count=len(in_session),
        vs_index=vs_index,
    )
