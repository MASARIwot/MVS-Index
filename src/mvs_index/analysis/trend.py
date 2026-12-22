from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from mvs_index.analysis.trading_day import ExchangeCalendar, add_trading_sessions, session_close_utc

RULE_VERSION = "demo-trend-v1"
PRICE_LOOKBACK = 5
SENTIMENT_WINDOW = 7
MENTION_LOOKBACK = 7
PRICE_FLAT_BAND = Decimal("0.005")
SENTIMENT_FLAT_BAND = Decimal("0.02")
MENTION_FLAT_BAND = Decimal("0.05")
HORIZON_SESSIONS = 5


@dataclass(frozen=True)
class TrendInputs:
    price_momentum: Decimal | None
    sentiment_slope: Decimal | None
    mention_change: Decimal | None


@dataclass(frozen=True)
class TrendResult:
    direction: str
    mode: str
    rule_version: str
    horizon_end: date
    score: int


def component_score(value: Decimal, flat_band: Decimal) -> int:
    if value > flat_band:
        return 1
    if value < -flat_band:
        return -1
    return 0


def price_momentum(closes: list[Decimal], lookback: int = PRICE_LOOKBACK) -> Decimal:
    if len(closes) <= lookback:
        raise ValueError("not enough price history")
    start = closes[-(lookback + 1)]
    if start == 0:
        raise ValueError("starting close must not be zero")
    return closes[-1] / start - Decimal(1)


def sentiment_slope(values: list[Decimal], window: int = SENTIMENT_WINDOW) -> Decimal:
    if len(values) < window:
        raise ValueError("not enough sentiment history")
    sample = values[-window:]
    n = Decimal(window)
    xs = [Decimal(i) for i in range(window)]
    mean_x = sum(xs, Decimal(0)) / n
    mean_y = sum(sample, Decimal(0)) / n
    numerator = sum(((x - mean_x) * (y - mean_y) for x, y in zip(xs, sample, strict=True)), Decimal(0))
    denominator = sum(((x - mean_x) ** 2 for x in xs), Decimal(0))
    return numerator / denominator


def mention_change(values: list[Decimal], lookback: int = MENTION_LOOKBACK) -> Decimal:
    if len(values) <= lookback:
        raise ValueError("not enough mention history")
    start = values[-(lookback + 1)]
    if start == 0:
        raise ValueError("starting mentions must not be zero")
    return values[-1] / start - Decimal(1)


def news_before_close(
    published_at: datetime, exchange: ExchangeCalendar, session_date: date
) -> bool:
    if published_at.tzinfo is None:
        raise ValueError("published_at must be timezone-aware")
    return published_at <= session_close_utc(exchange, session_date)


def evaluate_demo_trend(
    inputs: TrendInputs,
    *,
    exchange: ExchangeCalendar,
    session_date: date,
) -> TrendResult:
    horizon_end = add_trading_sessions(exchange, session_date, HORIZON_SESSIONS)

    if inputs.price_momentum is None:
        return TrendResult(
            direction="flat",
            mode="insufficient",
            rule_version=RULE_VERSION,
            horizon_end=horizon_end,
            score=0,
        )

    price_score = component_score(inputs.price_momentum, PRICE_FLAT_BAND)
    has_sentiment = inputs.sentiment_slope is not None
    has_mentions = inputs.mention_change is not None

    if not has_sentiment or not has_mentions:
        direction = _direction_from_score(price_score)
        return TrendResult(
            direction=direction,
            mode="price_only",
            rule_version=RULE_VERSION,
            horizon_end=horizon_end,
            score=price_score,
        )

    score = (
        price_score
        + component_score(inputs.sentiment_slope, SENTIMENT_FLAT_BAND)
        + component_score(inputs.mention_change, MENTION_FLAT_BAND)
    )
    return TrendResult(
        direction=_direction_from_score(score, full=True),
        mode="full",
        rule_version=RULE_VERSION,
        horizon_end=horizon_end,
        score=score,
    )


def _direction_from_score(score: int, *, full: bool = False) -> str:
    if full:
        if score >= 2:
            return "up"
        if score <= -2:
            return "down"
        return "flat"
    if score > 0:
        return "up"
    if score < 0:
        return "down"
    return "flat"
