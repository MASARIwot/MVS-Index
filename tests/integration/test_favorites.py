import os

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.companies.draft import StudioDraft, TitleDraft
from mvs_index.companies.store import CompanyStore
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import (
    CalendarEvent,
    MentionSnapshot,
    MentionTrend,
    Studio,
    StudioTicker,
    Title,
    TitleTicker,
)
from mvs_index.favorites.lookup import FavoriteLookup
from mvs_index.favorites.selection import FavoriteSelection
from mvs_index.favorites.store import FavoriteCatalogStore

pytestmark = pytest.mark.integration

TEST_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "test-admin-password")


async def _csrf(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.get("/api/v1/admin/csrf", headers=headers)
    assert response.status_code == 200
    return response.json()["csrf_token"]


async def _sign_in(client: AsyncClient, headers: dict[str, str]) -> str:
    token = await _csrf(client, headers)
    login = await client.post(
        "/api/v1/admin/login",
        headers={**headers, "X-CSRF-Token": token},
        json={"password": TEST_ADMIN_PASSWORD},
    )
    assert login.status_code == 200
    return token


async def _reset_favorites(session) -> None:
    await session.execute(delete(StudioTicker))
    await session.execute(delete(TitleTicker))
    await session.execute(delete(CalendarEvent))
    await session.execute(delete(MentionTrend))
    await session.execute(delete(MentionSnapshot))
    await session.execute(delete(Studio))
    await session.execute(delete(Title))
    await session.commit()
    await seed_collection_defaults(session)


@pytest.mark.asyncio
async def test_empty_catalog_returns_no_studios_or_games(api_client: AsyncClient) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_favorites(session)

    response = await api_client.get("/api/v1/favorites")
    assert response.status_code == 200
    body = response.json()
    assert "as_of" in body
    assert body["studios"] == []
    assert body["games"] == []


@pytest.mark.asyncio
async def test_unmapped_stored_rows_are_listed_without_invented_companies(
    settings,
) -> None:
    from mvs_index.db.engine import dispose_engine, init_engine

    init_engine(settings)
    factory = get_session_factory()
    companies = CompanyStore()
    catalog_store = FavoriteCatalogStore()
    async with factory() as session:
        await _reset_favorites(session)
        studio = await companies.create_studio(
            session,
            StudioDraft.from_fields(name_en="Stored Studio", name_uk="Збережена студія"),
        )
        game = await companies.create_title(
            session,
            TitleDraft.from_fields(
                kind="game",
                name_en="Stored Game",
                name_uk="Збережена гра",
                external_id="favorite-game-1",
            ),
        )
        await companies.create_title(
            session,
            TitleDraft.from_fields(
                kind="anime",
                name_en="Stored Anime",
                external_id="favorite-anime-1",
            ),
        )
        await session.commit()
        catalog = await catalog_store.load(session)
        companies_for_marks = FavoriteLookup().companies_for(
            catalog,
            FavoriteSelection.from_ids(studio_ids=[studio.id], game_ids=[game.id]),
        )
    await dispose_engine()

    assert [item.name_en for item in catalog.studios] == ["Stored Studio"]
    assert [item.name_en for item in catalog.games] == ["Stored Game"]
    assert catalog.studios[0].companies == ()
    assert catalog.games[0].companies == ()
    assert companies_for_marks == ()


@pytest.mark.asyncio
async def test_public_catalog_shows_mapped_companies_and_hides_anime(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_favorites(session)

    token = await _sign_in(api_client, admin_headers)
    headers = {**admin_headers, "X-CSRF-Token": token}
    studio = await api_client.post(
        "/api/v1/admin/studios",
        headers=headers,
        json={"name_en": "Favorite Studio", "name_uk": "Улюблена студія"},
    )
    game = await api_client.post(
        "/api/v1/admin/titles",
        headers=headers,
        json={
            "kind": "game",
            "name_en": "Favorite Game",
            "name_uk": "Улюблена гра",
            "external_id": "favorite-game-2",
        },
    )
    anime = await api_client.post(
        "/api/v1/admin/titles",
        headers=headers,
        json={
            "kind": "anime",
            "name_en": "Favorite Anime",
            "external_id": "favorite-anime-2",
        },
    )
    assert studio.status_code == 200
    assert game.status_code == 200
    assert anime.status_code == 200
    studio_id = studio.json()["id"]
    game_id = game.json()["id"]

    listed = await api_client.get("/api/v1/favorites")
    assert listed.status_code == 200
    body = listed.json()
    assert [item["name_en"] for item in body["studios"]] == ["Favorite Studio"]
    assert [item["name_en"] for item in body["games"]] == ["Favorite Game"]
    assert body["studios"][0]["companies"] == []
    assert body["games"][0]["companies"] == []
    assert all(item["name_en"] != "Favorite Anime" for item in body["games"])

    mapped_studio = await api_client.post(
        "/api/v1/admin/studio-tickers",
        headers=headers,
        json={"studio_id": studio_id, "symbol": "7974.T"},
    )
    mapped_game = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": game_id, "symbol": "6758.T"},
    )
    mapped_anime = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": anime.json()["id"], "symbol": "NFLX"},
    )
    assert mapped_studio.status_code == 200
    assert mapped_game.status_code == 200
    assert mapped_anime.status_code == 200

    catalog = (await api_client.get("/api/v1/favorites")).json()
    assert catalog["studios"][0]["id"] == studio_id
    assert catalog["studios"][0]["companies"][0]["symbol"] == "7974.T"
    assert catalog["games"][0]["id"] == game_id
    assert catalog["games"][0]["companies"][0]["symbol"] == "6758.T"
    assert [item["name_en"] for item in catalog["games"]] == ["Favorite Game"]

    stored = await api_client.post("/api/v1/favorites", json={"studios": [studio_id]})
    assert stored.status_code == 405


@pytest.mark.asyncio
async def test_favorites_catalog_needs_no_login(api_client: AsyncClient) -> None:
    public = await api_client.get("/api/v1/favorites")
    assert public.status_code == 200
    hidden_admin = await api_client.get("/api/v1/admin/companies")
    assert hidden_admin.status_code == 404
