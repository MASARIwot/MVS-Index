from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.journal import DISCLAIMER
from mvs_index.analysis.mentions import visible_poster_url
from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.models import DemoTrendCall, MentionTrend, Ticker, TickerFact, Title


def _text(value: object | None) -> str | None:
    return None if value is None else str(value)


async def latest_fact_payloads(session: AsyncSession) -> list[dict[str, object]]:
    tickers = (await session.execute(select(Ticker).order_by(Ticker.symbol))).scalars().all()
    items: list[dict[str, object]] = []
    for ticker in tickers:
        fact = await session.scalar(
            select(TickerFact)
            .where(TickerFact.ticker_id == ticker.id)
            .order_by(TickerFact.session_date.desc())
            .limit(1)
        )
        item: dict[str, object] = {
            "symbol": ticker.symbol,
            "name_en": ticker.name_en,
            "name_uk": ticker.name_uk,
            "exchange": ticker.exchange,
            "currency": ticker.currency,
            "session_date": None,
            "close": None,
            "volume": None,
            "day_change": None,
            "period_change": None,
            "period_sessions": None,
            "news_sentiment": None,
            "news_headline_count": 0,
            "vs_index": None,
        }
        if fact is not None:
            item["session_date"] = fact.session_date.isoformat()
            item["close"] = str(fact.close)
            item["volume"] = _text(fact.volume)
            item["day_change"] = _text(fact.day_change)
            item["period_change"] = _text(fact.period_change)
            item["period_sessions"] = fact.period_sessions
            item["news_sentiment"] = _text(fact.news_sentiment)
            item["news_headline_count"] = fact.news_headline_count
            item["vs_index"] = _text(fact.vs_index)
        items.append(item)
    return items


async def latest_trend_payloads(
    session: AsyncSession,
    posters: PosterLibrary | None = None,
) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(MentionTrend, Title.id, Title.name_en, Title.poster_path, Ticker.symbol)
            .outerjoin(Title, Title.id == MentionTrend.title_id)
            .outerjoin(Ticker, Ticker.id == MentionTrend.ticker_id)
            .order_by(MentionTrend.mention_change.desc().nulls_last(), MentionTrend.id)
        )
    ).all()
    return [
        {
            "subject_kind": trend.subject_kind,
            "title_id": title_id,
            "title": title_name,
            "symbol": symbol,
            "source": trend.source,
            "as_of_date": trend.as_of_date.isoformat(),
            "previous_date": None
            if trend.previous_date is None
            else trend.previous_date.isoformat(),
            "current_value": str(trend.current_value),
            "mention_change": _text(trend.mention_change),
            "price_change": _text(trend.price_change),
            "history_status": trend.history_status,
            "poster_url": visible_poster_url(poster_path, posters),
        }
        for trend, title_id, title_name, poster_path, symbol in rows
    ]


async def latest_demo_payloads(session: AsyncSession) -> list[dict[str, object]]:
    tickers = (await session.execute(select(Ticker).order_by(Ticker.symbol))).scalars().all()
    items: list[dict[str, object]] = []
    for ticker in tickers:
        call = await session.scalar(
            select(DemoTrendCall)
            .where(DemoTrendCall.ticker_id == ticker.id)
            .order_by(DemoTrendCall.session_date.desc())
            .limit(1)
        )
        if call is None:
            continue
        items.append(_call_payload(ticker.symbol, call))
    return items


async def journal_payloads(session: AsyncSession) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(DemoTrendCall, Ticker.symbol)
            .join(Ticker, Ticker.id == DemoTrendCall.ticker_id)
            .order_by(DemoTrendCall.session_date.desc(), Ticker.symbol)
        )
    ).all()
    return [_call_payload(symbol, call) for call, symbol in rows]


def _call_payload(symbol: str, call: DemoTrendCall) -> dict[str, object]:
    history_note = None
    if call.mode == "insufficient":
        history_note = "Data is still short."
    elif call.mode == "price_only":
        history_note = "Data is still short. Demo computed from price only."
    return {
        "symbol": symbol,
        "session_date": call.session_date.isoformat(),
        "rule_version": call.rule_version,
        "inputs": json.loads(call.inputs_json),
        "direction": call.direction,
        "mode": call.mode,
        "horizon_end": call.horizon_end.isoformat(),
        "outcome": call.outcome,
        "outcome_return": _text(call.outcome_return),
        "history_note": history_note,
        "disclaimer": DISCLAIMER,
    }
