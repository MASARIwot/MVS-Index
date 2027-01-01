from datetime import date
from pathlib import Path

import pytest

from mvs_index.calendar.draft import CalendarDraft, CalendarError
from mvs_index.calendar.kinds import (
    CALENDAR_KINDS,
    GAME_RELEASE,
    PREMIERE,
    SEASON_FINALE,
    STUDIO_ANNOUNCEMENT,
    kind_label,
)
from mvs_index.calendar.payloads import calendar_event_payload
from mvs_index.calendar.store import StoredCalendarEvent

ROOT = Path(__file__).resolve().parents[2]


def test_allowed_calendar_kinds() -> None:
    assert CALENDAR_KINDS == (
        PREMIERE,
        SEASON_FINALE,
        STUDIO_ANNOUNCEMENT,
        GAME_RELEASE,
    )
    assert kind_label(PREMIERE) == "Premiere"
    assert kind_label(SEASON_FINALE) == "Season finale"
    assert kind_label(STUDIO_ANNOUNCEMENT) == "Studio announcement"
    assert kind_label(GAME_RELEASE) == "Game release"


def test_draft_keeps_optional_relations_empty() -> None:
    draft = CalendarDraft.from_fields(
        event_date=date(2026, 4, 5),
        kind="premiere",
        title_en="  Season premiere  ",
    )
    assert draft.title_en == "Season premiere"
    assert draft.title_uk == "Season premiere"
    assert draft.symbol is None
    assert draft.title_id is None


def test_draft_rejects_unknown_kind_and_blank_title() -> None:
    with pytest.raises(CalendarError, match="Unknown calendar kind"):
        CalendarDraft.from_fields(
            event_date=date(2026, 4, 5),
            kind="earnings",
            title_en="Not a fan event",
        )
    with pytest.raises(CalendarError, match="Title is required"):
        CalendarDraft.from_fields(
            event_date=date(2026, 4, 5),
            kind="premiere",
            title_en="   ",
        )


def test_payload_includes_related_ticker_and_title_when_known() -> None:
    payload = calendar_event_payload(
        StoredCalendarEvent(
            id=7,
            event_date=date(2026, 12, 24),
            kind=GAME_RELEASE,
            title_en="Game launch",
            title_uk="Реліз гри",
            title_id=3,
            related_title="Example Game",
            related_title_uk="Приклад гри",
            ticker_id=1,
            symbol="7974.T",
        )
    )
    assert payload["event_date"] == "2026-12-24"
    assert payload["kind"] == GAME_RELEASE
    assert payload["title_en"] == "Game launch"
    assert payload["symbol"] == "7974.T"
    assert payload["related_title"] == "Example Game"
    assert payload["poster_url"] is None


def test_payload_keeps_stored_poster_url_when_given() -> None:
    payload = calendar_event_payload(
        StoredCalendarEvent(
            id=8,
            event_date=date(2026, 12, 23),
            kind=PREMIERE,
            title_en="Season premiere",
            title_uk="Season premiere",
            title_id=4,
            related_title="Season premiere",
            related_title_uk="Season premiere",
            ticker_id=None,
            symbol=None,
            poster_path="/posters/21.jpg",
        ),
        poster_url="/posters/21.jpg",
    )
    assert payload["poster_url"] == "/posters/21.jpg"


def test_public_page_lists_calendar_without_invented_events() -> None:
    html = (ROOT / "src/mvs_index/site/public/index.html").read_text()
    script = (ROOT / "src/mvs_index/site/public/app.js").read_text()
    css = (ROOT / "src/mvs_index/site/public/styles.css").read_text()
    assert 'href="/calendar"' in html
    assert 'src="/calendar-week.js"' in html
    assert 'readJson("/api/v1/calendar")' in script
    assert "Майбутніх дат ще немає." in script
    assert "Сайт дати не вигадує" in script
    assert "calendarKindLabelUk" in script
    assert "renderHomeCalendar" in script
    assert "nearestUpcomingItems" in script
    assert "HOME_CALENDAR_PREVIEW" in script
    assert "Найближчі релізи" in script
    assert "Календар наповниться, коли з’являться збережені прем’єри і фінали." in script
    assert "Не вдалося отримати календар." in script
    assert "Увесь календар" in script
    assert "Попередній тиждень" in script
    assert "Наступний тиждень" in script
    assert "Поточний тиждень" in script
    assert "Немає збережених подій." in script
    assert "renderCalendarWeekBoard" in script
    assert "pastEvents" in script
    assert "title-calendar" in css
    assert "calendar-week-days" in css
    assert "repeat(7, minmax(0, 1fr))" in css
    assert "release-card" in script
    assert "release-card" in css
    assert "h3.release-title" in css
    assert ".calendar-days h3" not in css
    assert css.count("h3.release-title") >= 2
    assert "release-poster-empty" in script
    assert "formatReleaseDate" in script
    assert "isStoredPosterPath(item.poster_url)" in script
    assert "graphql.anilist.co" not in script
    assert "s4.anilist.co" not in script
    assert "Approximate time" not in script
    assert "Streaming" not in script
    nginx = (ROOT / "nginx/nginx.conf").read_text()
    assert "location ^~ /admin" in nginx
    assert "return 404;" in nginx
