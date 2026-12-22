from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import DailyBar

HistoryLoader = Callable[[str, date, date], Sequence[dict[str, Any]]]


def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if number.is_nan():
        return None
    return number


def bars_from_rows(rows: Sequence[dict[str, Any]]) -> list[DailyBar]:
    bars: list[DailyBar] = []
    for row in rows:
        session = row.get("session_date")
        close = _as_decimal(row.get("close"))
        if not isinstance(session, date) or close is None:
            continue
        bars.append(
            DailyBar(
                session_date=session,
                open=_as_decimal(row.get("open")),
                high=_as_decimal(row.get("high")),
                low=_as_decimal(row.get("low")),
                close=close,
                volume=_as_decimal(row.get("volume")),
            )
        )
    return bars


def load_yahoo_history(symbol: str, start: date, end_exclusive: date) -> list[dict[str, Any]]:
    """Download Yahoo daily history. `end_exclusive` matches yfinance's open end."""
    import yfinance as yf

    frame = yf.Ticker(symbol).history(
        start=start.isoformat(),
        end=end_exclusive.isoformat(),
        interval="1d",
        auto_adjust=False,
        actions=False,
    )
    if frame is None or frame.empty:
        return []
    rows: list[dict[str, Any]] = []
    for index, record in frame.iterrows():
        session = index.date() if hasattr(index, "date") else index
        rows.append(
            {
                "session_date": session,
                "open": record.get("Open"),
                "high": record.get("High"),
                "low": record.get("Low"),
                "close": record.get("Close"),
                "volume": record.get("Volume"),
            }
        )
    return rows


class YahooPriceProvider:
    """Primary daily-price source: Yahoo Finance through yfinance."""

    name = "yahoo"

    def __init__(self, loader: HistoryLoader | None = None) -> None:
        self._loader = loader or load_yahoo_history

    async def history(self, symbol: str, start: date, end: date) -> list[DailyBar]:
        end_exclusive = end + timedelta(days=1)
        try:
            rows = await asyncio.to_thread(self._loader, symbol, start, end_exclusive)
        except Exception as exc:
            raise ProviderError(f"yahoo history failed for {symbol}") from exc
        bars = [
            bar
            for bar in bars_from_rows(rows)
            if start <= bar.session_date <= end
        ]
        if not bars:
            raise ProviderError(f"yahoo returned no bars for {symbol}")
        return bars
