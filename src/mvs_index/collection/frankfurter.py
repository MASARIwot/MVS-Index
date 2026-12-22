from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import PublishedFxRate, TextFetcher

FRANKFURTER_URL = "https://api.frankfurter.app"


def parse_frankfurter_payload(payload: str) -> list[PublishedFxRate]:
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ProviderError("frankfurter returned invalid JSON") from exc
    base = str(body.get("base") or "USD")
    rates = body.get("rates")
    if not isinstance(rates, dict) or not rates:
        raise ProviderError("frankfurter returned no rates")

    published: list[PublishedFxRate] = []
    if "JPY" in rates and "date" in body:
        published.append(_quote(base, date.fromisoformat(str(body["date"])), rates["JPY"]))
        return published

    for day_text, day_rates in rates.items():
        if not isinstance(day_rates, dict) or "JPY" not in day_rates:
            continue
        published.append(_quote(base, date.fromisoformat(str(day_text)), day_rates["JPY"]))
    if not published:
        raise ProviderError("frankfurter returned no USD/JPY rates")
    return published


def _quote(base: str, rate_date: date, raw_rate: object) -> PublishedFxRate:
    try:
        rate = Decimal(str(raw_rate))
    except (InvalidOperation, ValueError) as exc:
        raise ProviderError("frankfurter JPY rate is not numeric") from exc
    return PublishedFxRate(base=base, quote="JPY", rate_date=rate_date, rate=rate, source="ecb")


class FrankfurterUsdJpyProvider:
    """USD/JPY from ECB reference rates via Frankfurter."""

    name = "ecb"

    def __init__(self, fetcher: TextFetcher, base_url: str = FRANKFURTER_URL) -> None:
        self._fetcher = fetcher
        self._base_url = base_url.rstrip("/")

    async def rates(self, start: date, end: date) -> list[PublishedFxRate]:
        url = f"{self._base_url}/{start.isoformat()}..{end.isoformat()}?from=USD&to=JPY"
        payload = await self._fetcher.get_text(url)
        published = parse_frankfurter_payload(payload)
        return [row for row in published if start <= row.rate_date <= end]
