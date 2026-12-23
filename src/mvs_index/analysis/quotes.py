from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.fx import MissingFxRateError, convert_via_usd, rate_on_or_before
from mvs_index.db.models import DailyPrice, FxRate, Ticker


async def _fx_series(session: AsyncSession, quote: str) -> dict[date, Decimal]:
    rows = (
        await session.execute(
            select(FxRate.rate_date, FxRate.rate).where(FxRate.base == "USD", FxRate.quote == quote)
        )
    ).all()
    return {row.rate_date: row.rate for row in rows}


async def load_usd_rates(session: AsyncSession) -> dict[str, dict[date, Decimal]]:
    return {
        "JPY": await _fx_series(session, "JPY"),
        "UAH": await _fx_series(session, "UAH"),
    }


def quote_payload(series: dict[date, Decimal], requested: date, source: str) -> dict[str, object] | None:
    if not series:
        return None
    try:
        quote = rate_on_or_before(series, requested)
    except MissingFxRateError:
        return None
    return {
        "rate": str(quote.rate),
        "rate_date": quote.rate_date.isoformat(),
        "requested_date": requested.isoformat(),
        "stale": quote.stale,
        "source": source,
    }


async def latest_fx_payload(session: AsyncSession, requested: date) -> dict[str, object]:
    usd_rates = await load_usd_rates(session)
    sources = {
        row.quote: row.source
        for row in (
            await session.execute(select(FxRate).where(FxRate.base == "USD"))
        ).scalars().all()
    }
    return {
        "requested_date": requested.isoformat(),
        "usd_jpy": quote_payload(usd_rates["JPY"], requested, sources.get("JPY", "ecb")),
        "usd_uah": quote_payload(usd_rates["UAH"], requested, sources.get("UAH", "nbu")),
    }


async def latest_price_payloads(session: AsyncSession) -> list[dict[str, object]]:
    usd_rates = await load_usd_rates(session)
    tickers = (await session.execute(select(Ticker).order_by(Ticker.symbol))).scalars().all()
    items: list[dict[str, object]] = []
    for ticker in tickers:
        price = (
            await session.execute(
                select(DailyPrice)
                .where(DailyPrice.ticker_id == ticker.id)
                .order_by(DailyPrice.session_date.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        item: dict[str, object] = {
            "symbol": ticker.symbol,
            "name_en": ticker.name_en,
            "name_uk": ticker.name_uk,
            "exchange": ticker.exchange,
            "currency": ticker.currency,
            "session_date": None,
            "close": None,
            "volume": None,
            "converted": None,
            "stale": True,
        }
        if price is None:
            items.append(item)
            continue
        item["session_date"] = price.session_date.isoformat()
        item["close"] = str(price.close)
        item["volume"] = str(price.volume) if price.volume is not None else None
        item["converted"] = _convert_close(price.close, ticker.currency, price.session_date, usd_rates)
        item["stale"] = bool(price.stale)
        items.append(item)
    return items


def _convert_close(
    close: Decimal,
    currency: str,
    session_date: date,
    usd_rates: dict[str, dict[date, Decimal]],
) -> dict[str, object] | None:
    converted: dict[str, object] = {}
    stale = False
    rate_dates: list[date] = []
    try:
        for target in ("USD", "JPY", "UAH"):
            amount, rate_date, used_stale = convert_via_usd(
                close, currency, target, session_date, usd_rates
            )
            converted[target] = str(amount)
            rate_dates.append(rate_date)
            stale = stale or used_stale
    except MissingFxRateError:
        return None
    converted["rate_date"] = min(rate_dates).isoformat() if rate_dates else session_date.isoformat()
    converted["stale"] = stale
    return converted
