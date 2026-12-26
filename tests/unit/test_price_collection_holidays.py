import logging
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.trading_day import get_exchange, is_trading_day, last_completed_session
from mvs_index.collection import prices
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.errors import ProviderError, sanitize_text
from mvs_index.collection.fallback import FallbackPriceProvider
from mvs_index.collection.http import HttpxTextFetcher
from mvs_index.collection.ports import DailyBar
from mvs_index.collection.prices import PriceCollector
from mvs_index.collection.stooq import StooqPriceProvider
from mvs_index.collection.yahoo import YahooPriceProvider
from tests.unit.fakes import FakePriceProvider, bar


class MemoryStore:
    def __init__(self) -> None:
        self.tickers = [
            SimpleNamespace(id=1, symbol="DIS", exchange="XNYS"),
            SimpleNamespace(id=2, symbol="NFLX", exchange="XNAS"),
            SimpleNamespace(id=3, symbol="7974.T", exchange="XTKS"),
        ]
        self.bars: dict[int, dict[date, DailyBar]] = {ticker.id: {} for ticker in self.tickers}

    def seed(self, day: date) -> None:
        for ticker in self.tickers:
            self.bars[ticker.id][day] = bar(day, "100")

    async def execute(self, statement: Any) -> Any:
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=list))

    async def commit(self) -> None:
        pass

    @property
    def session(self) -> AsyncSession:
        return cast(AsyncSession, self)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    memory = MemoryStore()

    async def active_tickers(session: Any) -> list[Any]:
        return memory.tickers

    async def last_price_date(session: Any, ticker_id: int) -> date | None:
        return max(memory.bars[ticker_id], default=None)

    async def upsert_daily_bar(session: Any, ticker_id: int, item: DailyBar) -> None:
        memory.bars[ticker_id][item.session_date] = item

    monkeypatch.setattr(prices, "active_tickers", active_tickers)
    monkeypatch.setattr(prices, "last_price_date", last_price_date)
    monkeypatch.setattr(prices, "upsert_daily_bar", upsert_daily_bar)
    return memory


def after_close(day: date) -> FrozenClock:
    # 23:00 UTC is after both exchanges close on this date.
    return FrozenClock(datetime(day.year, day.month, day.day, 23, 0, tzinfo=UTC))


class RecordingYahoo:
    def __init__(self, available: dict[str, list[date]]) -> None:
        self.available = available
        self.calls: list[tuple[str, date, date]] = []

    def __call__(self, symbol: str, start: date, end_exclusive: date) -> list[dict[str, Any]]:
        end = end_exclusive - timedelta(days=1)
        self.calls.append((symbol, start, end))
        return [
            {"session_date": day, "close": 101}
            for day in self.available.get(symbol, [])
            if start <= day <= end
        ]


class TimeoutFetcher:
    def __init__(self) -> None:
        self.urls: list[str] = []

    async def get_text(self, url: str) -> str:
        self.urls.append(url)
        try:
            raise httpx.ConnectTimeout(f"connection timed out for {url}")
        except httpx.ConnectTimeout as exc:
            raise ProviderError(f"request failed for {url}") from exc


def failure_logs(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("price collection failed")
    ]


@pytest.mark.parametrize("day", [date(2026, 12, 25), date(2026, 12, 26), date(2026, 12, 27)])
async def test_us_christmas_and_following_weekend_skip_collection(
    store: MemoryStore, day: date, caplog: pytest.LogCaptureFixture
) -> None:
    christmas = date(2026, 12, 25)
    previous = date(2026, 12, 24)
    store.seed(previous)
    original = {ticker_id: dict(items) for ticker_id, items in store.bars.items()}
    yahoo = RecordingYahoo({"7974.T": [christmas]})
    stooq = TimeoutFetcher()
    provider = FallbackPriceProvider(YahooPriceProvider(yahoo), StooqPriceProvider(stooq))

    for code in ("XNYS", "XNAS"):
        exchange = get_exchange(code)
        assert not is_trading_day(exchange, day)
        assert last_completed_session(exchange, after_close(day).now()) == previous
    assert is_trading_day(get_exchange("XTKS"), christmas)
    if day != christmas:
        assert not is_trading_day(get_exchange("XTKS"), day)

    collector = PriceCollector(provider, after_close(day))
    assert await collector.collect(store) == "prices:1:failed:0"  # type: ignore[arg-type]
    assert yahoo.calls == [("7974.T", christmas, christmas)]
    assert stooq.urls == []
    assert store.bars[1] == original[1]
    assert store.bars[2] == original[2]
    assert set(store.bars[3]) == {previous, christmas}

    yahoo.calls.clear()
    assert await collector.collect(store) == "prices:0:failed:0"  # type: ignore[arg-type]
    assert yahoo.calls == []
    assert failure_logs(caplog) == []


async def test_collection_resumes_on_next_us_session(store: MemoryStore) -> None:
    store.tickers = store.tickers[:2]
    store.seed(date(2026, 12, 24))
    monday = date(2026, 12, 28)
    provider = FakePriceProvider(
        "yahoo",
        {
            "DIS": [bar(date(2026, 12, 25), "99"), bar(monday, "101")],
            "NFLX": [bar(monday, "102")],
        },
    )
    result = await PriceCollector(provider, after_close(monday)).collect(store.session)
    assert result == "prices:2:failed:0"
    assert provider.calls == [
        ("DIS", date(2026, 12, 25), monday),
        ("NFLX", date(2026, 12, 25), monday),
    ]
    assert set(store.bars[1]) == {date(2026, 12, 24), monday}


@pytest.mark.parametrize(
    "day",
    [
        date(2026, 12, 31),
        date(2027, 1, 1),
        date(2027, 1, 2),
        date(2027, 1, 3),
        # Later years include weekday closures on 2 and 3 January.
        date(2027, 12, 31),
        date(2028, 1, 1),
        date(2028, 1, 2),
        date(2028, 1, 3),
        date(2029, 1, 1),
        date(2029, 1, 2),
        date(2029, 1, 3),
    ],
)
async def test_tokyo_new_year_closures_skip_collection(store: MemoryStore, day: date) -> None:
    store.tickers = [store.tickers[2]]
    last_open = date(day.year - 1 if day.month == 1 else day.year, 12, 30)
    while last_open.weekday() >= 5:
        last_open -= timedelta(days=1)
    store.seed(last_open)
    provider = FakePriceProvider("yahoo", {}, fail=True)
    now = datetime(day.year, day.month, day.day, 18, 0, tzinfo=ZoneInfo("Asia/Tokyo"))

    tokyo = get_exchange("XTKS")
    assert not is_trading_day(tokyo, day)
    assert last_completed_session(tokyo, now) == last_open
    result = await PriceCollector(provider, FrozenClock(now)).collect(store.session)
    assert result == "prices:0:failed:0"
    assert provider.calls == []
    assert set(store.bars[3]) == {last_open}


async def test_tokyo_collection_resumes_after_new_year(store: MemoryStore) -> None:
    store.tickers = [store.tickers[2]]
    store.seed(date(2026, 12, 30))
    reopening = date(2027, 1, 4)
    provider = FakePriceProvider("yahoo", {"7974.T": [bar(reopening, "101")]})
    result = await PriceCollector(provider, after_close(reopening)).collect(store.session)
    assert result == "prices:1:failed:0"
    assert provider.calls == [("7974.T", date(2026, 12, 31), reopening)]
    assert set(store.bars[3]) == {date(2026, 12, 30), reopening}


async def test_provider_failure_on_open_session_fails_and_logs_redacted_errors(
    store: MemoryStore, caplog: pytest.LogCaptureFixture
) -> None:
    store.tickers = store.tickers[:2]
    previous = date(2026, 12, 24)
    store.seed(previous)
    original = {ticker_id: dict(items) for ticker_id, items in store.bars.items()}
    monday = date(2026, 12, 28)
    secret = "test-secret-stooq-key"

    def yahoo_loader(symbol: str, start: date, end: date) -> list[dict[str, Any]]:
        if symbol == "DIS":
            raise RuntimeError("Yahoo unavailable: https://example.test/chart?crumb=yahoo-secret")
        return []

    stooq = TimeoutFetcher()
    provider = FallbackPriceProvider(
        YahooPriceProvider(yahoo_loader),
        StooqPriceProvider(stooq, api_key=secret),
    )
    with caplog.at_level(logging.WARNING):
        result = await PriceCollector(provider, after_close(monday)).collect(store.session)

    assert result == "prices:0:failed:2"
    assert store.bars == original
    logs = failure_logs(caplog)
    assert len(logs) == 4
    for symbol in ("DIS", "NFLX"):
        for name in ("yahoo", "stooq"):
            matching = [
                line
                for line in logs
                if f"ticker={symbol} " in line and f"provider={name} " in line
            ]
            assert len(matching) == 1
            assert "start=2026-12-25 end=2026-12-28" in matching[0]
    assert "Yahoo unavailable" in caplog.text
    assert "yahoo returned no bars for NFLX" in caplog.text
    assert "ConnectTimeout" in caplog.text
    assert secret not in caplog.text
    assert "yahoo-secret" not in caplog.text
    assert "apikey=" not in caplog.text
    assert "?" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


async def test_direct_provider_failure_is_logged(
    store: MemoryStore, caplog: pytest.LogCaptureFixture
) -> None:
    store.tickers = store.tickers[:1]
    store.seed(date(2026, 12, 24))
    provider = FakePriceProvider("yahoo", {}, fail=True)
    result = await PriceCollector(provider, after_close(date(2026, 12, 28))).collect(store.session)
    assert result == "prices:0:failed:1"
    logs = failure_logs(caplog)
    assert len(logs) == 1
    assert "ticker=DIS start=2026-12-25 end=2026-12-28 provider=yahoo" in logs[0]
    assert "yahoo failed" in logs[0]


async def test_stooq_redacts_bare_api_key(caplog: pytest.LogCaptureFixture) -> None:
    secret = "bare-test-secret"

    class Fetcher:
        async def get_text(self, url: str) -> str:
            raise ProviderError(f"invalid credential {secret}")

    provider = FallbackPriceProvider(
        FakePriceProvider("yahoo", {}, fail=True),
        StooqPriceProvider(Fetcher(), api_key=secret),
    )
    with pytest.raises(ProviderError, match="no price provider returned bars"):
        await provider.history("DIS", date(2026, 12, 28), date(2026, 12, 28))
    assert secret not in caplog.text
    assert "invalid credential [redacted]" in caplog.text


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            "failed https://user:pass@example.test/path?x=hidden#fragment",
            "failed https://[redacted]@example.test/path[redacted]",
        ),
        ("failed /path%3Fapikey%3Dhidden", "failed /path[redacted]"),
        ('failed {"api_key": "hidden"}', 'failed {"api_key": [redacted]}'),
        ("failed Authorization: Bearer hidden", "failed Authorization: [redacted]"),
        ("failed token=hidden\nnext line", "failed token=[redacted] next line"),
    ],
)
def test_sanitize_provider_errors(message: str, expected: str) -> None:
    assert sanitize_text(message) == expected


async def test_http_request_logs_redact_query_strings(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="ok"))
    client_class = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: client_class(transport=transport, **kwargs)
    )
    with caplog.at_level(logging.INFO, logger="httpx"):
        await HttpxTextFetcher().get_text("https://stooq.com/q/d/l/?s=dis.us&apikey=hidden")
    assert "https://stooq.com/q/d/l/[redacted]" in caplog.text
    assert "hidden" not in caplog.text


def test_calendar_covers_future_decades() -> None:
    # 25 Dec 2035 is a Tuesday; 31 Dec 2035 is a Monday.
    for code in ("XNYS", "XNAS"):
        assert not is_trading_day(get_exchange(code), date(2035, 12, 25))
        assert is_trading_day(get_exchange(code), date(2035, 12, 31))
    assert is_trading_day(get_exchange("XTKS"), date(2035, 12, 25))
    assert not is_trading_day(get_exchange("XTKS"), date(2035, 12, 31))
