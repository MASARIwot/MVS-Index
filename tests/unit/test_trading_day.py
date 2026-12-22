from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from mvs_index.analysis.trading_day import (
    ExchangeCalendar,
    add_trading_sessions,
    get_exchange,
    is_trading_day,
    last_completed_session,
    session_close_utc,
)


def test_weekend_is_not_a_trading_day() -> None:
    tokyo = get_exchange("XTKS")
    assert is_trading_day(tokyo, date(2026, 12, 19)) is False  # Saturday
    assert is_trading_day(tokyo, date(2026, 12, 21)) is True


def test_holiday_is_not_a_trading_day() -> None:
    calendar = ExchangeCalendar(
        "XTKS",
        "Asia/Tokyo",
        time(15, 30),
        holidays=frozenset({date(2026, 12, 31)}),
    )
    assert is_trading_day(calendar, date(2026, 12, 31)) is False


def test_tokyo_session_after_close() -> None:
    tokyo = get_exchange("XTKS")
    now = datetime(2026, 12, 22, 15, 30, tzinfo=ZoneInfo("Asia/Tokyo"))
    assert last_completed_session(tokyo, now) == date(2026, 12, 22)


def test_tokyo_session_before_close_uses_previous_day() -> None:
    tokyo = get_exchange("XTKS")
    now = datetime(2026, 12, 22, 10, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
    assert last_completed_session(tokyo, now) == date(2026, 12, 21)


def test_us_and_tokyo_can_disagree_on_session_date() -> None:
    tokyo = get_exchange("XTKS")
    nyse = get_exchange("XNYS")
    # 22 Dec 2026 08:00 UTC is 17:00 in Tokyo (after close) and 03:00 in New York.
    now = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
    assert last_completed_session(tokyo, now) == date(2026, 12, 22)
    assert last_completed_session(nyse, now) == date(2026, 12, 21)


def test_five_trading_sessions_skip_weekend() -> None:
    nyse = get_exchange("XNYS")
    # Friday 18 Dec 2026 plus 5 sessions is Monday 28 Dec? 
    # Fri 18 -> Mon 21, Tue 22, Wed 23, Thu 24, Fri 25.
    assert add_trading_sessions(nyse, date(2026, 12, 18), 5) == date(2026, 12, 25)


def test_tokyo_close_is_0630_utc_in_december() -> None:
    tokyo = get_exchange("XTKS")
    close = session_close_utc(tokyo, date(2026, 12, 22))
    assert close == datetime(2026, 12, 22, 6, 30, tzinfo=UTC)
