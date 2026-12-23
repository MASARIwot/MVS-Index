"""Read stored daily closes and stored index values. Does not compute a new series."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import DailyPrice, IndexValue, IndexVersion, Ticker


async def price_history_payload(
    session: AsyncSession,
    as_of: str,
    symbol: str,
) -> dict[str, object] | None:
    ticker = await session.scalar(select(Ticker).where(Ticker.symbol == symbol))
    if ticker is None:
        return None
    rows = (
        await session.execute(
            select(DailyPrice)
            .where(DailyPrice.ticker_id == ticker.id)
            .order_by(DailyPrice.session_date)
        )
    ).scalars().all()
    return {
        "as_of": as_of,
        "symbol": ticker.symbol,
        "name_en": ticker.name_en,
        "name_uk": ticker.name_uk,
        "currency": ticker.currency,
        "items": [
            {
                "session_date": row.session_date.isoformat(),
                "close": str(row.close),
                "stale": bool(row.stale),
            }
            for row in rows
        ],
    }


async def index_history_payload(session: AsyncSession, as_of: str) -> dict[str, object]:
    version = await session.scalar(select(IndexVersion).order_by(IndexVersion.valid_from.desc()))
    payload: dict[str, object] = {
        "as_of": as_of,
        "currency": None,
        "base_value": None,
        "start_date": None,
        "items": [],
    }
    if version is None:
        return payload
    payload["currency"] = version.base_currency
    payload["base_value"] = str(version.base_value)
    payload["start_date"] = version.start_date.isoformat()
    rows = (
        await session.execute(
            select(IndexValue)
            .where(IndexValue.version_id == version.id)
            .order_by(IndexValue.session_date)
        )
    ).scalars().all()
    payload["items"] = [
        {
            "session_date": row.session_date.isoformat(),
            "value": str(row.value),
            "stale": bool(row.stale),
        }
        for row in rows
    ]
    return payload
