from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.demo_inputs import MentionTotal, assemble_demo_inputs
from mvs_index.analysis.facts import ScoredHeadline
from mvs_index.analysis.trading_day import get_exchange
from mvs_index.analysis.trend import PRICE_FLAT_BAND, component_score, evaluate_demo_trend
from mvs_index.db.models import (
    DailyPrice,
    DemoTrendCall,
    MentionSnapshot,
    NewsItem,
    Ticker,
    TitleTicker,
)

DISCLAIMER = "Demo, not a buy signal."


class DemoJournal:
    """Writes each demo call and later records the realized result."""

    async def record(self, session: AsyncSession) -> str:
        tickers = (
            await session.execute(select(Ticker).where(Ticker.active.is_(True)).order_by(Ticker.symbol))
        ).scalars().all()
        stored = 0
        for ticker in tickers:
            if await self._record_ticker(session, ticker):
                stored += 1
        await session.commit()
        return f"demo:{stored}"

    async def settle(self, session: AsyncSession) -> str:
        calls = (
            await session.execute(select(DemoTrendCall).where(DemoTrendCall.outcome.is_(None)))
        ).scalars().all()
        settled = 0
        for call in calls:
            if await self._settle_call(session, call):
                settled += 1
        await session.commit()
        return f"settled:{settled}"

    async def _record_ticker(self, session: AsyncSession, ticker: Ticker) -> bool:
        prices = (
            await session.execute(
                select(DailyPrice)
                .where(DailyPrice.ticker_id == ticker.id)
                .order_by(DailyPrice.session_date)
            )
        ).scalars().all()
        if not prices:
            return False
        try:
            exchange = get_exchange(ticker.exchange)
        except KeyError:
            return False
        session_date = prices[-1].session_date
        existing = await session.scalar(
            select(DemoTrendCall).where(
                DemoTrendCall.ticker_id == ticker.id,
                DemoTrendCall.session_date == session_date,
            )
        )
        if existing is not None and existing.outcome is not None:
            return False

        news = (
            await session.execute(select(NewsItem).where(NewsItem.ticker_id == ticker.id))
        ).scalars().all()
        mentions = await self._mention_totals(session, ticker.id)
        inputs = assemble_demo_inputs(
            closes=[price.close for price in prices],
            session_dates=[price.session_date for price in prices],
            headlines=[
                ScoredHeadline(item.published_at, item.sentiment_score) for item in news
            ],
            mentions=mentions,
            exchange=exchange,
            session_date=session_date,
        )
        result = evaluate_demo_trend(inputs, exchange=exchange, session_date=session_date)
        payload = {
            "price_momentum": _decimal_or_none(inputs.price_momentum),
            "sentiment_slope": _decimal_or_none(inputs.sentiment_slope),
            "mention_change": _decimal_or_none(inputs.mention_change),
            "score": result.score,
            "mode": result.mode,
        }
        statement = insert(DemoTrendCall).values(
            ticker_id=ticker.id,
            session_date=session_date,
            rule_version=result.rule_version,
            inputs_json=json.dumps(payload, sort_keys=True),
            direction=result.direction,
            mode=result.mode,
            horizon_end=result.horizon_end,
            outcome=None,
            outcome_return=None,
        )
        statement = statement.on_conflict_do_update(
            constraint="demo_trend_calls_ticker_id_session_date_key",
            set_={
                "rule_version": statement.excluded.rule_version,
                "inputs_json": statement.excluded.inputs_json,
                "direction": statement.excluded.direction,
                "mode": statement.excluded.mode,
                "horizon_end": statement.excluded.horizon_end,
            },
            where=DemoTrendCall.outcome.is_(None),
        )
        await session.execute(statement)
        return True

    async def _settle_call(self, session: AsyncSession, call: DemoTrendCall) -> bool:
        start = await session.scalar(
            select(DailyPrice).where(
                DailyPrice.ticker_id == call.ticker_id,
                DailyPrice.session_date == call.session_date,
            )
        )
        end = await session.scalar(
            select(DailyPrice)
            .where(
                DailyPrice.ticker_id == call.ticker_id,
                DailyPrice.session_date <= call.horizon_end,
            )
            .order_by(DailyPrice.session_date.desc())
            .limit(1)
        )
        if start is None or end is None or end.session_date < call.horizon_end:
            return False
        if start.close == 0:
            return False
        realized = end.close / start.close - Decimal(1)
        call.outcome_return = realized
        score = component_score(realized, PRICE_FLAT_BAND)
        call.outcome = "up" if score > 0 else "down" if score < 0 else "flat"
        return True

    async def _mention_totals(self, session: AsyncSession, ticker_id: int) -> list[MentionTotal]:
        title_ids = (
            await session.execute(
                select(TitleTicker.title_id).where(TitleTicker.ticker_id == ticker_id)
            )
        ).scalars().all()
        if not title_ids:
            return []
        rows = (
            await session.execute(
                select(MentionSnapshot.snapshot_date, MentionSnapshot.value).where(
                    MentionSnapshot.title_id.in_(title_ids)
                )
            )
        ).all()
        totals: dict[date, Decimal] = {}
        for snapshot_date, value in rows:
            totals[snapshot_date] = totals.get(snapshot_date, Decimal(0)) + Decimal(value)
        return [
            MentionTotal(snapshot_date=day, value=totals[day])
            for day in sorted(totals)
        ]


def _decimal_or_none(value: Decimal | None) -> str | None:
    return None if value is None else str(value)
