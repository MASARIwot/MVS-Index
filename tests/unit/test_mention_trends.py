from datetime import date
from decimal import Decimal

from mvs_index.analysis.mention_trends import MentionPoint, compute_mention_trend, sum_series


def test_title_gaining_mentions_and_price_on_those_days() -> None:
    trend = compute_mention_trend(
        [
            MentionPoint(date(2026, 12, 21), Decimal("100")),
            MentionPoint(date(2026, 12, 22), Decimal("130")),
        ],
        {
            date(2026, 12, 21): Decimal("10"),
            date(2026, 12, 22): Decimal("11"),
        },
    )
    assert trend is not None
    assert trend.history_status == "ok"
    assert trend.mention_change == Decimal("0.3")
    assert trend.price_change == Decimal("0.1")


def test_thin_mention_history_is_short() -> None:
    trend = compute_mention_trend([MentionPoint(date(2026, 12, 22), Decimal("100"))])
    assert trend is not None
    assert trend.history_status == "short"
    assert trend.mention_change is None


def test_ticker_mentions_sum_mapped_titles() -> None:
    series = sum_series(
        [
            [MentionPoint(date(2026, 12, 22), Decimal("10"))],
            [MentionPoint(date(2026, 12, 22), Decimal("5"))],
        ]
    )
    assert series == [MentionPoint(date(2026, 12, 22), Decimal("15"))]
