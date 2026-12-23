"""A visitor's marked studio and game ids. Unknown ids are dropped, not invented."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


def _unique_positive_ids(values: Iterable[object]) -> tuple[int, ...]:
    seen: set[int] = set()
    ordered: list[int] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            continue
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return tuple(ordered)


@dataclass(frozen=True)
class FavoriteSelection:
    studio_ids: tuple[int, ...] = ()
    game_ids: tuple[int, ...] = ()

    @classmethod
    def from_ids(
        cls,
        *,
        studio_ids: Iterable[object] = (),
        game_ids: Iterable[object] = (),
    ) -> FavoriteSelection:
        return cls(
            studio_ids=_unique_positive_ids(studio_ids),
            game_ids=_unique_positive_ids(game_ids),
        )

    def keep_known(
        self,
        *,
        studio_ids: Iterable[int],
        game_ids: Iterable[int],
    ) -> FavoriteSelection:
        known_studios = set(studio_ids)
        known_games = set(game_ids)
        return FavoriteSelection(
            studio_ids=tuple(item_id for item_id in self.studio_ids if item_id in known_studios),
            game_ids=tuple(item_id for item_id in self.game_ids if item_id in known_games),
        )

    def is_empty(self) -> bool:
        return not self.studio_ids and not self.game_ids
