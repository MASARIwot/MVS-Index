from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from mvs_index.analysis.trading_day import (
    ExchangeCalendar,
    is_trading_day,
    last_completed_session,
    previous_trading_day,
)


def parse_run_at(value: str) -> time:
    hour_text, minute_text = value.split(":", 1)
    return time(int(hour_text), int(minute_text))


def latest_collectable_session(
    exchange: ExchangeCalendar,
    now: datetime,
    run_at: time | None = None,
) -> date:
    """Last session that may be stored for this exchange.

    A session is collectable only after that exchange has closed. When a
    later run time is configured, today's bar also waits for that time.
    Tokyo and US therefore receive their own session dates.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    completed = last_completed_session(exchange, now)
    local_now = now.astimezone(ZoneInfo(exchange.timezone))
    collect_after = exchange.close_time
    if run_at is not None and run_at > collect_after:
        collect_after = run_at
    if (
        is_trading_day(exchange, local_now.date())
        and local_now.time() >= exchange.close_time
        and local_now.time() < collect_after
        and completed == local_now.date()
    ):
        return previous_trading_day(exchange, completed)
    return completed
