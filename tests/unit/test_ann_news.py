from datetime import UTC, datetime
from pathlib import Path

import pytest

from mvs_index.collection.ann_news import (
    FEED_URL,
    AnimeNewsNetworkProvider,
    headlines_from_rss,
)
from mvs_index.collection.errors import ProviderError
from tests.unit.fakes import FakeFetcher

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_ann_fixture_keeps_headline_link_source_and_time() -> None:
    headlines = headlines_from_rss((FIXTURES / "ann_rss.xml").read_text(encoding="utf-8"))
    assert len(headlines) == 2
    first = headlines[0]
    assert first.headline == "The Worst Anime of Fall 2026"
    assert first.url == "https://www.animenewsnetwork.com/seasonal/2026/fall/.244125"
    assert first.source == "Anime News Network"
    assert first.published_at == datetime(2026, 12, 23, 14, 0, tzinfo=UTC)
    second = headlines[1]
    assert second.headline == "Nia Liston: The Merciless Maiden ‒ Episode 12"
    assert second.published_at == datetime(2026, 12, 23, 13, 30, tzinfo=UTC)


def test_invalid_ann_rss_is_an_error() -> None:
    with pytest.raises(ProviderError):
        headlines_from_rss("<rss><channel>")


@pytest.mark.asyncio
async def test_ann_provider_asks_only_for_the_public_feed() -> None:
    fetcher = FakeFetcher({FEED_URL: (FIXTURES / "ann_rss.xml").read_text(encoding="utf-8")})
    headlines = await AnimeNewsNetworkProvider(fetcher).headlines()
    assert fetcher.urls == [FEED_URL]
    assert headlines[0].url.endswith(".244125")


@pytest.mark.asyncio
async def test_ann_provider_wraps_fetch_failures() -> None:
    fetcher = FakeFetcher({})
    with pytest.raises(ProviderError):
        await AnimeNewsNetworkProvider(fetcher).headlines()
