from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import MentionSnapshot, MentionTrend, Title
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration


async def _reset_ranking_reads(session) -> None:
    await session.execute(delete(MentionTrend))
    await session.execute(delete(MentionSnapshot))
    await session.execute(delete(Title))
    await session.commit()


def _snapshot(title_id: int, day: date, source: str, value: str) -> MentionSnapshot:
    return MentionSnapshot(
        title_id=title_id,
        snapshot_date=day,
        source=source,
        value=Decimal(value),
    )


@pytest.mark.asyncio
async def test_ranking_reads_return_empty_snapshots_without_invented_rows(
    settings: Settings, api_client: AsyncClient
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset_ranking_reads(session)

    latest = await api_client.get("/api/v1/mentions")
    history = await api_client.get("/api/v1/mentions/history")

    await dispose_engine()

    assert latest.status_code == 200
    assert latest.json()["items"] == []
    assert history.status_code == 200
    assert history.json()["items"] == []


@pytest.mark.asyncio
async def test_ranking_reads_keep_stored_popularity_trending_and_gaps(
    settings: Settings, api_client: AsyncClient
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset_ranking_reads(session)
        titan = Title(
            kind="anime",
            name_en="Attack on Titan",
            name_uk="Attack on Titan",
            external_id="16498",
        )
        firefly = Title(
            kind="anime",
            name_en="Firefly Wedding",
            name_uk="Firefly Wedding",
            external_id="99901",
        )
        steam = Title(
            kind="game",
            name_en="Counter-Strike 2",
            name_uk="Counter-Strike 2",
            external_id="730",
        )
        session.add_all([titan, firefly, steam])
        await session.flush()
        session.add_all(
            [
                _snapshot(titan.id, date(2026, 12, 23), "anilist_popularity", "1093124"),
                _snapshot(titan.id, date(2026, 12, 25), "anilist_popularity", "1093793"),
                _snapshot(titan.id, date(2026, 12, 23), "anilist_trending", "30"),
                _snapshot(titan.id, date(2026, 12, 25), "anilist_trending", "40"),
                _snapshot(firefly.id, date(2026, 12, 25), "anilist_popularity", "2681"),
                _snapshot(firefly.id, date(2026, 12, 25), "anilist_trending", "394"),
                _snapshot(steam.id, date(2026, 12, 25), "steam", "18422"),
            ]
        )
        await session.commit()
        titan_id = titan.id
        firefly_id = firefly.id

    latest = await api_client.get("/api/v1/mentions")
    history = await api_client.get("/api/v1/mentions/history")

    await dispose_engine()

    assert latest.status_code == 200
    latest_items = latest.json()["items"]
    latest_anime = [item for item in latest_items if item["kind"] == "anime"]
    assert {item["snapshot_date"] for item in latest_anime} == {"2026-12-25"}
    popularity = {
        item["title"]: item
        for item in latest_anime
        if item["source"] == "anilist_popularity"
    }
    trending = {
        item["title"]: item for item in latest_anime if item["source"] == "anilist_trending"
    }
    assert Decimal(popularity["Attack on Titan"]["value"]) == Decimal("1093793")
    assert popularity["Firefly Wedding"]["title_id"] == firefly_id
    assert Decimal(trending["Firefly Wedding"]["value"]) == Decimal("394")
    assert popularity["Attack on Titan"]["title_id"] == titan_id
    for item in latest_items:
        assert "year" not in item
        assert "score" not in item
        assert "season_year" not in item
        assert "episode" not in item

    history_items = history.json()["items"]
    titan_popularity_days = {
        item["snapshot_date"]
        for item in history_items
        if item["title_id"] == titan_id and item["source"] == "anilist_popularity"
    }
    firefly_popularity_days = {
        item["snapshot_date"]
        for item in history_items
        if item["title_id"] == firefly_id and item["source"] == "anilist_popularity"
    }
    assert titan_popularity_days == {"2026-12-23", "2026-12-25"}
    assert "2026-12-24" not in titan_popularity_days
    assert firefly_popularity_days == {"2026-12-25"}
    assert all(item["kind"] != "game" or item["source"] == "steam" for item in history_items)


@pytest.mark.asyncio
async def test_latest_mentions_can_be_steam_only_while_anime_history_remains(
    settings: Settings, api_client: AsyncClient
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset_ranking_reads(session)
        titan = Title(
            kind="anime",
            name_en="Attack on Titan",
            name_uk="Attack on Titan",
            external_id="16498",
        )
        steam = Title(
            kind="game",
            name_en="Counter-Strike 2",
            name_uk="Counter-Strike 2",
            external_id="730",
        )
        session.add_all([titan, steam])
        await session.flush()
        session.add_all(
            [
                _snapshot(titan.id, date(2026, 12, 25), "anilist_popularity", "1093793"),
                _snapshot(titan.id, date(2026, 12, 25), "anilist_trending", "40"),
                _snapshot(steam.id, date(2026, 12, 26), "steam", "18422"),
            ]
        )
        await session.commit()
        titan_id = titan.id

    latest = await api_client.get("/api/v1/mentions")
    history = await api_client.get("/api/v1/mentions/history")

    await dispose_engine()

    latest_items = latest.json()["items"]
    assert {item["snapshot_date"] for item in latest_items} == {"2026-12-26"}
    assert all(item["kind"] != "anime" for item in latest_items)
    history_anime = [
        item
        for item in history.json()["items"]
        if item["title_id"] == titan_id and item["source"] == "anilist_popularity"
    ]
    assert {item["snapshot_date"] for item in history_anime} == {"2026-12-25"}
    assert history_anime[0]["value"]

