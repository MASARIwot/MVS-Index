"""Domain data and grouping dimensions for the anime popularity index."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

UNKNOWN_KEY = "__unknown__"


@dataclass(frozen=True)
class Category:
    key: str
    label: str

    @property
    def unknown(self) -> bool:
        return self.key == UNKNOWN_KEY


UNKNOWN = Category(UNKNOWN_KEY, "")


def known_category(value: str | int | None, label: str | None = None) -> Category | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    # Prefixing keeps every stored value distinct from the unknown marker.
    key = f"~{text}" if text == UNKNOWN_KEY or text.startswith("~") else text
    return Category(key, label.strip() if label and label.strip() else text)


@dataclass(frozen=True)
class AnimeTitle:
    id: int
    name_en: str
    name_uk: str
    format: str | None = None
    status: str | None = None
    season: str | None = None
    season_year: int | None = None
    episodes: int | None = None
    average_score: int | None = None
    genres: tuple[str, ...] = ()
    studios: tuple[tuple[int, str], ...] = ()


@dataclass(frozen=True)
class Snapshot:
    title_id: int
    day: date
    value: Decimal


@dataclass(frozen=True)
class StoredNews:
    id: int
    headline: str


@dataclass(frozen=True)
class PopularityData:
    titles: tuple[AnimeTitle, ...] = ()
    popularity: tuple[Snapshot, ...] = ()
    trending: tuple[Snapshot, ...] = ()
    partial_days: frozenset[date] = frozenset()
    upcoming_airings: tuple[int, ...] = ()
    news: tuple[StoredNews, ...] = ()
    # Set when `popularity` holds only a bounded window of stored days.
    latest_day: date | None = None
    earlier_day: date | None = None
    earlier_titles: frozenset[int] = frozenset()


class Dimension(ABC):
    """One way to filter and group anime titles."""

    key: str
    overlapping: bool = False

    @abstractmethod
    def _known(self, title: AnimeTitle) -> Iterable[Category | None]:
        raise NotImplementedError

    def categories(self, title: AnimeTitle) -> tuple[Category, ...]:
        unique: dict[str, Category] = {}
        for category in self._known(title):
            if category is not None:
                unique.setdefault(category.key, category)
        return tuple(unique.values()) or (UNKNOWN,)


class FormatDimension(Dimension):
    key = "format"

    def _known(self, title: AnimeTitle) -> Iterable[Category | None]:
        return (known_category(title.format),)


class StatusDimension(Dimension):
    key = "status"

    def _known(self, title: AnimeTitle) -> Iterable[Category | None]:
        return (known_category(title.status),)


class GenreDimension(Dimension):
    key = "genre"
    overlapping = True

    def _known(self, title: AnimeTitle) -> Iterable[Category | None]:
        return (known_category(genre) for genre in title.genres)


class SeasonDimension(Dimension):
    key = "season"

    def _known(self, title: AnimeTitle) -> Iterable[Category | None]:
        return (known_category(title.season),)


class YearDimension(Dimension):
    key = "year"

    def _known(self, title: AnimeTitle) -> Iterable[Category | None]:
        return (known_category(title.season_year),)


class StudioDimension(Dimension):
    key = "studio"
    overlapping = True

    def _known(self, title: AnimeTitle) -> Iterable[Category | None]:
        return (known_category(studio_id, name) for studio_id, name in title.studios)


DIMENSIONS: tuple[Dimension, ...] = (
    FormatDimension(),
    StatusDimension(),
    GenreDimension(),
    SeasonDimension(),
    YearDimension(),
    StudioDimension(),
)


@dataclass(frozen=True)
class PopularityQuery:
    day: date | None = None
    filters: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        supported = {dimension.key for dimension in DIMENSIONS}
        unsupported = set(self.filters) - supported
        if unsupported:
            raise ValueError(f"Unsupported popularity filters: {sorted(unsupported)}")


def matching_titles(
    titles: Mapping[int, AnimeTitle],
    filters: Mapping[str, str],
    dimensions: Iterable[Dimension] = DIMENSIONS,
) -> dict[int, AnimeTitle]:
    by_key = {dimension.key: dimension for dimension in dimensions}
    return {
        title_id: title
        for title_id, title in titles.items()
        if all(
            any(category.key == value for category in by_key[key].categories(title))
            for key, value in filters.items()
        )
    }
