from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class DailyBar:
    """One completed daily session from a price provider."""

    session_date: date
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal
    volume: Decimal | None


@dataclass(frozen=True)
class PublishedFxRate:
    """One officially published FX quote. Missing dates are omitted, never invented."""

    base: str
    quote: str
    rate_date: date
    rate: Decimal
    source: str


@dataclass(frozen=True)
class NewsHeadline:
    """One current Yahoo headline. History is not reconstructed from this record."""

    url: str
    headline: str
    source: str
    published_at: datetime


@dataclass(frozen=True)
class AnimeNewsHeadline:
    """One current anime headline. History is not reconstructed from this record."""

    url: str
    headline: str
    source: str
    published_at: datetime
    image_url: str | None = None
    summary_text: str | None = None
    summary_license: str | None = None


@dataclass(frozen=True)
class AniListMedia:
    """Current AniList trending and popularity. Daily trend history is omitted."""

    media_id: int
    name_en: str
    name_romaji: str
    trending: int
    popularity: int
    cover_url: str | None = None


@dataclass(frozen=True)
class CalendarDate:
    """One complete upcoming date published by a calendar source. Incomplete dates are omitted."""

    media_id: int
    event_date: date
    kind: str
    title_en: str


class PriceProvider(Protocol):
    """Daily OHLCV source. The collector depends on this, not a vendor SDK."""

    name: str

    async def history(self, symbol: str, start: date, end: date) -> list[DailyBar]:
        """Return bars with session dates in the inclusive range."""


class FxProvider(Protocol):
    """Dated FX source. Returns only dates the publisher actually issued."""

    name: str

    async def rates(self, start: date, end: date) -> list[PublishedFxRate]:
        """Return published rates in the inclusive range. Omit missing dates."""


class NewsProvider(Protocol):
    """Current ticker headlines. Callers must not ask for a historical range."""

    name: str

    async def headlines(self, symbol: str) -> list[NewsHeadline]:
        """Return the headlines Yahoo currently lists for `symbol`."""


class AnimeNewsProvider(Protocol):
    """Current anime headlines. Callers must not ask for a historical range."""

    name: str

    async def headlines(self) -> list[AnimeNewsHeadline]:
        """Return the headlines the anime news feed currently lists."""


class TextFetcher(Protocol):
    """HTTP GET that returns response text. Tests inject fixtures instead of the network."""

    async def get_text(self, url: str) -> str:
        """Fetch `url` and return the body as text."""


class BytesFetcher(Protocol):
    """HTTP GET that returns response bytes. Tests inject fixtures instead of the network."""

    async def get_bytes(self, url: str) -> bytes:
        """Fetch `url` and return the body as bytes."""


class JsonPoster(Protocol):
    """HTTP POST of a JSON body. Tests inject fixtures instead of the network."""

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        """Post `payload` to `url` and return the body as text."""


class AniListProvider(Protocol):
    """Current AniList charts. Callers must not ask for a historical range."""

    name: str

    async def chart(self, sort: str) -> list[AniListMedia]:
        """Return the current trending or popularity page."""

    async def media_by_ids(self, media_ids: list[int]) -> list[AniListMedia]:
        """Return current trending and popularity for the given AniList ids."""


class CalendarDateProvider(Protocol):
    """Upcoming premiere and finale dates. Incomplete source dates are omitted."""

    name: str

    async def upcoming(self, today: date) -> list[CalendarDate]:
        """Return complete upcoming dates the source currently publishes."""


class SteamPlayersProvider(Protocol):
    """Current Steam player counts. There is no historical player-count API here."""

    name: str

    async def current_players(self, app_id: str) -> int:
        """Return the current player count for one Steam app id."""


class Collector(Protocol):
    """One collection source. The worker depends on this interface, not a vendor SDK."""

    name: str

    async def collect(self, session: AsyncSession) -> str:
        """Collect one batch and return a short status string."""
