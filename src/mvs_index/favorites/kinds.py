"""Kinds a visitor can mark. Anime titles stay off the favorites catalog."""

from mvs_index.companies.kinds import GAME

STUDIO = "studio"
GAME_KIND = GAME

FAVORITE_KINDS: tuple[str, ...] = (STUDIO, GAME_KIND)


def is_favorite_kind(value: str) -> bool:
    return value in FAVORITE_KINDS


def is_markable_title(kind: str) -> bool:
    return kind == GAME_KIND
