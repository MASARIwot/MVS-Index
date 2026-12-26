"""Monday–Sunday windows for stored calendar dates. Does not invent events."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

SITE_TIMEZONE = ZoneInfo("Europe/Oslo")


def site_today(now: datetime | None = None) -> date:
    """Calendar day used by the public site. Matches the browser Oslo date."""
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return moment.astimezone(SITE_TIMEZONE).date()


def monday_of(day: date) -> date:
    """Monday of the Monday–Sunday week that contains ``day``."""
    return day - timedelta(days=day.weekday())


def sunday_of(day: date) -> date:
    return monday_of(day) + timedelta(days=6)


def week_days(monday: date) -> tuple[date, ...]:
    start = monday_of(monday)
    return tuple(start + timedelta(days=offset) for offset in range(7))


def date_is_past(event_date: date, today: date) -> bool:
    """True when the stored date is already before today. Today itself is not past."""
    return event_date < today


def parse_date_window(
    start: date | None,
    end: date | None,
) -> tuple[date | None, date | None]:
    """Return an inclusive stored-date window, or raise ValueError."""
    if start is None and end is None:
        return None, None
    if start is None or end is None:
        raise ValueError("Calendar window needs both from and to dates")
    if start > end:
        raise ValueError("Calendar window start must be on or before the end")
    return start, end
