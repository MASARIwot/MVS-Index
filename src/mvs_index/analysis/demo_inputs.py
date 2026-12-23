from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from mvs_index.analysis.facts import ScoredHeadline, headlines_in_session
from mvs_index.analysis.trading_day import ExchangeCalendar
from mvs_index.analysis.trend import (
    MENTION_LOOKBACK,
    PRICE_LOOKBACK,
    SENTIMENT_WINDOW,
    TrendInputs,
    mention_change,
    price_momentum,
    sentiment_slope,
)


@dataclass(frozen=True)
class MentionTotal:
    snapshot_date: date
    value: Decimal


def assemble_demo_inputs(
    *,
    closes: Sequence[Decimal],
    session_dates: Sequence[date],
    headlines: Sequence[ScoredHeadline],
    mentions: Sequence[MentionTotal],
    exchange: ExchangeCalendar,
    session_date: date,
) -> TrendInputs:
    return TrendInputs(
        price_momentum=_price_momentum(closes),
        sentiment_slope=_sentiment_slope(session_dates, headlines, exchange, session_date),
        mention_change=_mention_change(mentions, session_date),
    )


def daily_session_sentiment(
    headlines: Sequence[ScoredHeadline],
    exchange: ExchangeCalendar,
    session_date: date,
) -> Decimal | None:
    scored = [
        item.score
        for item in headlines_in_session(headlines, exchange, session_date)
        if item.score is not None
    ]
    if not scored:
        return None
    total = sum(scored, Decimal(0))
    return (total / Decimal(len(scored))).quantize(Decimal("0.0001"))


def _price_momentum(closes: Sequence[Decimal]) -> Decimal | None:
    if len(closes) <= PRICE_LOOKBACK:
        return None
    try:
        return price_momentum(list(closes))
    except ValueError:
        return None


def _sentiment_slope(
    session_dates: Sequence[date],
    headlines: Sequence[ScoredHeadline],
    exchange: ExchangeCalendar,
    session_date: date,
) -> Decimal | None:
    eligible = [day for day in session_dates if day <= session_date]
    if len(eligible) < SENTIMENT_WINDOW:
        return None
    window = eligible[-SENTIMENT_WINDOW:]
    values: list[Decimal] = []
    for day in window:
        score = daily_session_sentiment(headlines, exchange, day)
        if score is None:
            return None
        values.append(score)
    try:
        return sentiment_slope(values)
    except ValueError:
        return None


def _mention_change(mentions: Sequence[MentionTotal], session_date: date) -> Decimal | None:
    eligible = [point.value for point in mentions if point.snapshot_date <= session_date]
    if len(eligible) <= MENTION_LOOKBACK:
        return None
    try:
        return mention_change(eligible)
    except ValueError:
        return None
