from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, func, select
from tests.unit.fakes import FakeAnimeNewsProvider, anime_headline

from mvs_index.analysis.anime_news import latest_anime_news_payloads
from mvs_index.collection.anime_news import AnimeNewsCollector
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import AnimeNewsItem
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

ANN_URL = "https://www.animenewsnetwork.com/seasonal/2026/fall/.244125"
REVIEW_URL = (
    "https://www.animenewsnetwork.com/review/nia-liston-the-merciless-maiden/episode-12/.245146"
)


@pytest.mark.asyncio
async def test_anime_news_collector_stores_current_headlines_once(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeAnimeNewsProvider(
        "ann",
        [
            anime_headline(
                ANN_URL,
                "The Worst Anime of Fall 2026",
                image_url=(
                    "https://www.animenewsnetwork.com/thumbnails/crop600x315gJ5/"
                    "herald/203890/horrorcollector1.jpg"
                ),
            ),
            anime_headline(ANN_URL, "The Worst Anime of Fall 2026"),
            anime_headline(
                REVIEW_URL,
                "Nia Liston: The Merciless Maiden ‒ Episode 12",
                published_at=datetime(2026, 12, 23, 13, 30, tzinfo=UTC),
            ),
        ],
    )

    async with factory() as session:
        await session.execute(delete(AnimeNewsItem))
        await session.commit()
        first = await AnimeNewsCollector(provider).collect(session)
        second = await AnimeNewsCollector(provider).collect(session)
        rows = (
            await session.execute(select(AnimeNewsItem).order_by(AnimeNewsItem.url))
        ).scalars().all()
        payload = await latest_anime_news_payloads(session)
        stored_count = await session.scalar(select(func.count()).select_from(AnimeNewsItem))

    await dispose_engine()

    assert first == "anime-news:2:failed:0"
    assert second == "anime-news:0:failed:0"
    assert stored_count == 2
    by_url = {item.url: item for item in rows}
    seasonal = by_url[ANN_URL]
    review = by_url[REVIEW_URL]
    assert seasonal.headline == "The Worst Anime of Fall 2026"
    assert seasonal.source == "Anime News Network"
    assert seasonal.published_at == datetime(2026, 12, 23, 14, 0, tzinfo=UTC)
    assert seasonal.image_url == (
        "https://www.animenewsnetwork.com/thumbnails/crop600x315gJ5/"
        "herald/203890/horrorcollector1.jpg"
    )
    assert review.headline == "Nia Liston: The Merciless Maiden ‒ Episode 12"
    assert review.image_url is None
    assert {item["url"] for item in payload} == {ANN_URL, REVIEW_URL}
    assert payload[0]["headline"] == "The Worst Anime of Fall 2026"
    assert payload[0]["image_url"] == seasonal.image_url
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_anime_news_collector_does_not_store_when_the_feed_fails(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeAnimeNewsProvider("ann", [], fail=True)

    async with factory() as session:
        await session.execute(delete(AnimeNewsItem))
        await session.commit()
        result = await AnimeNewsCollector(provider).collect(session)
        stored_count = await session.scalar(select(func.count()).select_from(AnimeNewsItem))

    await dispose_engine()

    assert result == "anime-news:0:failed:1"
    assert stored_count == 0
