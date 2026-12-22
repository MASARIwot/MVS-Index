from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


class MissingFxRateError(LookupError):
    """No published rate exists on or before the requested date."""


@dataclass(frozen=True)
class FxQuote:
    rate: Decimal
    rate_date: date
    stale: bool


def rate_on_or_before(rates: Mapping[date, Decimal], day: date) -> FxQuote:
    """Return the rate for `day`, or the latest earlier rate. Never invents a number."""
    eligible = [rate_date for rate_date in rates if rate_date <= day]
    if not eligible:
        raise MissingFxRateError(f"no FX rate on or before {day.isoformat()}")
    rate_date = max(eligible)
    return FxQuote(rate=rates[rate_date], rate_date=rate_date, stale=rate_date != day)


def convert_via_usd(
    amount: Decimal,
    source: str,
    target: str,
    day: date,
    usd_rates: Mapping[str, Mapping[date, Decimal]],
) -> tuple[Decimal, date, bool]:
    """Convert `amount` from `source` to `target` using USD quotes for that date.

    `usd_rates[ccy][date]` is units of `ccy` per 1 USD. USD itself is 1.
    The returned date is the oldest rate date used. `stale` is true when any
    leg used an earlier published rate.
    """
    if source == target:
        return amount, day, False

    used_dates: list[date] = []
    stale = False
    usd_amount = amount

    if source != "USD":
        quote = rate_on_or_before(_require_series(usd_rates, source), day)
        usd_amount = amount / quote.rate
        used_dates.append(quote.rate_date)
        stale = stale or quote.stale

    converted = usd_amount
    if target != "USD":
        quote = rate_on_or_before(_require_series(usd_rates, target), day)
        converted = usd_amount * quote.rate
        used_dates.append(quote.rate_date)
        stale = stale or quote.stale

    rate_date = min(used_dates) if used_dates else day
    return converted, rate_date, stale


def _require_series(
    usd_rates: Mapping[str, Mapping[date, Decimal]], currency: str
) -> Mapping[date, Decimal]:
    try:
        return usd_rates[currency]
    except KeyError as exc:
        raise MissingFxRateError(f"no FX series for {currency}") from exc
