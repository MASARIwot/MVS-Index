"""Allowed title kinds for catalog rows an admin can map to a ticker."""

ANIME = "anime"
GAME = "game"

TITLE_KINDS: tuple[str, ...] = (ANIME, GAME)


def is_title_kind(value: str) -> bool:
    return value in TITLE_KINDS
