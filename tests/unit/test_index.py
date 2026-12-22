from datetime import date
from decimal import Decimal

from mvs_index.analysis.index import (
    ClosePoint,
    IndexConstituentWeight,
    IndexVersionSpec,
    compute_index_series,
    daily_return,
    next_index_value,
    weighted_return,
)


def test_daily_return() -> None:
    assert daily_return(Decimal("100"), Decimal("110")) == Decimal("0.1")


def test_weighted_return_normalizes_weights() -> None:
    result = weighted_return(
        {"AAA": Decimal("0.10"), "BBB": Decimal("0.00")},
        {"AAA": Decimal("1"), "BBB": Decimal("1")},
    )
    assert result == Decimal("0.05")


def test_index_starts_at_base_and_compounds() -> None:
    versions = [
        IndexVersionSpec(
            valid_from=date(2026, 1, 2),
            constituents=(
                IndexConstituentWeight("AAA", Decimal("1"), "USD"),
                IndexConstituentWeight("BBB", Decimal("1"), "USD"),
            ),
        )
    ]
    closes = {
        "AAA": [
            ClosePoint(date(2026, 1, 2), Decimal("100"), "USD"),
            ClosePoint(date(2026, 1, 5), Decimal("110"), "USD"),
        ],
        "BBB": [
            ClosePoint(date(2026, 1, 2), Decimal("50"), "USD"),
            ClosePoint(date(2026, 1, 5), Decimal("50"), "USD"),
        ],
    }
    points = compute_index_series(
        start_date=date(2026, 1, 2),
        base_value=Decimal("100"),
        base_currency="USD",
        versions=versions,
        closes=closes,
        usd_rates={},
        session_dates=[date(2026, 1, 2), date(2026, 1, 5)],
    )
    assert points[0].value == Decimal("100")
    assert points[1].value == next_index_value(Decimal("100"), Decimal("0.05"))


def test_closed_exchange_carries_last_close_and_marks_stale() -> None:
    versions = [
        IndexVersionSpec(
            valid_from=date(2026, 1, 2),
            constituents=(IndexConstituentWeight("AAA", Decimal("1"), "USD"),),
        )
    ]
    closes = {
        "AAA": [
            ClosePoint(date(2026, 1, 2), Decimal("100"), "USD"),
        ]
    }
    points = compute_index_series(
        start_date=date(2026, 1, 2),
        base_value=Decimal("100"),
        base_currency="USD",
        versions=versions,
        closes=closes,
        usd_rates={},
        session_dates=[date(2026, 1, 2), date(2026, 1, 5)],
    )
    assert points[1].stale is True
    assert points[1].value == Decimal("100")


def test_weight_change_does_not_rewrite_history() -> None:
    versions = [
        IndexVersionSpec(
            valid_from=date(2026, 1, 2),
            constituents=(
                IndexConstituentWeight("AAA", Decimal("1"), "USD"),
                IndexConstituentWeight("BBB", Decimal("0"), "USD"),
            ),
        ),
        IndexVersionSpec(
            valid_from=date(2026, 1, 6),
            constituents=(
                IndexConstituentWeight("AAA", Decimal("0"), "USD"),
                IndexConstituentWeight("BBB", Decimal("1"), "USD"),
            ),
        ),
    ]
    closes = {
        "AAA": [
            ClosePoint(date(2026, 1, 2), Decimal("100"), "USD"),
            ClosePoint(date(2026, 1, 5), Decimal("110"), "USD"),
            ClosePoint(date(2026, 1, 6), Decimal("121"), "USD"),
        ],
        "BBB": [
            ClosePoint(date(2026, 1, 2), Decimal("50"), "USD"),
            ClosePoint(date(2026, 1, 5), Decimal("50"), "USD"),
            ClosePoint(date(2026, 1, 6), Decimal("40"), "USD"),
        ],
    }
    points = compute_index_series(
        start_date=date(2026, 1, 2),
        base_value=Decimal("100"),
        base_currency="USD",
        versions=versions,
        closes=closes,
        usd_rates={},
        session_dates=[date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6)],
    )
    # 5 Jan still uses the first version: AAA +10%, BBB 0% with weights 1 and 0.
    assert points[1].value == Decimal("110")
    # 6 Jan uses the new version: BBB -20% from the carried 5 Jan level.
    assert points[2].value == Decimal("88")


def test_index_converts_with_fx_for_that_date() -> None:
    versions = [
        IndexVersionSpec(
            valid_from=date(2026, 1, 2),
            constituents=(IndexConstituentWeight("7203.T", Decimal("1"), "JPY"),),
        )
    ]
    closes = {
        "7203.T": [
            ClosePoint(date(2026, 1, 2), Decimal("1500"), "JPY"),
            ClosePoint(date(2026, 1, 5), Decimal("1500"), "JPY"),
        ]
    }
    usd_rates = {
        "JPY": {
            date(2026, 1, 2): Decimal("150"),
            date(2026, 1, 5): Decimal("100"),
        }
    }
    points = compute_index_series(
        start_date=date(2026, 1, 2),
        base_value=Decimal("100"),
        base_currency="USD",
        versions=versions,
        closes=closes,
        usd_rates=usd_rates,
        session_dates=[date(2026, 1, 2), date(2026, 1, 5)],
    )
    # Local price unchanged, but JPY weakened from 150 to 100 per USD, so USD value rises 50%.
    assert points[1].value == Decimal("150")
