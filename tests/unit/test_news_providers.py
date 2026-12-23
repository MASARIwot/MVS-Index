import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.yahoo_news import YahooNewsProvider, headlines_from_payload

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_nested_yahoo_fixture_keeps_headline_link_source_and_time() -> None:
    rows = json.loads((FIXTURES / "yahoo_news_nested.json").read_text(encoding="utf-8"))
    headlines = headlines_from_payload(rows)
    assert len(headlines) == 1
    item = headlines[0]
    assert item.headline == "Nintendo announces a new console"
    assert item.url == "https://finance.yahoo.com/news/nintendo-console.html"
    assert item.source == "Reuters"
    assert item.published_at == datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def test_legacy_yahoo_fixture_drops_duplicate_links() -> None:
    rows = json.loads((FIXTURES / "yahoo_news_legacy.json").read_text(encoding="utf-8"))
    headlines = headlines_from_payload(rows)
    assert len(headlines) == 1
    assert headlines[0].headline == "Sony shares rise after holiday sales"
    assert headlines[0].source == "Bloomberg"
    assert headlines[0].published_at == datetime.fromtimestamp(1797937200, UTC)


def test_incomplete_or_unsafe_headlines_are_skipped() -> None:
    headlines = headlines_from_payload(
        [
            {"title": "No link", "publisher": "Reuters", "providerPublishTime": 1797937200},
            {
                "title": "Bad scheme",
                "link": "javascript:alert(1)",
                "publisher": "Reuters",
                "providerPublishTime": 1797937200,
            },
        ]
    )
    assert headlines == []


@pytest.mark.asyncio
async def test_yahoo_news_provider_asks_only_for_the_symbol() -> None:
    seen: list[str] = []

    def loader(symbol: str) -> list[dict[str, object]]:
        seen.append(symbol)
        return json.loads((FIXTURES / "yahoo_news_nested.json").read_text(encoding="utf-8"))

    headlines = await YahooNewsProvider(loader).headlines("7974.T")
    assert seen == ["7974.T"]
    assert headlines[0].url.endswith("nintendo-console.html")


@pytest.mark.asyncio
async def test_yahoo_news_provider_wraps_loader_failures() -> None:
    def loader(symbol: str) -> list[dict[str, object]]:
        raise RuntimeError(f"offline {symbol}")

    with pytest.raises(ProviderError):
        await YahooNewsProvider(loader).headlines("NFLX")


@pytest.mark.asyncio
async def test_empty_yahoo_news_is_not_an_error() -> None:
    headlines = await YahooNewsProvider(lambda _symbol: []).headlines("4816.T")
    assert headlines == []
