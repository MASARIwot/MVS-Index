from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.trading_day import get_exchange, is_trading_day
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import ProviderError, log_provider_failure
from mvs_index.collection.ports import PriceProvider
from mvs_index.collection.schedule import latest_collectable_session, parse_run_at
from mvs_index.collection.store import active_tickers, last_price_date, upsert_daily_bar
from mvs_index.db.models import CollectionSetting


class PriceCollector:
    """Stores daily bars labeled with each ticker exchange's own session date."""

    name = "prices"

    def __init__(
        self,
        provider: PriceProvider,
        clock: Clock,
        backfill_days: int = 730,
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._backfill_days = backfill_days

    async def collect(self, session: AsyncSession) -> str:
        now = self._clock.now()
        settings = {
            row.exchange: row
            for row in (await session.execute(select(CollectionSetting))).scalars().all()
        }
        stored = 0
        failed = 0
        for ticker in await active_tickers(session):
            setting = settings.get(ticker.exchange)
            if setting is not None and not setting.enabled:
                continue
            exchange = get_exchange(ticker.exchange)
            run_at = parse_run_at(setting.run_at_local) if setting is not None else None
            latest = latest_collectable_session(exchange, now, run_at)
            previous = await last_price_date(session, ticker.id)
            if previous is None:
                start = latest - timedelta(days=self._backfill_days)
            else:
                start = previous + timedelta(days=1)
            if start > latest:
                continue
            try:
                bars = await self._provider.history(ticker.symbol, start, latest)
            except ProviderError as exc:
                if not exc.logged:
                    log_provider_failure(ticker.symbol, start, latest, self._provider.name, exc)
                failed += 1
                continue
            for bar in bars:
                if bar.session_date < start or bar.session_date > latest:
                    continue
                if not is_trading_day(exchange, bar.session_date):
                    continue
                await upsert_daily_bar(session, ticker.id, bar)
                stored += 1
        await session.commit()
        return f"prices:{stored}:failed:{failed}"
