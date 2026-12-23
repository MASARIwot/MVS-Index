from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from mvs_index.analysis.trading_day import get_exchange
from mvs_index.analysis.trend import (
    RULE_VERSION,
    TrendInputs,
    evaluate_demo_trend,
    mention_change,
    news_before_close,
    price_momentum,
    sentiment_slope,
)


def test_price_momentum_over_five_sessions() -> None:
    closes = [Decimal("100"), Decimal("101"), Decimal("102"), Decimal("103"), Decimal("104"), Decimal("110")]
    assert price_momentum(closes) == Decimal("0.1")


def test_sentiment_slope_positive() -> None:
    values = [Decimal(i) for i in range(7)]
    assert sentiment_slope(values) > 0


def test_mention_change() -> None:
    values = [Decimal("100")] + [Decimal("100")] * 6 + [Decimal("120")]
    assert mention_change(values) == Decimal("0.2")


def test_full_rule_votes_up() -> None:
    tokyo = get_exchange("XTKS")
    result = evaluate_demo_trend(
        TrendInputs(
            price_momentum=Decimal("0.02"),
            sentiment_slope=Decimal("0.05"),
            mention_change=Decimal("0.10"),
        ),
        exchange=tokyo,
        session_date=date(2026, 12, 18),
    )
    assert result.direction == "up"
    assert result.mode == "full"
    assert result.rule_version == RULE_VERSION
    assert result.horizon_end == date(2026, 12, 25)


def test_price_only_when_sentiment_history_is_short() -> None:
    nyse = get_exchange("XNYS")
    result = evaluate_demo_trend(
        TrendInputs(
            price_momentum=Decimal("-0.02"),
            sentiment_slope=None,
            mention_change=None,
        ),
        exchange=nyse,
        session_date=date(2026, 12, 18),
    )
    assert result.mode == "price_only"
    assert result.direction == "down"


def test_price_only_when_only_mentions_are_short() -> None:
    nyse = get_exchange("XNYS")
    result = evaluate_demo_trend(
        TrendInputs(
            price_momentum=Decimal("0.02"),
            sentiment_slope=Decimal("0.05"),
            mention_change=None,
        ),
        exchange=nyse,
        session_date=date(2026, 12, 18),
    )
    assert result.mode == "price_only"
    assert result.direction == "up"


def test_price_only_when_only_sentiment_is_short() -> None:
    tokyo = get_exchange("XTKS")
    result = evaluate_demo_trend(
        TrendInputs(
            price_momentum=Decimal("0.00"),
            sentiment_slope=None,
            mention_change=Decimal("0.20"),
        ),
        exchange=tokyo,
        session_date=date(2026, 12, 18),
    )
    assert result.mode == "price_only"
    assert result.direction == "flat"


def test_insufficient_without_price_history() -> None:
    nyse = get_exchange("XNYS")
    result = evaluate_demo_trend(
        TrendInputs(price_momentum=None, sentiment_slope=None, mention_change=None),
        exchange=nyse,
        session_date=date(2026, 12, 18),
    )
    assert result.mode == "insufficient"


def test_news_after_close_is_excluded() -> None:
    tokyo = get_exchange("XTKS")
    session = date(2026, 12, 22)
    before = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)
    after = datetime(2026, 12, 22, 7, 0, tzinfo=UTC)
    assert news_before_close(before, tokyo, session) is True
    assert news_before_close(after, tokyo, session) is False
    assert after - before == timedelta(hours=1)
