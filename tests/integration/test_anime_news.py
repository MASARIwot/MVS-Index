from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select
from tests.unit.fakes import FakeAnimeNewsProvider, anime_headline
from tests.unit.test_posters import JPEG_BYTES

from mvs_index.analysis.anime_news import latest_anime_news_payloads
from mvs_index.analysis.news_posters import attach_news_posters
from mvs_index.collection.anime_news import AnimeNewsCollector
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.ports import AnimeNewsHeadline
from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import AnimeNewsItem, ServiceStatus, Title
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
            (await session.execute(select(AnimeNewsItem).order_by(AnimeNewsItem.url)))
            .scalars()
            .all()
        )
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


@pytest.mark.asyncio
async def test_multiple_anime_news_sources_deduplicate_and_isolate_failures(
    settings: Settings,
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    clock = FrozenClock(datetime(2026, 12, 23, 15, 0, tzinfo=UTC))

    class BrokenProvider:
        name = "broken"

        async def headlines(self) -> list[AnimeNewsHeadline]:
            raise RuntimeError("unexpected failure")

    class InvalidStorageProvider:
        name = "invalid-storage"

        async def headlines(self) -> list[AnimeNewsHeadline]:
            return [
                anime_headline("https://example.com/partial", "Partial article", "Yomimono"),
                anime_headline("https://example.com/invalid", "Invalid article", "x" * 121),
            ]

    first = FakeAnimeNewsProvider(
        "ann",
        [
            anime_headline(
                "https://www.animenewsnetwork.com/news/2026/blue-box",
                "Blue Box Gets Third Season",
            )
        ],
    )
    second = FakeAnimeNewsProvider(
        "yomimono",
        [
            anime_headline(
                "https://www.animenewsnetwork.com/news/2026/blue-box/?utm_source=rss",
                "Another headline",
                "Yomimono",
            ),
            anime_headline(
                "https://yomimono.id/blue-box",
                "BLUE BOX gets third season!",
                "Yomimono",
            ),
            anime_headline(
                "https://yomimono.id/frieren",
                "Frieren Returns",
                "Yomimono",
            ),
        ],
    )
    collector = AnimeNewsCollector(
        BrokenProvider(),
        additional_providers=[first, InvalidStorageProvider(), second],
        clock=clock,
    )
    schedule = delete(ServiceStatus).where(ServiceStatus.name.startswith("news:", autoescape=True))
    try:
        async with factory() as session:
            await session.execute(delete(AnimeNewsItem))
            await session.execute(schedule)
            await session.commit()
            result = await collector.collect(session)
            payload = await latest_anime_news_payloads(session)
            # Each worker cycle creates a new collector.
            recreated = AnimeNewsCollector(
                BrokenProvider(),
                additional_providers=[first, InvalidStorageProvider(), second],
                clock=clock,
            )
            repeated = await recreated.collect(session)
            calls_before_interval = (first.calls, second.calls)
            later = AnimeNewsCollector(
                BrokenProvider(),
                additional_providers=[first, second],
                clock=FrozenClock(clock.now() + timedelta(minutes=30)),
            )
            await later.collect(session)

        assert result == "anime-news:2:failed:2"
        assert repeated == "anime-news:0:failed:1"
        assert calls_before_interval == (1, 1)
        assert first.calls == 2
        assert second.calls == 2
        by_url = {item["url"]: item for item in payload}
        assert set(by_url) == {
            "https://www.animenewsnetwork.com/news/2026/blue-box",
            "https://yomimono.id/frieren",
        }
        frieren = by_url["https://yomimono.id/frieren"]
        assert frieren["headline"] == "Frieren Returns"
        assert frieren["source"] == "Yomimono"
        assert frieren["summary_permission"] == "allowed"
        assert frieren["attribution"] == {
            "name": "Yomimono",
            "url": "https://yomimono.id/",
            "language": "en",
            "license": "CC BY 4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
        }
    finally:
        async with factory() as session:
            await session.execute(schedule)
            await session.commit()
        await dispose_engine()


@pytest.mark.asyncio
async def test_latest_anime_news_includes_multiple_sources(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    try:
        async with factory() as session:
            await session.execute(delete(AnimeNewsItem))
            session.add(
                AnimeNewsItem(
                    url="https://yomimono.id/older",
                    headline="Older Yomimono story",
                    source="Yomimono",
                    published_at=datetime(2026, 12, 20, tzinfo=UTC),
                )
            )
            for index in range(12):
                session.add(
                    AnimeNewsItem(
                        url=f"https://www.animenewsnetwork.com/news/{index}",
                        headline=f"ANN story {index}",
                        source="Anime News Network",
                        published_at=datetime(2026, 12, 23, index, tzinfo=UTC),
                    )
                )
            await session.commit()
            payload = await latest_anime_news_payloads(session, limit=10)
        assert len(payload) == 10
        assert {item["source"] for item in payload} == {"Anime News Network", "Yomimono"}
        assert [item["published_at"] for item in payload] == sorted(
            (item["published_at"] for item in payload), reverse=True
        )
    finally:
        await dispose_engine()


@pytest.mark.asyncio
async def test_latest_anime_news_reads_past_legacy_duplicates(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    try:
        async with factory() as session:
            await session.execute(delete(AnimeNewsItem))
            headlines = [
                ("older", "Frieren Returns", 1),
                ("original", "Blue Box Gets Third Season", 4),
                ("duplicate-1", "Blue Box Gets Third Season!", 3),
                ("duplicate-2", "BLUE BOX GETS THIRD SEASON", 2),
            ]
            for slug, headline, hour in headlines:
                session.add(
                    AnimeNewsItem(
                        url=f"https://yomimono.id/{slug}",
                        headline=headline,
                        source="Yomimono",
                        published_at=datetime(2026, 12, 23, hour, tzinfo=UTC),
                    )
                )
            await session.commit()
            payload = await latest_anime_news_payloads(session, limit=2)
        assert [item["url"] for item in payload] == [
            "https://yomimono.id/original",
            "https://yomimono.id/older",
        ]
    finally:
        await dispose_engine()


@pytest.mark.asyncio
async def test_news_items_get_only_stored_posters(settings: Settings, tmp_path) -> None:
    library = PosterLibrary(tmp_path)
    init_engine(settings)
    async with get_session_factory()() as session:
        title = Title(
            kind="anime",
            name_en="Quixotic Lantern Brigade",
            name_uk="Quixotic Lantern Brigade",
            external_id="news-poster-1",
            poster_path=library.save("990001", JPEG_BYTES),
        )
        session.add(title)
        await session.flush()
        items = [
            {"headline": "Quixotic Lantern Brigade Returns", "summary": None},
            {"headline": "Unrelated", "image_url": "https://cdn.animenewsnetwork.com/a.jpg"},
        ]
        await attach_news_posters(session, items, library)
        assert items[0]["poster"] == {
            "title_id": title.id,
            "title": title.name_en,
            "url": "/posters/990001.jpg",
        }
        assert items[1]["poster"] is None
        await session.rollback()
    await dispose_engine()
