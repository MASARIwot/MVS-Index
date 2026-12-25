from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import (
    AnimeNewsItem,
    CalendarEvent,
    MentionSnapshot,
    MentionTrend,
    Ticker,
    Title,
    TitleTicker,
)
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration


async def _reset_title_reads(session) -> None:
    await session.execute(delete(MentionTrend))
    await session.execute(delete(MentionSnapshot))
    await session.execute(delete(CalendarEvent))
    await session.execute(delete(TitleTicker))
    await session.execute(delete(AnimeNewsItem))
    await session.execute(delete(Title))
    await session.commit()


@pytest.mark.asyncio
async def test_title_page_returns_stored_facts_only(
    settings: Settings, api_client: AsyncClient
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset_title_reads(session)
        await seed_collection_defaults(session)
        pictured = Title(
            kind="anime",
            name_en="Firefly Wedding",
            name_uk="Firefly Wedding",
            external_id="title-page-1",
            poster_path="/posters/9001.jpg",
        )
        bare = Title(
            kind="anime",
            name_en="Air",
            name_uk="Air",
            external_id="title-page-2",
        )
        session.add_all([pictured, bare])
        await session.flush()
        session.add_all(
            [
                MentionSnapshot(
                    title_id=pictured.id,
                    snapshot_date=date(2026, 12, 20),
                    source="anilist_popularity",
                    value=Decimal("100"),
                ),
                MentionSnapshot(
                    title_id=pictured.id,
                    snapshot_date=date(2026, 12, 24),
                    source="anilist_popularity",
                    value=Decimal("120"),
                ),
                MentionSnapshot(
                    title_id=pictured.id,
                    snapshot_date=date(2026, 12, 24),
                    source="anilist_trending",
                    value=Decimal("40"),
                ),
                CalendarEvent(
                    title_id=pictured.id,
                    event_date=date(2027, 1, 8),
                    kind="premiere",
                    label_en="Firefly Wedding",
                    label_uk="Firefly Wedding",
                    source="test",
                    external_id="title-page-premiere",
                ),
                AnimeNewsItem(
                    url="https://www.animenewsnetwork.com/news/2026-12-24/firefly",
                    headline="Firefly Wedding Anime Gets 2nd Season",
                    source="Anime News Network",
                    published_at=datetime(2026, 12, 24, 8, 0, tzinfo=UTC),
                ),
                AnimeNewsItem(
                    url="https://www.animenewsnetwork.com/news/2026-12-24/air",
                    headline="Air TV Anime announced",
                    source="Anime News Network",
                    published_at=datetime(2026, 12, 24, 9, 0, tzinfo=UTC),
                ),
            ]
        )
        ticker = (
            await session.execute(select(Ticker).where(Ticker.symbol == "7974.T"))
        ).scalar_one()
        session.add(TitleTicker(title_id=pictured.id, ticker_id=ticker.id))
        await session.commit()
        pictured_id = pictured.id
        bare_id = bare.id
        ticker_name_en = ticker.name_en
        ticker_name_uk = ticker.name_uk

    pictured_page = await api_client.get(f"/api/v1/titles/{pictured_id}")
    bare_page = await api_client.get(f"/api/v1/titles/{bare_id}")
    missing = await api_client.get("/api/v1/titles/999999")
    mentions = await api_client.get("/api/v1/mentions")
    history = await api_client.get("/api/v1/mentions/history")

    await dispose_engine()

    assert pictured_page.status_code == 200
    body = pictured_page.json()
    assert body["id"] == pictured_id
    assert body["name_en"] == "Firefly Wedding"
    assert body["poster_url"] is None
    assert body["popularity"] == "120.0000"
    assert body["trending"] == "40.0000"
    assert body["snapshot_date"] == "2026-12-24"
    assert [item["snapshot_date"] for item in body["history"]] == [
        "2026-12-20",
        "2026-12-24",
        "2026-12-24",
    ]
    assert body["calendar"][0]["title_id"] == pictured_id
    assert body["calendar"][0]["event_date"] == "2027-01-08"
    assert [item["headline"] for item in body["headlines"]] == [
        "Firefly Wedding Anime Gets 2nd Season"
    ]
    assert body["companies"] == [
        {"symbol": "7974.T", "name_en": ticker_name_en, "name_uk": ticker_name_uk}
    ]
    assert "synopsis" not in body
    assert "studio" not in body

    assert bare_page.status_code == 200
    empty = bare_page.json()
    assert empty["poster_url"] is None
    assert empty["popularity"] is None
    assert empty["trending"] is None
    assert empty["history"] == []
    assert empty["calendar"] == []
    assert empty["headlines"] == []
    assert empty["companies"] == []

    assert missing.status_code == 404
    assert mentions.status_code == 200
    assert {item["title_id"] for item in mentions.json()["items"]} == {pictured_id}
    assert {item["title_id"] for item in history.json()["items"]} == {pictured_id}
