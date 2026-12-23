"""Look up companies for a favorite selection using stored admin mappings only."""

from __future__ import annotations

from dataclasses import dataclass, field

from mvs_index.favorites.selection import FavoriteSelection


@dataclass(frozen=True)
class LinkedCompany:
    symbol: str
    name_en: str
    name_uk: str


@dataclass(frozen=True)
class FavoriteItem:
    id: int
    name_en: str
    name_uk: str
    companies: tuple[LinkedCompany, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class FavoriteCatalog:
    studios: tuple[FavoriteItem, ...] = field(default_factory=tuple)
    games: tuple[FavoriteItem, ...] = field(default_factory=tuple)

    def studio_ids(self) -> tuple[int, ...]:
        return tuple(item.id for item in self.studios)

    def game_ids(self) -> tuple[int, ...]:
        return tuple(item.id for item in self.games)


class FavoriteLookup:
    """Returns companies linked to marked studios and games. Does not invent links."""

    def companies_for(
        self,
        catalog: FavoriteCatalog,
        selection: FavoriteSelection,
    ) -> tuple[LinkedCompany, ...]:
        kept = selection.keep_known(studio_ids=catalog.studio_ids(), game_ids=catalog.game_ids())
        if kept.is_empty():
            return ()
        chosen_studios = set(kept.studio_ids)
        chosen_games = set(kept.game_ids)
        by_symbol: dict[str, LinkedCompany] = {}
        for item in catalog.studios:
            if item.id in chosen_studios:
                self._collect(by_symbol, item.companies)
        for item in catalog.games:
            if item.id in chosen_games:
                self._collect(by_symbol, item.companies)
        return tuple(by_symbol[symbol] for symbol in sorted(by_symbol))

    def _collect(
        self,
        by_symbol: dict[str, LinkedCompany],
        companies: tuple[LinkedCompany, ...],
    ) -> None:
        for company in companies:
            by_symbol.setdefault(company.symbol, company)
