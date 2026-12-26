from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
from exchange_calendars.exchange_calendar_xnys import XNYSExchangeCalendar
from exchange_calendars.exchange_calendar_xtks import XTKSExchangeCalendar


@dataclass(frozen=True)
class ExchangeCalendar:
    code: str
    timezone: str
    close_time: time


EXCHANGES: dict[str, ExchangeCalendar] = {
    "XTKS": ExchangeCalendar("XTKS", "Asia/Tokyo", time(15, 30)),
    "XNYS": ExchangeCalendar("XNYS", "America/New_York", time(16, 0)),
    "XNAS": ExchangeCalendar("XNAS", "America/New_York", time(16, 0)),
}


_CALENDAR_TYPES: dict[str, type[xcals.ExchangeCalendar]] = {
    "XTKS": XTKSExchangeCalendar,
    "XNYS": XNYSExchangeCalendar,
    "XNAS": XNYSExchangeCalendar,
}


@lru_cache(maxsize=32)
def _exchange_sessions(code: str, first_year: int) -> frozenset[date]:
    """Generate ten years of sessions for the requested period."""
    calendar_type = _CALENDAR_TYPES[code]
    start = date(first_year, 1, 1)
    minimum = calendar_type.bound_min()
    if minimum is not None:
        start = max(start, minimum.date())
    end = date(min(first_year + 9, date.max.year), 12, 31)
    calendar = xcals.get_calendar(code, start=start.isoformat(), end=end.isoformat())
    return frozenset(calendar.sessions.date)


def get_exchange(code: str) -> ExchangeCalendar:
    try:
        return EXCHANGES[code]
    except KeyError as exc:
        raise KeyError(f"unknown exchange {code}") from exc


def is_trading_day(exchange: ExchangeCalendar, day: date) -> bool:
    if day.weekday() >= 5:
        return False
    code = xcals.resolve_alias(exchange.code)
    minimum = _CALENDAR_TYPES[code].bound_min()
    if minimum is not None and day < minimum.date():
        raise ValueError(f"{code} calendar is unavailable before {minimum.date()}")
    return day in _exchange_sessions(code, day.year // 10 * 10)


def previous_trading_day(exchange: ExchangeCalendar, day: date) -> date:
    cursor = day - timedelta(days=1)
    while not is_trading_day(exchange, cursor):
        cursor -= timedelta(days=1)
    return cursor


def next_trading_day(exchange: ExchangeCalendar, day: date) -> date:
    cursor = day + timedelta(days=1)
    while not is_trading_day(exchange, cursor):
        cursor += timedelta(days=1)
    return cursor


def add_trading_sessions(exchange: ExchangeCalendar, start: date, sessions: int) -> date:
    if sessions < 0:
        raise ValueError("sessions must be >= 0")
    cursor = start
    remaining = sessions
    while remaining:
        cursor = next_trading_day(exchange, cursor)
        remaining -= 1
    return cursor


def last_completed_session(exchange: ExchangeCalendar, now: datetime) -> date:
    """Session date of the last close on this exchange.

    A row is labeled with the exchange's own session date. Collection for
    Tokyo and the US therefore cannot share one unlabeled 'today'.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local_now = now.astimezone(ZoneInfo(exchange.timezone))
    local_day = local_now.date()
    if is_trading_day(exchange, local_day) and local_now.time() >= exchange.close_time:
        return local_day
    if is_trading_day(exchange, local_day):
        return previous_trading_day(exchange, local_day)
    return previous_trading_day(exchange, local_day + timedelta(days=1))


def session_close_utc(exchange: ExchangeCalendar, session_date: date) -> datetime:
    local_close = datetime.combine(
        session_date, exchange.close_time, tzinfo=ZoneInfo(exchange.timezone)
    )
    return local_close.astimezone(ZoneInfo("UTC"))
