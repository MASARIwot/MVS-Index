from datetime import UTC, date, datetime
from decimal import Decimal

from mvs_index.analysis.demo_inputs import MentionTotal, assemble_demo_inputs
from mvs_index.analysis.facts import ScoredHeadline
from mvs_index.analysis.trading_day import add_trading_sessions, get_exchange
from mvs_index.analysis.trend import evaluate_demo_trend


def _sessions(exchange_code: str, start: date, count: int) -> list[date]:
    exchange = get_exchange(exchange_code)
    days = [start]
    while len(days) < count:
        days.append(add_trading_sessions(exchange, days[-1], 1))
    return days


def test_full_inputs_when_history_is_long_enough() -> None:
    tokyo = get_exchange("XTKS")
    sessions = _sessions("XTKS", date(2026, 12, 10), 8)
    closes = [Decimal("100") + Decimal(i) for i in range(8)]
    headlines = []
    for index, day in enumerate(sessions):
        published = datetime(day.year, day.month, day.day, 5, 0, tzinfo=UTC)
        headlines.append(ScoredHeadline(published, Decimal("0.1") * index))
    mentions = [
        MentionTotal(day, Decimal("100") + Decimal(i))
        for i, day in enumerate(sessions)
    ]
    inputs = assemble_demo_inputs(
        closes=closes,
        session_dates=sessions,
        headlines=headlines,
        mentions=mentions,
        exchange=tokyo,
        session_date=sessions[-1],
    )
    assert inputs.price_momentum is not None
    assert inputs.sentiment_slope is not None
    assert inputs.mention_change is not None
    result = evaluate_demo_trend(inputs, exchange=tokyo, session_date=sessions[-1])
    assert result.mode == "full"


def test_thin_sentiment_or_mentions_falls_back_to_price() -> None:
    nyse = get_exchange("XNYS")
    sessions = _sessions("XNYS", date(2026, 12, 10), 6)
    closes = [Decimal("100"), Decimal("101"), Decimal("102"), Decimal("103"), Decimal("104"), Decimal("110")]
    inputs = assemble_demo_inputs(
        closes=closes,
        session_dates=sessions,
        headlines=[],
        mentions=[MentionTotal(sessions[-1], Decimal("10"))],
        exchange=nyse,
        session_date=sessions[-1],
    )
    assert inputs.price_momentum == Decimal("0.1")
    assert inputs.sentiment_slope is None
    assert inputs.mention_change is None
    result = evaluate_demo_trend(inputs, exchange=nyse, session_date=sessions[-1])
    assert result.mode == "price_only"
    assert result.direction == "up"


def test_news_after_close_does_not_fill_sentiment_history() -> None:
    tokyo = get_exchange("XTKS")
    sessions = _sessions("XTKS", date(2026, 12, 10), 8)
    closes = [Decimal("100")] * 8
    last = sessions[-1]
    headlines = [
        ScoredHeadline(
            datetime(last.year, last.month, last.day, 7, 0, tzinfo=UTC),
            Decimal("0.5"),
        )
    ]
    mentions = [MentionTotal(day, Decimal("100") + Decimal(i) * 10) for i, day in enumerate(sessions)]
    inputs = assemble_demo_inputs(
        closes=closes,
        session_dates=sessions,
        headlines=headlines,
        mentions=mentions,
        exchange=tokyo,
        session_date=sessions[-1],
    )
    assert inputs.sentiment_slope is None
    result = evaluate_demo_trend(inputs, exchange=tokyo, session_date=sessions[-1])
    assert result.mode == "price_only"


def test_missing_price_history_is_insufficient() -> None:
    nyse = get_exchange("XNYS")
    inputs = assemble_demo_inputs(
        closes=[Decimal("100"), Decimal("101")],
        session_dates=[date(2026, 12, 21), date(2026, 12, 22)],
        headlines=[],
        mentions=[],
        exchange=nyse,
        session_date=date(2026, 12, 22),
    )
    result = evaluate_demo_trend(inputs, exchange=nyse, session_date=date(2026, 12, 22))
    assert result.mode == "insufficient"
