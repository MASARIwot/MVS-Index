from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from mvs_index.analysis.http import SentimentRequestError
from mvs_index.analysis.sentiment import PROMPT_VERSION, HeadlineSentiment, SentimentPayloadError
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import (
    AniListMedia,
    AnimeNewsHeadline,
    CalendarDate,
    DailyBar,
    NewsHeadline,
    PublishedFxRate,
)


class FakeFetcher:
    def __init__(self, bodies: dict[str, str]) -> None:
        self.bodies = bodies
        self.urls: list[str] = []

    async def get_text(self, url: str) -> str:
        self.urls.append(url)
        for key, body in self.bodies.items():
            if key in url:
                return body
        raise ProviderError(f"no fixture for {url}")


class FakePriceProvider:
    def __init__(self, name: str, bars: dict[str, list[DailyBar]], fail: bool = False) -> None:
        self.name = name
        self._bars = bars
        self._fail = fail
        self.calls: list[tuple[str, date, date]] = []

    async def history(self, symbol: str, start: date, end: date) -> list[DailyBar]:
        self.calls.append((symbol, start, end))
        if self._fail:
            raise ProviderError(f"{self.name} failed")
        return [bar for bar in self._bars.get(symbol, []) if start <= bar.session_date <= end]


class FakeNewsProvider:
    def __init__(
        self,
        name: str,
        headlines: dict[str, list[NewsHeadline]],
        fail: bool = False,
    ) -> None:
        self.name = name
        self._headlines = headlines
        self._fail = fail
        self.calls: list[str] = []

    async def headlines(self, symbol: str) -> list[NewsHeadline]:
        self.calls.append(symbol)
        if self._fail:
            raise ProviderError(f"{self.name} failed")
        return list(self._headlines.get(symbol, []))


class FakeAnimeNewsProvider:
    def __init__(
        self,
        name: str,
        headlines: list[AnimeNewsHeadline],
        fail: bool = False,
    ) -> None:
        self.name = name
        self._headlines = headlines
        self._fail = fail
        self.calls = 0

    async def headlines(self) -> list[AnimeNewsHeadline]:
        self.calls += 1
        if self._fail:
            raise ProviderError(f"{self.name} failed")
        return list(self._headlines)


class FakePoster:
    def __init__(self, bodies: dict[str, str]) -> None:
        self.bodies = bodies
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        self.calls.append((url, payload))
        variables = payload.get("variables")
        sort = None
        if isinstance(variables, dict):
            raw_sort = variables.get("sort")
            if isinstance(raw_sort, list) and raw_sort:
                sort = str(raw_sort[0])
            if variables.get("ids") is not None:
                sort = "ids"
        query = str(payload.get("query") or "")
        page = 1
        if isinstance(variables, dict) and isinstance(variables.get("page"), int):
            page = variables["page"]
        if "query Premieres" in query:
            sort = f"premieres:{page}" if f"premieres:{page}" in self.bodies else "premieres"
        elif "query Finales" in query:
            sort = f"finales:{page}" if f"finales:{page}" in self.bodies else "finales"
        key = sort or url
        if key in self.bodies:
            return self.bodies[key]
        raise ProviderError(f"no fixture for {key}")


class FakeAniListProvider:
    def __init__(
        self,
        charts: dict[str, list[AniListMedia]],
        by_id: dict[int, AniListMedia] | None = None,
        fail: bool = False,
    ) -> None:
        self.name = "anilist"
        self._charts = charts
        self._by_id = by_id or {}
        self._fail = fail
        self.chart_calls: list[str] = []
        self.id_calls: list[list[int]] = []

    async def chart(self, sort: str) -> list[AniListMedia]:
        self.chart_calls.append(sort)
        if self._fail:
            raise ProviderError("anilist failed")
        return list(self._charts.get(sort, []))

    async def media_by_ids(self, media_ids: list[int]) -> list[AniListMedia]:
        self.id_calls.append(list(media_ids))
        if self._fail:
            raise ProviderError("anilist failed")
        return [self._by_id[media_id] for media_id in media_ids if media_id in self._by_id]


class FakeCalendarDateProvider:
    def __init__(
        self,
        dates: list[CalendarDate],
        fail: bool = False,
    ) -> None:
        self.name = "anilist"
        self._dates = dates
        self._fail = fail
        self.calls: list[date] = []

    async def upcoming(self, today: date) -> list[CalendarDate]:
        self.calls.append(today)
        if self._fail:
            raise ProviderError("anilist calendar failed")
        return list(self._dates)


class FakeSteamProvider:
    def __init__(self, counts: dict[str, int], fail: bool = False) -> None:
        self.name = "steam"
        self._counts = counts
        self._fail = fail
        self.calls: list[str] = []

    async def current_players(self, app_id: str) -> int:
        self.calls.append(app_id)
        if self._fail or app_id not in self._counts:
            raise ProviderError(f"steam failed for {app_id}")
        return self._counts[app_id]


class FakeFxProvider:
    def __init__(self, name: str, rows: list[PublishedFxRate], fail: bool = False) -> None:
        self.name = name
        self._rows = rows
        self._fail = fail

    async def rates(self, start: date, end: date) -> list[PublishedFxRate]:
        if self._fail:
            raise ProviderError(f"{self.name} failed")
        return [row for row in self._rows if start <= row.rate_date <= end]


def bar(day: date, close: str) -> DailyBar:
    value = Decimal(close)
    return DailyBar(day, value, value, value, value, Decimal("1000"))


def fx(quote: str, day: date, rate: str, source: str) -> PublishedFxRate:
    return PublishedFxRate("USD", quote, day, Decimal(rate), source)


def anilist_media(
    media_id: int,
    name: str,
    trending: int,
    popularity: int,
    cover_url: str | None = None,
) -> AniListMedia:
    return AniListMedia(
        media_id=media_id,
        name_en=name,
        name_romaji=name,
        trending=trending,
        popularity=popularity,
        cover_url=cover_url,
    )


class FakeBytesFetcher:
    def __init__(self, bodies: dict[str, bytes], fail: bool = False) -> None:
        self.bodies = bodies
        self.fail = fail
        self.urls: list[str] = []

    async def get_bytes(self, url: str) -> bytes:
        self.urls.append(url)
        if self.fail or url not in self.bodies:
            raise ProviderError(f"no poster fixture for {url}")
        return self.bodies[url]


class FakeSentimentProvider:
    def __init__(
        self,
        scores: dict[str, HeadlineSentiment] | None = None,
        fail: bool = False,
        enabled: bool = True,
    ) -> None:
        self.name = "fake"
        self.model = "fake-model"
        self.prompt_version = PROMPT_VERSION
        self.enabled = enabled
        self._scores = scores or {}
        self._fail = fail
        self.calls: list[tuple[str, str]] = []

    async def score(self, headline: str, symbol: str) -> HeadlineSentiment:
        self.calls.append((headline, symbol))
        if not self.enabled:
            raise SentimentPayloadError("sentiment scoring is disabled")
        if self._fail:
            raise SentimentRequestError("sentiment model request failed")
        if headline in self._scores:
            return self._scores[headline]
        return HeadlineSentiment(score=Decimal("0.2500"), reason="Fixture score.")


def headline(
    url: str,
    title: str,
    source: str = "Reuters",
    published_at: datetime | None = None,
) -> NewsHeadline:
    return NewsHeadline(
        url=url,
        headline=title,
        source=source,
        published_at=published_at or datetime(2026, 12, 22, 12, 0, tzinfo=UTC),
    )


def anime_headline(
    url: str,
    title: str,
    source: str = "Anime News Network",
    published_at: datetime | None = None,
    image_url: str | None = None,
) -> AnimeNewsHeadline:
    return AnimeNewsHeadline(
        url=url,
        headline=title,
        source=source,
        published_at=published_at or datetime(2026, 12, 23, 14, 0, tzinfo=UTC),
        image_url=image_url,
    )
