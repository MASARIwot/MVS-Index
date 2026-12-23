from __future__ import annotations

from datetime import date

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import DailyBar, PriceProvider


class FallbackPriceProvider:
    """Try the primary provider, then the fallback. Never invents a bar."""

    name = "yahoo+stooq"

    def __init__(self, primary: PriceProvider, fallback: PriceProvider) -> None:
        self._primary = primary
        self._fallback = fallback

    async def history(self, symbol: str, start: date, end: date) -> list[DailyBar]:
        try:
            bars = await self._primary.history(symbol, start, end)
            if bars:
                return bars
        except ProviderError:
            bars = []
        try:
            fallback_bars = await self._fallback.history(symbol, start, end)
        except ProviderError as exc:
            raise ProviderError(f"no price provider returned bars for {symbol}") from exc
        if not fallback_bars:
            raise ProviderError(f"no price provider returned bars for {symbol}")
        return fallback_bars
