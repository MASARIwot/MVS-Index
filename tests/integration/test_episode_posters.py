from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, select
from tests.unit.fakes import FakeBytesFetcher
from tests.unit.test_anilist_episodes import Poster, episode_row, page
from tests.unit.test_posters import COVER_URL, JPEG_BYTES

from mvs_index.collection.anilist_episodes import AniListEpisodeProvider
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.episodes import EpisodeCollector
from mvs_index.collection.factory import live_collectors
from mvs_index.collection.posters import PosterCollector, PosterLibrary
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import EpisodeAiring, ServiceStatus, Title

pytestmark = pytest.mark.integration

IDS = list(range(987654301, 987654309))
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
async def poster_db(api_client):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            await session.execute(delete(EpisodeAiring))
            await session.execute(
                delete(ServiceStatus).where(
                    ServiceStatus.name.in_(
                        ("episode_airings", "episode_airings_success", "episode_posters")
                    )
                )
            )
            await session.execute(
                delete(Title).where(
                    Title.kind == "anime",
                    Title.external_id.in_([str(media_id) for media_id in IDS]),
                )
            )
            await session.commit()

    await reset()
    yield factory
    await reset()


def cover(media_id: int) -> str:
    return f"https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx{media_id}.jpg"


def schedule(now: datetime, media_ids: list[int], covers: dict[int, object]) -> str:
    rows = []
    for index, media_id in enumerate(media_ids, start=1):
        row = episode_row(index, episode=index, media_id=media_id)
        row["airingAt"] = int((now + timedelta(hours=2)).timestamp())
        row["media"]["coverImage"] = covers.get(media_id)
        rows.append(row)
    return page(rows)


async def run(factory, now, payload, posters=None, interval=0):
    async with factory() as session:
        return await EpisodeCollector(
            AniListEpisodeProvider(Poster([payload])),
            FrozenClock(now),
            interval_seconds=interval,
            posters=posters,
        ).collect(session)


async def title_posters(factory) -> dict[int, str | None]:
    async with factory() as session:
        titles = (
            await session.execute(
                select(Title).where(
                    Title.kind == "anime",
                    Title.external_id.in_([str(media_id) for media_id in IDS]),
                )
            )
        ).scalars()
        return {int(title.external_id): title.poster_path for title in titles}


async def test_episode_collection_prefers_stored_posters_and_downloads_missing_covers(
    poster_db, api_client, settings
):
    now = datetime.now(UTC).replace(microsecond=0)
    stored, disk, new, absent, default, failed, unsafe, stale = IDS
    library = PosterLibrary(Path(settings.poster_dir))
    try:
        library.save(str(stored), PNG_BYTES)
        library.save(str(stored), JPEG_BYTES)
        library.save(str(disk), PNG_BYTES)
        async with poster_db() as session:
            session.add_all(
                [
                    Title(
                        kind="anime",
                        name_en="Stored",
                        name_uk="Stored",
                        external_id=str(stored),
                        poster_path=f"/posters/{stored}.png",
                    ),
                    Title(
                        kind="anime",
                        name_en="Stale",
                        name_uk="Stale",
                        external_id=str(stale),
                        poster_path=f"/posters/{stale}.webp",
                    ),
                ]
            )
            await session.commit()

        covers = {media_id: {"extraLarge": cover(media_id)} for media_id in IDS}
        covers[absent] = {"extraLarge": None, "large": None, "medium": None}
        covers[default] = {
            "extraLarge": "https://s4.anilist.co/file/anilistcdn/media/anime/cover/medium/default.jpg",
            "large": "https://s4.anilist.co/file/anilistcdn/media/anime/cover/medium/default.jpg",
        }
        covers[unsafe] = {"large": "https://example.com/cover.jpg"}
        fetcher = FakeBytesFetcher(
            {cover(media_id): JPEG_BYTES for media_id in IDS if media_id != failed}
        )
        posters = PosterCollector(library, fetcher)
        payload = schedule(now, [*IDS, new], covers)

        # The previous collector stored titles and episodes without requesting covers.
        assert await run(poster_db, now, payload, interval=3600) == "episode_airings:9:failed:0"
        response = await api_client.get("/api/v1/episodes")
        before = {item["media_id"]: item["poster_url"] for item in response.json()["items"]}
        assert before[stored] == f"/posters/{stored}.png"
        assert before[disk] == f"/posters/{disk}.png"
        assert before[new] is None

        # Enabling poster collection backfills immediately, even within the hourly interval.
        later = now + timedelta(minutes=1)
        assert (
            await run(poster_db, later, payload, posters, interval=3600)
            == "episode_airings:9:failed:0"
        )
        expected = {
            stored: f"/posters/{stored}.png",
            disk: f"/posters/{disk}.png",
            new: f"/posters/{new}.jpg",
            absent: None,
            default: None,
            failed: None,
            unsafe: None,
            stale: f"/posters/{stale}.jpg",
        }
        assert await title_posters(poster_db) == expected
        assert sorted(fetcher.urls) == sorted([cover(new), cover(failed), cover(stale)])
        assert (library.root / f"{new}.jpg").read_bytes() == JPEG_BYTES
        assert (library.root / f"{stored}.png").read_bytes() == PNG_BYTES

        response = await api_client.get("/api/v1/episodes")
        items = response.json()["items"]
        assert len(items) == 9
        assert {item["media_id"]: item["poster_url"] for item in items} == expected
        assert (await api_client.get(f"/posters/{new}.jpg")).content == JPEG_BYTES
        title_id = next(item["title_id"] for item in items if item["media_id"] == new)
        assert (await api_client.get(f"/api/v1/titles/{title_id}")).json()[
            "poster_url"
        ] == f"/posters/{new}.jpg"

        assert (
            await run(poster_db, later + timedelta(minutes=1), payload, posters, interval=3600)
            == "episode_airings:skipped"
        )

        # A later collection retries only missing covers and preserves stored posters.
        fetcher.urls.clear()
        fetcher.bodies[cover(failed)] = JPEG_BYTES
        assert (
            await run(poster_db, later + timedelta(hours=1), payload, posters, interval=3600)
            == "episode_airings:9:failed:0"
        )
        assert fetcher.urls == [cover(failed)]
        expected[failed] = f"/posters/{failed}.jpg"
        assert await title_posters(poster_db) == expected
    finally:
        for path in library.root.glob("*"):
            if path.name.split(".")[0] in {str(media_id) for media_id in IDS}:
                path.unlink()


async def test_poster_storage_error_keeps_collected_schedule(
    poster_db, api_client, tmp_path, monkeypatch
):
    now = datetime.now(UTC).replace(microsecond=0)
    first, second = IDS[:2]
    library = PosterLibrary(tmp_path)
    original_save = library.save

    def save(external_id, data):
        if external_id == str(first):
            raise OSError("disk unavailable")
        return original_save(external_id, data)

    monkeypatch.setattr(library, "save", save)
    fetcher = FakeBytesFetcher({COVER_URL: JPEG_BYTES})
    payload = schedule(
        now, [first, second], {media_id: {"large": COVER_URL} for media_id in (first, second)}
    )
    result = await run(poster_db, now, payload, PosterCollector(library, fetcher))
    assert result == "episode_airings:2:failed:0"
    response = (await api_client.get("/api/v1/episodes")).json()
    assert response["refresh_failed"] is False
    assert {item["media_id"] for item in response["items"]} == {first, second}
    assert await title_posters(poster_db) == {
        first: None,
        second: f"/posters/{second}.jpg",
    }


def test_live_episode_collector_uses_shared_poster_storage(settings):
    collector = next(item for item in live_collectors(settings) if item.name == "episode_airings")
    assert isinstance(collector, EpisodeCollector)
    assert isinstance(collector._posters, PosterCollector)
    assert collector._posters._library.root == Path(settings.poster_dir)
