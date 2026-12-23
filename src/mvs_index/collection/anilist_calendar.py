from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from mvs_index.calendar.kinds import PREMIERE, SEASON_FINALE
from mvs_index.collection.anilist import ANILIST_URL
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import CalendarDate, JsonPoster

# Bounded upcoming window. Incomplete AniList dates occupy early pages, so
# the provider pages this window instead of the whole catalog.
HORIZON_DAYS = 90
PAGE_SIZE = 50
MAX_PAGES = 10
SKIPPED_STATUSES = frozenset({"CANCELLED"})

PREMIERE_QUERY = """
query Premieres($from: FuzzyDateInt, $to: FuzzyDateInt, $page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { hasNextPage }
    media(
      type: ANIME
      status_in: [NOT_YET_RELEASED, RELEASING]
      startDate_greater: $from
      startDate_lesser: $to
      sort: START_DATE
      isAdult: false
    ) {
      id
      status
      title { romaji english }
      startDate { year month day }
    }
  }
}
"""

FINALE_QUERY = """
query Finales($from: FuzzyDateInt, $to: FuzzyDateInt, $page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { hasNextPage }
    media(
      type: ANIME
      status: RELEASING
      endDate_greater: $from
      endDate_lesser: $to
      sort: END_DATE
      isAdult: false
    ) {
      id
      status
      title { romaji english }
      endDate { year month day }
    }
  }
}
"""


def fuzzy_date_int(value: date) -> int:
    return value.year * 10000 + value.month * 100 + value.day


def complete_date(value: Any) -> date | None:
    """Return a calendar date only when AniList published year, month, and day."""
    if not isinstance(value, dict):
        return None
    year = value.get("year")
    month = value.get("month")
    day = value.get("day")
    if any(isinstance(part, bool) or not isinstance(part, int) for part in (year, month, day)):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _title_name(row: dict[str, Any]) -> str | None:
    title = row.get("title") if isinstance(row.get("title"), dict) else {}
    return _text(title.get("english")) or _text(title.get("romaji"))


def parse_calendar_row(
    row: Any,
    *,
    date_field: str,
    kind: str,
    today: date,
    horizon: date,
) -> CalendarDate | None:
    if not isinstance(row, dict):
        return None
    media_id = row.get("id")
    if isinstance(media_id, bool) or not isinstance(media_id, int) or media_id <= 0:
        return None
    status = row.get("status")
    if isinstance(status, str) and status in SKIPPED_STATUSES:
        return None
    name = _title_name(row)
    event_date = complete_date(row.get(date_field))
    if name is None or event_date is None:
        return None
    if event_date < today or event_date > horizon:
        return None
    return CalendarDate(
        media_id=media_id,
        event_date=event_date,
        kind=kind,
        title_en=name[:300],
    )


def dates_from_payload(
    payload: str,
    *,
    date_field: str,
    kind: str,
    today: date,
    horizon: date,
) -> tuple[list[CalendarDate], bool]:
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ProviderError("anilist returned invalid JSON") from exc
    if not isinstance(body, dict):
        raise ProviderError("anilist returned an unusable payload")
    if body.get("errors"):
        raise ProviderError("anilist returned GraphQL errors")
    data = body.get("data")
    page = data.get("Page") if isinstance(data, dict) else None
    rows = page.get("media") if isinstance(page, dict) else None
    if not isinstance(rows, list):
        raise ProviderError("anilist returned no media page")
    page_info = page.get("pageInfo") if isinstance(page, dict) else None
    has_next = bool(page_info.get("hasNextPage")) if isinstance(page_info, dict) else False
    dates: list[CalendarDate] = []
    seen: set[int] = set()
    for row in rows:
        item = parse_calendar_row(
            row,
            date_field=date_field,
            kind=kind,
            today=today,
            horizon=horizon,
        )
        if item is None or item.media_id in seen:
            continue
        seen.add(item.media_id)
        dates.append(item)
    return dates, has_next


class AniListCalendarProvider:
    """Upcoming AniList premieres and season finales with a complete published date."""

    name = "anilist"

    def __init__(self, poster: JsonPoster, url: str = ANILIST_URL) -> None:
        self._poster = poster
        self._url = url

    async def upcoming(self, today: date) -> list[CalendarDate]:
        horizon = today + timedelta(days=HORIZON_DAYS)
        # AniList FuzzyDateInt filters are exclusive on both ends.
        window_from = fuzzy_date_int(today - timedelta(days=1))
        window_to = fuzzy_date_int(horizon + timedelta(days=1))
        premieres = await self._pages(
            PREMIERE_QUERY,
            date_field="startDate",
            kind=PREMIERE,
            today=today,
            horizon=horizon,
            window_from=window_from,
            window_to=window_to,
        )
        finales = await self._pages(
            FINALE_QUERY,
            date_field="endDate",
            kind=SEASON_FINALE,
            today=today,
            horizon=horizon,
            window_from=window_from,
            window_to=window_to,
        )
        return [*premieres, *finales]

    async def _pages(
        self,
        query: str,
        *,
        date_field: str,
        kind: str,
        today: date,
        horizon: date,
        window_from: int,
        window_to: int,
    ) -> list[CalendarDate]:
        collected: list[CalendarDate] = []
        seen: set[tuple[int, str]] = set()
        for page in range(1, MAX_PAGES + 1):
            payload = await self._poster.post_json(
                self._url,
                {
                    "query": query,
                    "variables": {
                        "from": window_from,
                        "to": window_to,
                        "page": page,
                        "perPage": PAGE_SIZE,
                    },
                },
            )
            dates, has_next = dates_from_payload(
                payload,
                date_field=date_field,
                kind=kind,
                today=today,
                horizon=horizon,
            )
            for item in dates:
                key = (item.media_id, item.kind)
                if key in seen:
                    continue
                seen.add(key)
                collected.append(item)
            if not has_next:
                return collected
        raise ProviderError("anilist calendar window exceeded the page limit")
