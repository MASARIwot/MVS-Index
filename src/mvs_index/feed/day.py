"""Match stored prices and headlines to a calendar event date."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from mvs_index.analysis.trading_day import EXCHANGES


def price_matches_event_day(session_date: date, event_date: date) -> bool:
    """A feed price is the stored session on the event date. No earlier close is substituted."""
    return session_date == event_date


def headline_day(published_at: datetime, exchange: str) -> date:
    """Calendar day of a stored headline on the mapped company's exchange."""
    moment = published_at if published_at.tzinfo is not None else published_at.replace(tzinfo=UTC)
    calendar = EXCHANGES.get(exchange)
    zone = ZoneInfo(calendar.timezone) if calendar is not None else UTC
    return moment.astimezone(zone).date()


def headline_matches_event_day(published_at: datetime, event_date: date, exchange: str) -> bool:
    return headline_day(published_at, exchange) == event_date
