"""Allowed calendar event kinds for premieres, finales, announcements, and releases."""

from __future__ import annotations

PREMIERE = "premiere"
SEASON_FINALE = "season_finale"
STUDIO_ANNOUNCEMENT = "studio_announcement"
GAME_RELEASE = "game_release"

CALENDAR_KINDS: tuple[str, ...] = (
    PREMIERE,
    SEASON_FINALE,
    STUDIO_ANNOUNCEMENT,
    GAME_RELEASE,
)

KIND_LABELS: dict[str, str] = {
    PREMIERE: "Premiere",
    SEASON_FINALE: "Season finale",
    STUDIO_ANNOUNCEMENT: "Studio announcement",
    GAME_RELEASE: "Game release",
}


def is_calendar_kind(value: str) -> bool:
    return value in CALENDAR_KINDS


def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)
