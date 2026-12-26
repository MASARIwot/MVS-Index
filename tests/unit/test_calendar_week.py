import shutil
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from mvs_index.calendar.week import (
    date_is_past,
    monday_of,
    parse_date_window,
    site_today,
    sunday_of,
    week_days,
)

ROOT = Path(__file__).resolve().parents[2]


def test_monday_sunday_week_keeps_seven_days() -> None:
    assert monday_of(date(2026, 12, 23)) == date(2026, 12, 21)
    assert sunday_of(date(2026, 12, 23)) == date(2026, 12, 27)
    assert week_days(date(2026, 12, 24)) == (
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
        date(2026, 12, 26),
        date(2026, 12, 27),
    )


def test_stored_date_is_past_only_before_today() -> None:
    today = date(2026, 12, 26)
    assert date_is_past(date(2026, 12, 25), today)
    assert not date_is_past(date(2026, 12, 26), today)
    assert not date_is_past(date(2026, 12, 27), today)


def test_site_today_uses_oslo_calendar_day() -> None:
    late_utc = datetime(2026, 12, 25, 23, 30, tzinfo=UTC)
    assert site_today(late_utc) == date(2026, 12, 26)


def test_date_window_requires_both_ends_in_order() -> None:
    assert parse_date_window(None, None) == (None, None)
    assert parse_date_window(date(2026, 12, 21), date(2026, 12, 27)) == (
        date(2026, 12, 21),
        date(2026, 12, 27),
    )
    with pytest.raises(ValueError, match="both from and to"):
        parse_date_window(date(2026, 12, 21), None)
    with pytest.raises(ValueError, match="on or before"):
        parse_date_window(date(2026, 12, 27), date(2026, 12, 21))


def test_calendar_week_helpers_cover_stored_week_grouping() -> None:
    node = shutil.which("node")
    assert node, "node is required to check calendar week helpers"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/calendar_week_helpers.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "calendar week helpers ok" in result.stdout
