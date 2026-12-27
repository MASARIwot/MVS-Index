from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, or_, select, text
from tests.integration.test_anilist_schedule import MutableClock
from tests.unit.fakes import FakeAniListProvider, anilist_media

from mvs_index.collection.anilist import POPULARITY_SORT, TRENDING_SORT
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.mentions import AniListCollector
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import (
    AnimeNewsItem,
    CalendarEvent,
    EpisodeAiring,
    MentionSnapshot,
    MentionTrend,
    ServiceStatus,
    Title,
    TitleDetails,
    TitleTicker,
)

pytestmark = pytest.mark.integration


@pytest.fixture
async def popularity_db(api_client):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            for model in (
                MentionTrend,
                MentionSnapshot,
                CalendarEvent,
                EpisodeAiring,
                TitleTicker,
                TitleDetails,
                Title,
            ):
                await session.execute(delete(model))
            await session.execute(
                delete(ServiceStatus).where(
                    or_(
                        ServiceStatus.name.in_(("anilist", "anilist_collection_day")),
                        ServiceStatus.name.startswith("anilist_partial:", autoescape=True),
                    )
                )
            )
            await session.execute(
                delete(AnimeNewsItem).where(AnimeNewsItem.url.like("https://popularity.test/%"))
            )
            await session.commit()

    await reset()
    yield factory
    await reset()


async def test_popularity_endpoint_empty(api_client, popularity_db) -> None:
    response = await api_client.get("/api/v1/popularity")
    assert response.status_code == 200
    payload = response.json()
    assert payload["history"] == []
    assert payload["selected"] is None
    assert payload["available_days"] == []
    assert response.headers["cache-control"] == "no-store"


async def test_popularity_endpoint_reads_only_stored_anime(
    api_client, popularity_db, monkeypatch
) -> None:
    now = datetime.now(UTC)
    today = now.date()
    earlier = today - timedelta(days=3)
    async with popularity_db() as session:
        first = Title(kind="anime", name_en="Stored Anime One", name_uk="Перше", external_id="101")
        second = Title(kind="anime", name_en="Stored Anime Two", name_uk="Друге", external_id="102")
        missing = Title(
            kind="anime", name_en="Stored Anime Three", name_uk="Третє", external_id="103"
        )
        game = Title(kind="game", name_en="Game", name_uk="Гра", external_id="101")
        session.add_all([first, second, missing, game])
        await session.flush()
        session.add(
            TitleDetails(
                title_id=first.id,
                anilist_id=101,
                format="TV",
                status="FINISHED",
                season="FALL",
                season_year=2026,
                episodes=24,
                average_score=85,
                genres=["Drama"],
                studios=[{"anilist_id": 7, "name": "Studio Seven"}],
                next_refresh_at=now,
            )
        )
        # Metadata belonging to a different AniList identity is ignored.
        session.add(
            TitleDetails(
                title_id=second.id,
                anilist_id=999,
                format="MOVIE",
                episodes=1,
                average_score=10,
                next_refresh_at=now,
            )
        )
        for title, day, source, value in (
            (first, earlier, "anilist_popularity", 100),
            (first, today, "anilist_popularity", 130),
            (second, today, "anilist_popularity", 0),
            (first, today, "anilist_trending", 5),
            (game, today, "anilist_popularity", 9000),
            (game, today - timedelta(days=1), "steam", 8000),
            (first, today, "steam", 7000),
        ):
            session.add(
                MentionSnapshot(
                    title_id=title.id,
                    snapshot_date=day,
                    source=source,
                    value=Decimal(value),
                )
            )
        session.add(
            ServiceStatus(
                name="anilist",
                last_seen_at=now,
                detail="anilist:3:failed:1:rate_limited",
            )
        )
        for index, offset in enumerate((timedelta(hours=1), timedelta(hours=-1)), start=1):
            session.add(
                EpisodeAiring(
                    anilist_id=900000 + index,
                    media_id=101,
                    title_id=first.id,
                    label_en="Stored Anime One",
                    label_uk="Перше",
                    episode=index,
                    airing_at=now + offset,
                    collected_at=now,
                )
            )
        session.add(
            AnimeNewsItem(
                url="https://popularity.test/1",
                headline="Stored Anime One and Stored Anime Two",
                source="test",
                published_at=now,
            )
        )
        await session.commit()

    async def forbidden(*args, **kwargs):
        raise AssertionError("The popularity endpoint must not make external requests")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden)

    response = await api_client.get("/api/v1/popularity")
    assert response.status_code == 200
    payload = response.json()
    assert payload["available_days"] == [earlier.isoformat(), today.isoformat()]
    selected = payload["selected"]
    assert selected["statistics"]["total"] == 130
    assert selected["statistics"]["title_count"] == 2
    assert selected["statistics"]["known_episodes"] == 24
    assert selected["statistics"]["average_score"] == 85
    assert selected["trending"] == 5
    assert selected["provisional"] is True
    assert selected["partial"] is True
    assert selected["change"]["comparable"] == 30
    assert selected["change"]["entering_count"] == 1
    assert payload["latest_coverage"] == {"stored_title_count": 3, "missing_title_count": 1}
    assert payload["current_context"]["upcoming_episode_airings"] == 1
    assert payload["current_context"]["matched_news_articles"] == 1

    filtered = await api_client.get(
        "/api/v1/popularity",
        params={
            "day": earlier.isoformat(),
            "format": "TV",
            "genre": "Drama",
            "year": "2026",
            "studio": "7",
            "season": "FALL",
            "status": "FINISHED",
        },
    )
    assert filtered.status_code == 200
    historical = filtered.json()
    assert historical["selected"]["statistics"]["total"] == 100
    assert historical["selected"]["partial"] is False
    assert historical["selected"]["provisional"] is False
    assert historical["metadata_source"] == "current"

    unknown = await api_client.get("/api/v1/popularity", params={"format": "__unknown__"})
    assert unknown.json()["selected"]["statistics"]["title_count"] == 1
    assert unknown.json()["selected"]["statistics"]["average_score"] is None

    async with popularity_db() as session:
        status = await session.get(ServiceStatus, "anilist")
        assert status is not None
        status.detail = "anilist:3:failed:0"
        await session.commit()
        count = len((await session.execute(select(MentionSnapshot))).scalars().all())
        assert count == 7

    refreshed = await api_client.get("/api/v1/popularity")
    assert refreshed.json()["selected"]["partial"] is False

    # The read-only transaction settings must not leak into later pooled connections.
    async with popularity_db() as session:
        assert await session.scalar(text("SHOW transaction_read_only")) == "off"


@pytest.mark.parametrize(
    "params",
    [{"day": "not-a-date"}, {"format": ""}, {"genre": "x" * 211}],
)
async def test_popularity_endpoint_rejects_invalid_queries(
    api_client, popularity_db, params
) -> None:
    response = await api_client.get("/api/v1/popularity", params=params)
    assert response.status_code == 422


async def test_partial_collection_keeps_snapshot_day_across_midnight(
    api_client, popularity_db
) -> None:
    today = datetime.now(UTC).date()
    first_day = today - timedelta(days=2)
    next_day = today - timedelta(days=1)
    clock = MutableClock(
        datetime.combine(first_day, datetime.min.time(), tzinfo=UTC)
        + timedelta(hours=23, minutes=59)
    )
    media = anilist_media(101, "Stored Anime One", 1, 100)

    class MidnightProvider(FakeAniListProvider):
        async def chart(self, sort: str):
            if sort == POPULARITY_SORT:
                clock.value += timedelta(minutes=2)
                raise ProviderError("anilist failed")
            return await super().chart(sort)

    charts = {TRENDING_SORT: [media], POPULARITY_SORT: [media]}
    async with popularity_db() as session:
        await AniListCollector(MidnightProvider(charts), clock).collect(session)

    clock.value = datetime.combine(next_day, datetime.min.time(), tzinfo=UTC) + timedelta(hours=1)
    async with popularity_db() as session:
        await AniListCollector(FakeAniListProvider(charts), clock).collect(session)

    first = (
        await api_client.get("/api/v1/popularity", params={"day": first_day.isoformat()})
    ).json()
    second = (await api_client.get("/api/v1/popularity")).json()
    assert first["selected"]["partial"] is True
    assert second["selected"]["day"] == next_day.isoformat()
    assert second["selected"]["partial"] is False

    clock.value += timedelta(hours=12)
    async with popularity_db() as session:
        await AniListCollector(MidnightProvider(charts), clock).collect(session)
    failed = (await api_client.get("/api/v1/popularity")).json()
    assert failed["selected"]["partial"] is True

    clock.value += timedelta(minutes=10)
    async with popularity_db() as session:
        await AniListCollector(FakeAniListProvider(charts), clock).collect(session)
    recovered = (await api_client.get("/api/v1/popularity")).json()
    assert recovered["selected"]["partial"] is False
    assert recovered["history"][0]["partial"] is True
