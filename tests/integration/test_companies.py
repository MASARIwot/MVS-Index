import os

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.companies.draft import StudioDraft, StudioLinkDraft, TitleDraft, TitleLinkDraft
from mvs_index.companies.store import CompanyStore
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import Studio, StudioTicker, Title, TitleTicker
from mvs_index.settings import Settings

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


async def _reset_companies(session) -> None:
    await session.execute(delete(StudioTicker))
    await session.execute(delete(TitleTicker))
    await session.execute(delete(Studio))
    await session.execute(
        delete(Title).where(
            Title.external_id.in_(
                ("company-game-1", "company-anime-1", "company-existing-1")
            )
        )
    )
    await session.commit()
    await seed_collection_defaults(session)


@pytest.mark.asyncio
async def test_unmapped_ticker_returns_an_empty_card(api_client: AsyncClient) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_companies(session)

    listed = await api_client.get("/api/v1/companies")
    assert listed.status_code == 200
    body = listed.json()
    assert "as_of" in body
    nintendo = next(item for item in body["items"] if item["symbol"] == "7974.T")
    assert nintendo["titles"] == []
    assert nintendo["studios"] == []

    card = await api_client.get("/api/v1/companies/7974.T")
    assert card.status_code == 200
    assert card.json()["titles"] == []
    assert card.json()["studios"] == []
    missing = await api_client.get("/api/v1/companies/NOPE")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_store_maps_title_and_studio_without_inventing_other_cards(
    settings: Settings,
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    store = CompanyStore()
    async with factory() as session:
        await _reset_companies(session)
        title = await store.create_title(
            session,
            TitleDraft.from_fields(
                kind="game",
                name_en="Example Game",
                name_uk="Приклад гри",
                external_id="company-game-1",
            ),
        )
        studio = await store.create_studio(
            session,
            StudioDraft.from_fields(name_en="Example Studio", name_uk="Приклад студії"),
        )
        await store.map_title(
            session,
            TitleLinkDraft.from_fields(title_id=title.id, symbol="7974.T"),
        )
        await store.map_studio(
            session,
            StudioLinkDraft.from_fields(studio_id=studio.id, symbol="7974.T"),
        )
        await session.commit()
        mapped = await store.get_card(session, "7974.T")
        empty = await store.get_card(session, "NFLX")
        title_row = await session.scalar(
            select(TitleTicker).where(TitleTicker.title_id == title.id)
        )
        studio_row = await session.scalar(
            select(StudioTicker).where(StudioTicker.studio_id == studio.id)
        )
    await dispose_engine()

    assert title_row is not None
    assert studio_row is not None
    assert mapped.titles[0].name_en == "Example Game"
    assert mapped.studios[0].name_en == "Example Studio"
    assert empty.titles == ()
    assert empty.studios == ()


@pytest.mark.asyncio
async def test_admin_maps_then_public_reads(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_companies(session)

    token = await _sign_in(api_client, admin_headers)
    headers = {**admin_headers, "X-CSRF-Token": token}
    created_title = await api_client.post(
        "/api/v1/admin/titles",
        headers=headers,
        json={
            "kind": "anime",
            "name_en": "Mapped Anime",
            "name_uk": "Прив'язане аніме",
            "external_id": "company-anime-1",
        },
    )
    assert created_title.status_code == 200
    title_id = created_title.json()["id"]
    created_studio = await api_client.post(
        "/api/v1/admin/studios",
        headers=headers,
        json={"name_en": "Mapped Studio", "name_uk": "Прив'язана студія"},
    )
    assert created_studio.status_code == 200
    studio_id = created_studio.json()["id"]

    mapped_title = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": title_id, "symbol": "6758.T"},
    )
    mapped_studio = await api_client.post(
        "/api/v1/admin/studio-tickers",
        headers=headers,
        json={"studio_id": studio_id, "symbol": "6758.T"},
    )
    assert mapped_title.status_code == 200
    assert mapped_studio.status_code == 200

    public = await api_client.get("/api/v1/companies/6758.T")
    assert public.status_code == 200
    card = public.json()
    assert card["symbol"] == "6758.T"
    assert card["titles"][0]["name_en"] == "Mapped Anime"
    assert card["studios"][0]["name_en"] == "Mapped Studio"

    unmapped = await api_client.get("/api/v1/companies/DIS")
    assert unmapped.status_code == 200
    assert unmapped.json()["titles"] == []
    assert unmapped.json()["studios"] == []

    listed = await api_client.get("/api/v1/admin/companies", headers=admin_headers)
    assert listed.status_code == 200
    assert listed.json()["title_links"][0]["symbol"] == "6758.T"
    assert listed.json()["studio_links"][0]["studio_id"] == studio_id

    unmap_title = await api_client.delete(
        f"/api/v1/admin/title-tickers/{mapped_title.json()['id']}",
        headers=headers,
    )
    unmap_studio = await api_client.delete(
        f"/api/v1/admin/studio-tickers/{mapped_studio.json()['id']}",
        headers=headers,
    )
    assert unmap_title.status_code == 200
    assert unmap_studio.status_code == 200
    cleared = await api_client.get("/api/v1/companies/6758.T")
    assert cleared.json()["titles"] == []
    assert cleared.json()["studios"] == []


@pytest.mark.asyncio
async def test_admin_company_writes_need_session_csrf_and_gateway(
    api_client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    hidden = await api_client.get("/api/v1/admin/companies")
    assert hidden.status_code == 404
    public_write = await api_client.post(
        "/api/v1/admin/title-tickers",
        json={"title_id": 1, "symbol": "7974.T"},
    )
    assert public_write.status_code == 404

    token = await _csrf(api_client, admin_headers)
    unsigned = await api_client.post(
        "/api/v1/admin/studios",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"name_en": "Needs a session"},
    )
    assert unsigned.status_code == 401

    await _sign_in(api_client, admin_headers)
    missing_csrf = await api_client.post(
        "/api/v1/admin/titles",
        headers=admin_headers,
        json={"kind": "anime", "name_en": "Needs CSRF"},
    )
    assert missing_csrf.status_code == 403


@pytest.mark.asyncio
async def test_unknown_or_duplicate_mapping_is_rejected(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_companies(session)
        title = Title(
            kind="anime",
            name_en="Existing Anime",
            name_uk="Existing Anime",
            external_id="company-existing-1",
        )
        session.add(title)
        await session.commit()
        await session.refresh(title)
        title_id = title.id

    token = await _sign_in(api_client, admin_headers)
    headers = {**admin_headers, "X-CSRF-Token": token}
    unknown_ticker = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": title_id, "symbol": "NOPE"},
    )
    unknown_title = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": 999999, "symbol": "7974.T"},
    )
    unknown_studio = await api_client.post(
        "/api/v1/admin/studio-tickers",
        headers=headers,
        json={"studio_id": 999999, "symbol": "7974.T"},
    )
    assert unknown_ticker.status_code == 400
    assert unknown_title.status_code == 400
    assert unknown_studio.status_code == 400

    first = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": title_id, "symbol": "7974.T"},
    )
    duplicate = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": title_id, "symbol": "7974.T"},
    )
    assert first.status_code == 200
    assert duplicate.status_code == 400

    public = await api_client.get("/api/v1/companies/7974.T")
    assert [item["name_en"] for item in public.json()["titles"]] == ["Existing Anime"]
    other = await api_client.get("/api/v1/companies/NFLX")
    assert other.json()["titles"] == []
