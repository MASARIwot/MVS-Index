from __future__ import annotations

from datetime import date

from mvs_index.collection.errors import ProviderError, log_provider_failure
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
            log_provider_failure(
                symbol, start, end, self._primary.name,
                ProviderError(f"{self._primary.name} returned no bars for {symbol}"),
            )
        except ProviderError as exc:
            log_provider_failure(symbol, start, end, self._primary.name, exc)
        try:
            fallback_bars = await self._fallback.history(symbol, start, end)
        except ProviderError as exc:
            log_provider_failure(symbol, start, end, self._fallback.name, exc)
            error = ProviderError(f"no price provider returned bars for {symbol}")
            error.logged = True
            raise error from exc
        if not fallback_bars:
            log_provider_failure(
                symbol, start, end, self._fallback.name,
                ProviderError(f"{self._fallback.name} returned no bars for {symbol}"),
            )
            error = ProviderError(f"no price provider returned bars for {symbol}")
            error.logged = True
            raise error
        return fallback_bars
