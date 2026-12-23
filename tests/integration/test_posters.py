from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from tests.unit.fakes import FakeAniListProvider, FakeBytesFetcher, anilist_media
from tests.unit.test_posters import COVER_URL, JPEG_BYTES

from mvs_index.analysis.mentions import latest_mention_payloads
from mvs_index.api.app import create_app
from mvs_index.collection.anilist import POPULARITY_SORT, TRENDING_SORT
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.mentions import AniListCollector
from mvs_index.collection.posters import PosterCollector, PosterLibrary
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import CalendarEvent, MentionSnapshot, MentionTrend, Title, TitleTicker
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

ONE_PIECE = anilist_media(21, "One Piece", 184, 512340, COVER_URL)
TITAN = anilist_media(16498, "Attack on Titan", 97, 801221)


async def _reset_titles(session) -> None:
    await session.execute(delete(MentionTrend))
    await session.execute(delete(MentionSnapshot))
    await session.execute(delete(CalendarEvent))
    await session.execute(delete(TitleTicker))
    await session.execute(delete(Title))
    await session.commit()


@pytest.mark.asyncio
async def test_collector_stores_poster_file_and_database_link(
    settings: Settings, tmp_path: Path
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    library = PosterLibrary(tmp_path)
    collector = AniListCollector(
        FakeAniListProvider(
            {TRENDING_SORT: [ONE_PIECE, TITAN], POPULARITY_SORT: [ONE_PIECE]},
        ),
        FrozenClock(datetime(2026, 12, 23, 8, 0, tzinfo=UTC)),
        PosterCollector(library, FakeBytesFetcher({COVER_URL: JPEG_BYTES})),
    )

    async with factory() as session:
        await _reset_titles(session)
        result = await collector.collect(session)
        titles = {
            title.external_id: title
            for title in (await session.execute(select(Title))).scalars().all()
        }
        payload = await latest_mention_payloads(session, posters=library)

    await dispose_engine()

    assert result == "anilist:4:failed:0"
    assert titles["21"].poster_path == "/posters/21.jpg"
    assert titles["16498"].poster_path is None
    assert (tmp_path / "21.jpg").read_bytes() == JPEG_BYTES
    assert not (tmp_path / "16498.jpg").exists()
    one_piece = next(item for item in payload if item["title"] == "One Piece")
    titan = next(item for item in payload if item["title"] == "Attack on Titan")
    assert one_piece["poster_url"] == "/posters/21.jpg"
    assert titan["poster_url"] is None


@pytest.mark.asyncio
async def test_public_poster_route_serves_stored_file_only(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POSTER_DIR", str(tmp_path))
    settings = Settings()
    library = PosterLibrary(tmp_path)
    library.save("21", JPEG_BYTES)

    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset_titles(session)
        session.add(
            Title(
                kind="anime",
                name_en="One Piece",
                name_uk="One Piece",
                external_id="21",
                poster_path="/posters/21.jpg",
            )
        )
        session.add(
            Title(
                kind="anime",
                name_en="Attack on Titan",
                name_uk="Attack on Titan",
                external_id="16498",
                poster_path="/posters/16498.jpg",
            )
        )
        await session.flush()
        one_piece = await session.scalar(select(Title).where(Title.external_id == "21"))
        titan = await session.scalar(select(Title).where(Title.external_id == "16498"))
        assert one_piece is not None and titan is not None
        session.add(
            MentionSnapshot(
                title_id=one_piece.id,
                snapshot_date=datetime(2026, 12, 23, tzinfo=UTC).date(),
                source="anilist_trending",
                value=184,
            )
        )
        session.add(
            MentionSnapshot(
                title_id=titan.id,
                snapshot_date=datetime(2026, 12, 23, tzinfo=UTC).date(),
                source="anilist_trending",
                value=97,
            )
        )
        await session.commit()

    from httpx import ASGITransport

    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        stored = await client.get("/posters/21.jpg")
        headed = await client.head("/posters/21.jpg")
        missing = await client.get("/posters/16498.jpg")
        traversal = await client.get("/posters/../21.jpg")
        mentions = await client.get("/api/v1/mentions")

    await dispose_engine()

    assert stored.status_code == 200
    assert stored.headers["content-type"].startswith("image/jpeg")
    assert stored.content == JPEG_BYTES
    assert headed.status_code == 200
    assert missing.status_code == 404
    assert traversal.status_code == 404
    items = {item["title"]: item["poster_url"] for item in mentions.json()["items"]}
    assert items["One Piece"] == "/posters/21.jpg"
    assert items["Attack on Titan"] is None
