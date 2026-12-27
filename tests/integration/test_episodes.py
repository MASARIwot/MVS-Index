from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select
from tests.unit.test_anilist_episodes import Poster, episode_row, page

from mvs_index.collection.anilist_episodes import AniListEpisodeProvider
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.episodes import EpisodeCollector
from mvs_index.collection.errors import ProviderError
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import CalendarEvent, EpisodeAiring, ServiceStatus, Title

pytestmark = pytest.mark.integration


class MutableClock:
    def __init__(self, now):
        self.now_value = now

    def now(self):
        return self.now_value


@pytest.fixture
async def episode_db(api_client):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            await session.execute(delete(EpisodeAiring))
            await session.execute(
                delete(ServiceStatus).where(
                    ServiceStatus.name.in_(("episode_airings", "episode_airings_success"))
                )
            )
            await session.execute(
                delete(CalendarEvent).where(CalendarEvent.external_id == "episode-test")
            )
            await session.execute(
                delete(Title).where(Title.kind == "anime", Title.external_id == "987654321")
            )
            await session.commit()

    await reset()
    yield factory
    await reset()


def rows_for(now, specs):
    rows = []
    for anilist_id, episode, hours in specs:
        row = episode_row(anilist_id, episode=episode, media_id=987654321)
        row["airingAt"] = int((now + timedelta(hours=hours)).timestamp())
        rows.append(row)
    return rows


async def collect(factory, now, *responses, interval=0):
    poster = Poster(responses)
    async with factory() as session:
        result = await EpisodeCollector(
            AniListEpisodeProvider(poster), FrozenClock(now), interval_seconds=interval
        ).collect(session)
    return result, poster


async def stored(factory):
    async with factory() as session:
        return list(
            (
                await session.execute(select(EpisodeAiring).order_by(EpisodeAiring.anilist_id))
            ).scalars()
        )


async def test_episode_collection_updates_and_removes_rows(episode_db):
    now = datetime.now(UTC).replace(microsecond=0)
    async with episode_db() as session:
        session.add(
            CalendarEvent(
                event_date=now.date(),
                kind="premiere",
                label_en="Existing premiere",
                label_uk="Existing premiere",
                source="test",
                external_id="episode-test",
            )
        )
        await session.commit()

    initial = rows_for(now, [(1, 1, 1), (2, 2, 1), (3, 3, 3)])
    result, _ = await collect(episode_db, now, page(initial))
    assert result == "episode_airings:3:failed:0"
    before = await stored(episode_db)
    assert [row.episode for row in before] == [1, 2, 3]
    assert before[0].airing_at == before[1].airing_at
    assert len({row.title_id for row in before}) == 1

    later = now + timedelta(hours=2)
    changed = rows_for(now, [(2, 4, 5), (4, 5, 6)])
    result, _ = await collect(episode_db, later, page(changed))
    assert result == "episode_airings:2:failed:0"
    after = await stored(episode_db)
    assert [(row.anilist_id, row.episode) for row in after] == [(2, 4), (4, 5)]
    assert after[0].id == before[1].id
    assert after[0].airing_at == now + timedelta(hours=5)
    assert after[0].collected_at == later

    result, _ = await collect(episode_db, later, page([]))
    assert result == "episode_airings:0:failed:0"
    assert await stored(episode_db) == []
    async with episode_db() as session:
        existing = await session.scalar(
            select(CalendarEvent).where(CalendarEvent.external_id == "episode-test")
        )
        assert existing is not None
        assert existing.label_en == "Existing premiere"


async def test_partial_failure_preserves_schedule_and_retries(episode_db, api_client):
    now = datetime.now(UTC).replace(microsecond=0)
    await collect(episode_db, now, page(rows_for(now, [(1, 1, 3)])))

    failed_at = now + timedelta(hours=1)
    result, _ = await collect(
        episode_db,
        failed_at,
        page(rows_for(now, [(2, 2, 4)]), True),
        ProviderError("unavailable"),
        interval=3600,
    )
    assert result == "episode_airings:0:failed:1"
    assert [row.anilist_id for row in await stored(episode_db)] == [1]

    response = await api_client.get("/api/v1/episodes")
    assert response.status_code == 200
    payload = response.json()
    assert payload["refresh_failed"] is True
    assert datetime.fromisoformat(payload["collected_at"]) == now

    result, poster = await collect(episode_db, failed_at + timedelta(minutes=1), interval=3600)
    assert result == "episode_airings:skipped"
    assert poster.calls == []

    result, _ = await collect(
        episode_db,
        failed_at + timedelta(minutes=5),
        page(rows_for(now, [(1, 1, 3)])),
        interval=3600,
    )
    assert result == "episode_airings:1:failed:0"
    result, poster = await collect(episode_db, failed_at + timedelta(minutes=30), interval=3600)
    assert result == "episode_airings:skipped"
    assert poster.calls == []
    response = await api_client.get("/api/v1/episodes")
    assert response.json()["refresh_failed"] is False


async def test_public_api_reads_only_upcoming_stored_episodes(episode_db, api_client, settings):
    from pathlib import Path

    empty = await api_client.get("/api/v1/episodes")
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["collected_at"] is None

    now = datetime.now(UTC).replace(microsecond=0)
    await collect(
        episode_db,
        now,
        page(rows_for(now, [(2, 2, 3), (1, 1, 3), (3, 3, 24 * 8)])),
    )
    async with episode_db() as session:
        title = await session.scalar(
            select(Title).where(Title.kind == "anime", Title.external_id == "987654321")
        )
        title.poster_path = "/posters/987654321.jpg"
        session.add(
            EpisodeAiring(
                anilist_id=9,
                media_id=987654321,
                title_id=title.id,
                label_en="Past",
                label_uk="Past",
                episode=1,
                airing_at=now - timedelta(hours=1),
                collected_at=now,
            )
        )
        await session.commit()

    response = await api_client.get("/api/v1/episodes")
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["anilist_id"] for item in items] == [1, 2]
    assert items[0]["poster_url"] is None
    assert items[0]["title_uk"] == "Spirit Circle"
    assert datetime.fromisoformat(items[0]["airing_at"]) == now + timedelta(hours=3)
    assert set(items[0]) == {
        "id",
        "source",
        "source_name",
        "source_url",
        "anilist_id",
        "media_id",
        "title_id",
        "title_en",
        "title_uk",
        "episode",
        "airing_at",
        "collected_at",
        "poster_url",
    }

    poster = Path(settings.poster_dir) / "987654321.jpg"
    poster.parent.mkdir(parents=True, exist_ok=True)
    poster.write_bytes(b"stored poster")
    try:
        response = await api_client.get("/api/v1/episodes")
        assert all(
            item["poster_url"] == "/posters/987654321.jpg" for item in response.json()["items"]
        )
    finally:
        poster.unlink()
