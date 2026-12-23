from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.fallback import FallbackPriceProvider
from mvs_index.collection.stooq import StooqPriceProvider, parse_stooq_csv
from mvs_index.collection.symbols import stooq_symbol
from mvs_index.collection.yahoo import YahooPriceProvider
from tests.unit.fakes import FakeFetcher, FakePriceProvider, bar

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_stooq_symbol_maps_tokyo_and_us() -> None:
    assert stooq_symbol("7974.T") == "7974.jp"
    assert stooq_symbol("NFLX") == "nflx.us"


def test_stooq_csv_fixture_parses_session_dates() -> None:
    payload = (FIXTURES / "stooq_nflx.csv").read_text(encoding="utf-8")
    bars = parse_stooq_csv(payload, date(2026, 12, 21), date(2026, 12, 22))
    assert [item.session_date for item in bars] == [date(2026, 12, 21), date(2026, 12, 22)]
    assert bars[-1].close == Decimal("93.25")


def test_stooq_rejects_non_csv_payload() -> None:
    with pytest.raises(ProviderError):
        parse_stooq_csv("Get your apikey", date(2026, 12, 21), date(2026, 12, 22))


@pytest.mark.asyncio
async def test_yahoo_uses_inclusive_end_and_fixture_rows() -> None:
    seen: dict[str, date] = {}

    def loader(symbol: str, start: date, end_exclusive: date) -> list[dict[str, object]]:
        seen["start"] = start
        seen["end_exclusive"] = end_exclusive
        return [
            {
                "session_date": date(2026, 12, 22),
                "open": 100,
                "high": 110,
                "low": 90,
                "close": 105,
                "volume": 10,
            }
        ]

    provider = YahooPriceProvider(loader)
    bars = await provider.history("7974.T", date(2026, 12, 22), date(2026, 12, 22))
    assert seen["end_exclusive"] == date(2026, 12, 23)
    assert bars[0].close == Decimal("105")
    assert bars[0].session_date == date(2026, 12, 22)


@pytest.mark.asyncio
async def test_fallback_uses_stooq_when_yahoo_fails() -> None:
    fetcher = FakeFetcher({"stooq.com": (FIXTURES / "stooq_nflx.csv").read_text(encoding="utf-8")})
    provider = FallbackPriceProvider(
        FakePriceProvider("yahoo", {}, fail=True),
        StooqPriceProvider(fetcher),
    )
    bars = await provider.history("NFLX", date(2026, 12, 21), date(2026, 12, 22))
    assert bars[-1].close == Decimal("93.25")
    assert "nflx.us" in fetcher.urls[0]


@pytest.mark.asyncio
async def test_yahoo_success_does_not_call_fallback() -> None:
    fallback = FakePriceProvider("stooq", {"NFLX": [bar(date(2026, 12, 22), "1")]})
    provider = FallbackPriceProvider(
        FakePriceProvider("yahoo", {"NFLX": [bar(date(2026, 12, 22), "93.25")]}),
        fallback,
    )
    bars = await provider.history("NFLX", date(2026, 12, 22), date(2026, 12, 22))
    assert bars[0].close == Decimal("93.25")
    assert fallback.calls == []
