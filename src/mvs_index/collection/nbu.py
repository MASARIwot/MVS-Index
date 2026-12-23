from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import PublishedFxRate, TextFetcher

NBU_RANGE_URL = "https://bank.gov.ua/NBU_Exchange/exchange_site"


def parse_nbu_payload(payload: str) -> list[PublishedFxRate]:
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ProviderError("nbu returned invalid JSON") from exc
    if not isinstance(body, list):
        raise ProviderError("nbu returned an unexpected payload")
    published: list[PublishedFxRate] = []
    for row in body:
        if not isinstance(row, dict):
            continue
        currency = str(row.get("cc") or "").upper()
        if currency != "USD":
            continue
        raw_date = row.get("exchangedate")
        raw_rate = row.get("rate_per_unit", row.get("rate"))
        if raw_date is None or raw_rate is None:
            continue
        try:
            rate_date = datetime.strptime(str(raw_date), "%d.%m.%Y").date()
            rate = Decimal(str(raw_rate))
        except (ValueError, InvalidOperation) as exc:
            raise ProviderError("nbu USD rate is incomplete") from exc
        published.append(
            PublishedFxRate(
                base="USD",
                quote="UAH",
                rate_date=rate_date,
                rate=rate,
                source="nbu",
            )
        )
    return published


class NbuUsdUahProvider:
    """Official NBU USD/UAH rate for each published date."""

    name = "nbu"

    def __init__(self, fetcher: TextFetcher, base_url: str = NBU_RANGE_URL) -> None:
        self._fetcher = fetcher
        self._base_url = base_url

    async def rates(self, start: date, end: date) -> list[PublishedFxRate]:
        url = (
            f"{self._base_url}?start={start.strftime('%Y%m%d')}"
            f"&end={end.strftime('%Y%m%d')}&valcode=usd&sort=exchangedate&order=asc&json"
        )
        payload = await self._fetcher.get_text(url)
        published = parse_nbu_payload(payload)
        return [row for row in published if start <= row.rate_date <= end]
