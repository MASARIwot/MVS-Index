from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import DailyBar, NewsHeadline, PublishedFxRate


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
