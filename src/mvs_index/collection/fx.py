from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import FxProvider
from mvs_index.collection.store import last_fx_date, upsert_fx_rate


class FxCollector:
    """Stores published USD/JPY and USD/UAH rates. Missing dates stay missing."""

    name = "fx"

    def __init__(
        self,
        usd_jpy: FxProvider,
        usd_uah: FxProvider,
        clock: Clock,
        backfill_days: int = 730,
        overlap_days: int = 7,
    ) -> None:
        self._usd_jpy = usd_jpy
        self._usd_uah = usd_uah
        self._clock = clock
        self._backfill_days = backfill_days
        self._overlap_days = overlap_days

    async def collect(self, session: AsyncSession) -> str:
        today = self._clock.now().date()
        stored = 0
        failed = 0
        for provider, quote in ((self._usd_jpy, "JPY"), (self._usd_uah, "UAH")):
            start = await self._start_date(session, quote, today)
            if start > today:
                continue
            try:
                published = await provider.rates(start, today)
            except ProviderError:
                failed += 1
                continue
            for row in published:
                if row.rate_date < start or row.rate_date > today:
                    continue
                await upsert_fx_rate(session, row)
                stored += 1
        await session.commit()
        return f"fx:{stored}:failed:{failed}"

    async def _start_date(self, session: AsyncSession, quote: str, today: date) -> date:
        previous = await last_fx_date(session, "USD", quote)
        if previous is None:
            return today - timedelta(days=self._backfill_days)
        return previous - timedelta(days=self._overlap_days)
