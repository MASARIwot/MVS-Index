"""Telegram-facing public payloads. These functions only read stored rows."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.digest import STATUS_UNAVAILABLE
from mvs_index.analysis.index_read import latest_index_payload
from mvs_index.analysis.quotes import latest_price_payloads
from mvs_index.analysis.telegram import (
    DIGEST_UNAVAILABLE_EN,
    DIGEST_UNAVAILABLE_UK,
    envelope,
    footer,
    index_text,
    price_item_text,
    prices_text,
)
from mvs_index.db.models import Digest, Ticker, TickerFact


async def price_read_payload(
    session: AsyncSession,
    as_of: str,
    symbol: str | None = None,
) -> dict[str, object] | None:
    items = await latest_price_payloads(session)
    if symbol is not None:
        items = [item for item in items if item["symbol"] == symbol]
        if not items:
            return None
    facts = await _latest_day_changes(session)
    decorated: list[dict[str, object]] = []
    for item in items:
        day_change, day_change_session_date = facts.get(str(item["symbol"]), (None, None))
        stale = bool(item.get("stale")) or item.get("close") is None
        text_en = price_item_text(
            language="en",
            symbol=str(item["symbol"]),
            name_en=str(item["name_en"]),
            name_uk=str(item["name_uk"]),
            currency=str(item["currency"]),
            close=None if item.get("close") is None else str(item["close"]),
            session_date=None if item.get("session_date") is None else str(item["session_date"]),
            stale=stale,
            day_change=day_change,
        )
        text_uk = price_item_text(
            language="uk",
            symbol=str(item["symbol"]),
            name_en=str(item["name_en"]),
            name_uk=str(item["name_uk"]),
            currency=str(item["currency"]),
            close=None if item.get("close") is None else str(item["close"]),
            session_date=None if item.get("session_date") is None else str(item["session_date"]),
            stale=stale,
            day_change=day_change,
        )
        row = dict(item)
        row["stale"] = stale
        row["day_change"] = day_change
        row["day_change_session_date"] = day_change_session_date
        row["text"] = {"uk": text_uk, "en": text_en}
        decorated.append(row)
    session_dates = [
        str(item["session_date"]) for item in decorated if item.get("session_date") is not None
    ]
    currencies = {str(item["currency"]) for item in decorated if item.get("close") is not None}
    any_close = any(item.get("close") is not None for item in decorated)
    stale = (not any_close) or any(
        bool(item["stale"]) and item.get("close") is not None for item in decorated
    )
    currency = next(iter(currencies)) if len(currencies) == 1 else None
    return envelope(
        as_of=as_of,
        session_date=max(session_dates) if session_dates else None,
        currency=currency,
        stale=stale,
        text_uk=prices_text("uk", [str(item["text"]["uk"]) for item in decorated], any_close=any_close),
        text_en=prices_text("en", [str(item["text"]["en"]) for item in decorated], any_close=any_close),
        extra={"items": decorated},
    )


async def index_read_payload(session: AsyncSession, as_of: str) -> dict[str, object]:
    stored = await latest_index_payload(session)
    value = None if stored["value"] is None else str(stored["value"])
    session_date = None if stored["session_date"] is None else str(stored["session_date"])
    currency = None if stored["currency"] is None else str(stored["currency"])
    day_change = None if stored["day_change"] is None else str(stored["day_change"])
    stale = bool(stored["stale"])
    return envelope(
        as_of=as_of,
        session_date=session_date,
        currency=currency,
        stale=stale,
        text_uk=index_text(
            language="uk",
            value=value,
            session_date=session_date,
            currency=currency,
            stale=stale,
            day_change=day_change,
        ),
        text_en=index_text(
            language="en",
            value=value,
            session_date=session_date,
            currency=currency,
            stale=stale,
            day_change=day_change,
        ),
        extra={
            "value": stored["value"],
            "previous_value": stored["previous_value"],
            "day_change": stored["day_change"],
            "base_value": stored["base_value"],
            "start_date": stored["start_date"],
        },
    )


async def digest_read_payload(session: AsyncSession, as_of: str) -> dict[str, object]:
    latest_date = await session.scalar(select(Digest.session_date).order_by(Digest.session_date.desc()))
    if latest_date is None:
        return envelope(
            as_of=as_of,
            session_date=None,
            currency=None,
            stale=True,
            text_uk=f"{DIGEST_UNAVAILABLE_UK} {footer('uk')}",
            text_en=f"{DIGEST_UNAVAILABLE_EN} {footer('en')}",
            extra={"status": STATUS_UNAVAILABLE, "bodies": {"uk": None, "en": None}},
        )
    rows = (
        await session.execute(select(Digest).where(Digest.session_date == latest_date))
    ).scalars().all()
    by_language = {row.language: row for row in rows}
    english = by_language.get("en")
    ukrainian = by_language.get("uk")
    status = STATUS_UNAVAILABLE
    stale = True
    currency = None
    body_en = None
    body_uk = None
    if english is not None:
        status = english.status
        stale = english.stale
        currency = english.currency
        body_en = english.body
    if ukrainian is not None:
        status = ukrainian.status if english is None else status
        stale = ukrainian.stale if english is None else stale
        currency = ukrainian.currency if currency is None else currency
        body_uk = ukrainian.body
    if body_en is None or body_uk is None:
        status = STATUS_UNAVAILABLE
        stale = True
        body_en = body_en or f"{DIGEST_UNAVAILABLE_EN} {footer('en')}"
        body_uk = body_uk or f"{DIGEST_UNAVAILABLE_UK} {footer('uk')}"
    return envelope(
        as_of=as_of,
        session_date=latest_date.isoformat(),
        currency=currency,
        stale=stale,
        text_uk=body_uk,
        text_en=body_en,
        extra={"status": status, "bodies": {"uk": body_uk, "en": body_en}},
    )


async def _latest_day_changes(session: AsyncSession) -> dict[str, tuple[str | None, str | None]]:
    tickers = (await session.execute(select(Ticker))).scalars().all()
    changes: dict[str, tuple[str | None, str | None]] = {}
    for ticker in tickers:
        fact = await session.scalar(
            select(TickerFact)
            .where(TickerFact.ticker_id == ticker.id)
            .order_by(TickerFact.session_date.desc())
            .limit(1)
        )
        changes[ticker.symbol] = (
            (None, None)
            if fact is None
            else (
                None if fact.day_change is None else str(fact.day_change),
                fact.session_date.isoformat(),
            )
        )
    return changes
