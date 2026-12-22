from datetime import date
from decimal import Decimal

import pytest

from mvs_index.analysis.fx import MissingFxRateError, convert_via_usd, rate_on_or_before


def test_rate_on_exact_date() -> None:
    rates = {date(2026, 12, 21): Decimal("150.0"), date(2026, 12, 22): Decimal("151.0")}
    quote = rate_on_or_before(rates, date(2026, 12, 22))
    assert quote.rate == Decimal("151.0")
    assert quote.stale is False


def test_rate_uses_previous_date_and_marks_stale() -> None:
    rates = {date(2026, 12, 18): Decimal("149.5")}
    quote = rate_on_or_before(rates, date(2026, 12, 21))
    assert quote.rate == Decimal("149.5")
    assert quote.rate_date == date(2026, 12, 18)
    assert quote.stale is True


def test_missing_rate_does_not_invent_a_number() -> None:
    with pytest.raises(MissingFxRateError):
        rate_on_or_before({}, date(2026, 12, 22))


def test_convert_jpy_to_usd_uses_that_days_rate() -> None:
    usd_rates = {
        "JPY": {
            date(2026, 12, 21): Decimal("150"),
            date(2026, 12, 22): Decimal("200"),
        }
    }
    amount, rate_date, stale = convert_via_usd(
        Decimal("300"), "JPY", "USD", date(2026, 12, 21), usd_rates
    )
    assert amount == Decimal("2")
    assert rate_date == date(2026, 12, 21)
    assert stale is False


def test_convert_usd_to_uah() -> None:
    usd_rates = {"UAH": {date(2026, 12, 22): Decimal("42")}}
    amount, _, stale = convert_via_usd(
        Decimal("10"), "USD", "UAH", date(2026, 12, 22), usd_rates
    )
    assert amount == Decimal("420")
    assert stale is False
