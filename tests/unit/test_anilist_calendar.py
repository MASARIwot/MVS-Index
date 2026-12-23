import json
from datetime import date
from pathlib import Path

import pytest

from mvs_index.calendar.kinds import PREMIERE, SEASON_FINALE
from mvs_index.collection.anilist_calendar import (
    FINALE_QUERY,
    PREMIERE_QUERY,
    AniListCalendarProvider,
    complete_date,
    dates_from_payload,
    fuzzy_date_int,
)
from mvs_index.collection.errors import ProviderError
from tests.unit.fakes import FakePoster

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
TODAY = date(2026, 12, 23)
HORIZON = date(2027, 3, 23)


def test_complete_date_requires_year_month_and_day() -> None:
    assert complete_date({"year": 2026, "month": 12, "day": 27}) == date(2026, 12, 27)
    assert complete_date({"year": 2027, "month": None, "day": None}) is None
    assert complete_date({"year": 2027, "month": 3, "day": None}) is None
    assert complete_date({"year": 2026, "month": 2, "day": 31}) is None


def test_premiere_fixture_keeps_complete_upcoming_dates_only() -> None:
    payload = (FIXTURES / "anilist_premieres.json").read_text(encoding="utf-8")
    dates, has_next = dates_from_payload(
        payload,
        date_field="startDate",
        kind=PREMIERE,
        today=TODAY,
        horizon=HORIZON,
    )
    assert has_next is False
    assert [(item.media_id, item.event_date, item.title_en) for item in dates] == [
        (219548, date(2026, 12, 27), "Spirit Circle"),
    ]


def test_finale_fixture_skips_incomplete_end_dates() -> None:
    payload = (FIXTURES / "anilist_finales.json").read_text(encoding="utf-8")
    dates, _has_next = dates_from_payload(
        payload,
        date_field="endDate",
        kind=SEASON_FINALE,
        today=TODAY,
        horizon=HORIZON,
    )
    assert [(item.media_id, item.event_date, item.kind) for item in dates] == [
        (195604, date(2026, 12, 26), SEASON_FINALE),
    ]


def test_anilist_calendar_graphql_errors_are_rejected() -> None:
    with pytest.raises(ProviderError):
        dates_from_payload(
            '{"errors":[{"message":"denied"}],"data":null}',
            date_field="startDate",
            kind=PREMIERE,
            today=TODAY,
            horizon=HORIZON,
        )


@pytest.mark.asyncio
async def test_calendar_provider_asks_for_a_bounded_upcoming_window() -> None:
    poster = FakePoster(
        {
            "premieres": (FIXTURES / "anilist_premieres.json").read_text(encoding="utf-8"),
            "finales": (FIXTURES / "anilist_finales.json").read_text(encoding="utf-8"),
        }
    )
    provider = AniListCalendarProvider(poster)
    dates = await provider.upcoming(TODAY)
    assert [item.kind for item in dates] == [PREMIERE, SEASON_FINALE]
    assert dates[0].title_en == "Spirit Circle"
    assert dates[1].title_en == "Black Clover Season 2"
    queries = [str(call[1]["query"]) for call in poster.calls]
    assert queries == [PREMIERE_QUERY, FINALE_QUERY]
    assert poster.calls[0][1]["variables"] == {
        "from": fuzzy_date_int(date(2026, 12, 22)),
        "to": fuzzy_date_int(date(2027, 3, 24)),
        "page": 1,
        "perPage": 50,
    }


def test_empty_calendar_page_is_valid() -> None:
    payload = json.dumps(
        {"data": {"Page": {"pageInfo": {"hasNextPage": False}, "media": []}}}
    )
    dates, has_next = dates_from_payload(
        payload,
        date_field="startDate",
        kind=PREMIERE,
        today=TODAY,
        horizon=HORIZON,
    )
    assert dates == []
    assert has_next is False
