from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from mvs_index.collection.errors import ProviderError, describe_error
from mvs_index.collection.ports import DailyBar, TextFetcher
from mvs_index.collection.symbols import stooq_symbol

STOOQ_CSV_URL = "https://stooq.com/q/d/l/"


def parse_stooq_csv(payload: str, start: date, end: date) -> list[DailyBar]:
    text = payload.lstrip("\ufeff").strip()
    if not text or not text.lower().startswith("date,"):
        raise ProviderError("stooq did not return a daily CSV")
    reader = csv.DictReader(io.StringIO(text))
    bars: list[DailyBar] = []
    for row in reader:
        normalized = {str(key).strip().lower(): (value or "").strip() for key, value in row.items()}
        try:
            session = datetime.strptime(normalized["date"], "%Y-%m-%d").date()
            close = Decimal(normalized["close"])
        except (KeyError, ValueError, InvalidOperation) as exc:
            raise ProviderError("stooq CSV row is incomplete") from exc
        if session < start or session > end:
            continue
        bars.append(
            DailyBar(
                session_date=session,
                open=_optional_decimal(normalized.get("open")),
                high=_optional_decimal(normalized.get("high")),
                low=_optional_decimal(normalized.get("low")),
                close=close,
                volume=_optional_decimal(normalized.get("volume")),
            )
        )
    return bars


def _optional_decimal(value: str | None) -> Decimal | None:
    if not value:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


class StooqPriceProvider:
    """Fallback daily-price source: Stooq CSV."""

    name = "stooq"

    def __init__(self, fetcher: TextFetcher, api_key: str = "") -> None:
        self._fetcher = fetcher
        self._api_key = api_key

    async def history(self, symbol: str, start: date, end: date) -> list[DailyBar]:
        query = (
            f"{STOOQ_CSV_URL}?s={stooq_symbol(symbol)}"
            f"&d1={start.strftime('%Y%m%d')}&d2={end.strftime('%Y%m%d')}&i=d"
        )
        if self._api_key:
            query = f"{query}&apikey={self._api_key}"
        try:
            payload = await self._fetcher.get_text(query)
            bars = parse_stooq_csv(payload, start, end)
            if not bars:
                raise ProviderError(f"stooq returned no bars for {symbol}")
            return bars
        except ProviderError as exc:
            exc.safe_description = describe_error(exc, secrets=(self._api_key,))
            raise
