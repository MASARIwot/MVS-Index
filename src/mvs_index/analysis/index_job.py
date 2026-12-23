from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.fx import MissingFxRateError
from mvs_index.analysis.index import (
    ClosePoint,
    IndexConstituentWeight,
    IndexVersionSpec,
    compute_index_series,
    daily_return,
)
from mvs_index.analysis.quotes import load_usd_rates
from mvs_index.db.models import DailyPrice, IndexConstituent, IndexValue, IndexVersion, Ticker

INDEX_BASE_CURRENCY = "USD"
INDEX_BASE_VALUE = Decimal(100)


class IndexJob:
    """Builds the stored index from daily closes. Missing FX skips the index."""

    async def run(self, session: AsyncSession) -> str:
        tickers = (
            await session.execute(select(Ticker).where(Ticker.active.is_(True)).order_by(Ticker.symbol))
        ).scalars().all()
        priced: list[tuple[Ticker, list[DailyPrice]]] = []
        for ticker in tickers:
            prices = (
                await session.execute(
                    select(DailyPrice)
                    .where(DailyPrice.ticker_id == ticker.id)
                    .order_by(DailyPrice.session_date)
                )
            ).scalars().all()
            if prices:
                priced.append((ticker, list(prices)))
        if not priced:
            return "index:skipped"

        version = await self._version(session, priced)
        if version is None:
            return "index:skipped"

        constituents = (
            await session.execute(
                select(IndexConstituent).where(IndexConstituent.version_id == version.id)
            )
        ).scalars().all()
        constituent_ids = {item.ticker_id for item in constituents}
        closes = {
            ticker.symbol: [
                ClosePoint(price.session_date, price.close, ticker.currency) for price in prices
            ]
            for ticker, prices in priced
            if ticker.id in constituent_ids
        }
        session_dates = sorted({point.session_date for series in closes.values() for point in series})
        session_dates = [day for day in session_dates if day >= version.start_date]
        if not session_dates or session_dates[0] != version.start_date:
            return "index:skipped"

        weights: list[IndexConstituentWeight] = []
        for item in constituents:
            weights.append(
                IndexConstituentWeight(
                    symbol=await self._symbol(session, item.ticker_id),
                    weight=item.weight,
                    currency=await self._currency(session, item.ticker_id),
                )
            )
        specs = [IndexVersionSpec(valid_from=version.valid_from, constituents=tuple(weights))]
        usd_rates = await load_usd_rates(session)
        try:
            points = compute_index_series(
                start_date=version.start_date,
                base_value=version.base_value,
                base_currency=version.base_currency,
                versions=specs,
                closes=closes,
                usd_rates=usd_rates,
                session_dates=session_dates,
            )
        except (MissingFxRateError, ValueError, KeyError):
            return "index:skipped"

        for point in points:
            statement = insert(IndexValue).values(
                version_id=version.id,
                session_date=point.session_date,
                value=point.value,
                stale=point.stale,
            )
            statement = statement.on_conflict_do_update(
                constraint="index_values_version_id_session_date_key",
                set_={"value": statement.excluded.value, "stale": statement.excluded.stale},
            )
            await session.execute(statement)
        await session.commit()
        return f"index:{len(points)}"

    async def day_change_on(self, session: AsyncSession, day: date) -> Decimal | None:
        version = await session.scalar(select(IndexVersion).order_by(IndexVersion.valid_from.desc()))
        if version is None:
            return None
        rows = (
            await session.execute(
                select(IndexValue)
                .where(IndexValue.version_id == version.id, IndexValue.session_date <= day)
                .order_by(IndexValue.session_date)
            )
        ).scalars().all()
        if len(rows) < 2:
            return None
        try:
            return daily_return(rows[-2].value, rows[-1].value)
        except ValueError:
            return None

    async def _version(
        self,
        session: AsyncSession,
        priced: list[tuple[Ticker, list[DailyPrice]]],
    ) -> IndexVersion | None:
        existing = await session.scalar(select(IndexVersion).order_by(IndexVersion.valid_from))
        if existing is not None:
            return existing
        start_date = max(prices[0].session_date for _ticker, prices in priced)
        version = IndexVersion(
            valid_from=start_date,
            base_currency=INDEX_BASE_CURRENCY,
            start_date=start_date,
            base_value=INDEX_BASE_VALUE,
        )
        session.add(version)
        await session.flush()
        weight = Decimal(1)
        for ticker, _prices in priced:
            session.add(IndexConstituent(version_id=version.id, ticker_id=ticker.id, weight=weight))
        await session.commit()
        return version

    async def _symbol(self, session: AsyncSession, ticker_id: int) -> str:
        ticker = await session.get(Ticker, ticker_id)
        if ticker is None:
            raise KeyError(ticker_id)
        return ticker.symbol

    async def _currency(self, session: AsyncSession, ticker_id: int) -> str:
        ticker = await session.get(Ticker, ticker_id)
        if ticker is None:
            raise KeyError(ticker_id)
        return ticker.currency
