from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from mvs_index.analysis.trading_day import get_exchange
from mvs_index.collection.schedule import latest_collectable_session


def test_tokyo_bar_waits_until_after_close_and_run_time() -> None:
    tokyo = get_exchange("XTKS")
    before_close = datetime(2026, 12, 22, 15, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
    after_close_before_run = datetime(2026, 12, 22, 15, 45, tzinfo=ZoneInfo("Asia/Tokyo"))
    after_run = datetime(2026, 12, 22, 16, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
    assert latest_collectable_session(tokyo, before_close, time(16, 0)) == date(2026, 12, 21)
    assert latest_collectable_session(tokyo, after_close_before_run, time(16, 0)) == date(2026, 12, 21)
    assert latest_collectable_session(tokyo, after_run, time(16, 0)) == date(2026, 12, 22)


def test_us_and_tokyo_collectable_sessions_can_differ() -> None:
    tokyo = get_exchange("XTKS")
    nyse = get_exchange("XNYS")
    # 22 Dec 2026 08:00 UTC is 17:00 Tokyo and 03:00 New York.
    now = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
    assert latest_collectable_session(tokyo, now, time(16, 0)) == date(2026, 12, 22)
    assert latest_collectable_session(nyse, now, time(16, 30)) == date(2026, 12, 21)
