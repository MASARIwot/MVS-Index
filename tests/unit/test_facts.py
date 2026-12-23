from datetime import UTC, date, datetime
from decimal import Decimal

from mvs_index.analysis.facts import (
    PricePoint,
    ScoredHeadline,
    average_sentiment,
    compute_fact,
    day_change,
    headlines_in_session,
    move_versus_index,
    period_change,
)
from mvs_index.analysis.trading_day import get_exchange


def test_day_and_period_change() -> None:
    assert day_change(Decimal("100"), Decimal("110")) == Decimal("0.10000000")
    closes = [Decimal("100")] + [Decimal("100")] * 19 + [Decimal("120")]
    change, sessions = period_change(closes)
    assert sessions == 20
    assert change == Decimal("0.20000000")


def test_period_change_uses_available_history() -> None:
    change, sessions = period_change([Decimal("50"), Decimal("55")])
    assert sessions == 1
    assert change == Decimal("0.10000000")


def test_move_versus_index() -> None:
    assert move_versus_index(Decimal("0.03"), Decimal("0.01")) == Decimal("0.02000000")


def test_missing_sentiment_leaves_fact_sentiment_empty() -> None:
    tokyo = get_exchange("XTKS")
    fact = compute_fact(
        [
            PricePoint(date(2026, 12, 21), Decimal("100"), Decimal("10")),
            PricePoint(date(2026, 12, 22), Decimal("110"), Decimal("12")),
        ],
        [
            ScoredHeadline(datetime(2026, 12, 22, 5, 0, tzinfo=UTC), None),
        ],
        tokyo,
        index_day_change=Decimal("0.02"),
    )
    assert fact is not None
    assert fact.day_change == Decimal("0.10000000")
    assert fact.news_sentiment is None
    assert fact.news_headline_count == 1
    assert fact.vs_index == Decimal("0.08000000")
    assert fact.volume == Decimal("12")


def test_news_after_close_is_excluded_from_facts() -> None:
    tokyo = get_exchange("XTKS")
    session = date(2026, 12, 22)
    before = ScoredHeadline(datetime(2026, 12, 22, 6, 0, tzinfo=UTC), Decimal("0.4"))
    after = ScoredHeadline(datetime(2026, 12, 22, 7, 0, tzinfo=UTC), Decimal("-0.9"))
    selected = headlines_in_session([before, after], tokyo, session)
    assert selected == [before]
    assert average_sentiment([before.score]) == Decimal("0.4000")
