"""Validated input for creating or editing one calendar event."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from mvs_index.calendar.kinds import is_calendar_kind

MAX_TITLE_LENGTH = 300
MAX_SYMBOL_LENGTH = 32


class CalendarError(ValueError):
    """Raised when a calendar write cannot be stored as requested."""


class CalendarNotFound(CalendarError):
    """Raised when an edited event id is not stored."""


@dataclass(frozen=True)
class CalendarDraft:
    event_date: date
    kind: str
    title_en: str
    title_uk: str
    symbol: str | None
    title_id: int | None

    @classmethod
    def from_fields(
        cls,
        *,
        event_date: date,
        kind: str,
        title_en: str,
        title_uk: str | None = None,
        symbol: str | None = None,
        title_id: int | None = None,
    ) -> CalendarDraft:
        normalized_kind = kind.strip()
        if not is_calendar_kind(normalized_kind):
            raise CalendarError("Unknown calendar kind")

        english = title_en.strip()
        if not english:
            raise CalendarError("Title is required")
        if len(english) > MAX_TITLE_LENGTH:
            raise CalendarError("Title is too long")

        ukrainian = (title_uk or "").strip() or english
        if len(ukrainian) > MAX_TITLE_LENGTH:
            raise CalendarError("Title is too long")

        related_symbol = (symbol or "").strip() or None
        if related_symbol is not None and len(related_symbol) > MAX_SYMBOL_LENGTH:
            raise CalendarError("Ticker symbol is too long")

        if title_id is not None and title_id < 1:
            raise CalendarError("Related title is invalid")

        return cls(
            event_date=event_date,
            kind=normalized_kind,
            title_en=english,
            title_uk=ukrainian,
            symbol=related_symbol,
            title_id=title_id,
        )
