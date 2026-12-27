"""JSON payloads for stored calendar events."""

from __future__ import annotations

from mvs_index.calendar.kinds import kind_label
from mvs_index.calendar.store import StoredCalendarEvent


def calendar_event_payload(
    event: StoredCalendarEvent,
    poster_url: str | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": event.id,
        "event_date": event.event_date.isoformat(),
        "kind": event.kind,
        "kind_label": kind_label(event.kind),
        "title_en": event.title_en,
        "title_uk": event.title_uk,
        "title_id": event.title_id,
        "related_title": event.related_title,
        "related_title_uk": event.related_title_uk,
        "symbol": event.symbol,
        "poster_url": poster_url,
    }
    if event.source_url:
        payload.update(
            source=event.source,
            source_name=event.source_name,
            source_url=event.source_url,
        )
    return payload
