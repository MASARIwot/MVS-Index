from datetime import timedelta

import pytest
from sqlalchemy import delete, select
from tests.integration import test_title_details
from tests.integration.test_companies import _csrf, _sign_in
from tests.integration.test_title_details import details

from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.models import (
    AdminAuditLog,
    AniListStudioTicker,
    StudioTicker,
    Title,
    TitleDetails,
    TitleTicker,
)

pytestmark = pytest.mark.integration
ADMIN = "/api/v1/admin/anilist-studio-tickers"
h = test_title_details.h


def edge(studio_id: int, name: str, *, main: bool = False):
    return {
        "isMain": main,
        "node": {"id": studio_id, "name": name, "isAnimationStudio": main},
    }


@pytest.fixture
async def catalog(h):
    async def reset():
        async with h.factory() as session:
            await session.execute(delete(AniListStudioTicker))
            await session.commit()

    await reset()
    async with h.factory() as session:
        await seed_collection_defaults(session)
    ids = [await h.add(media_id) for media_id in (100, 101, 102, 103)]
    h.overrides[100] = details(100) | {
        "studios": {
            "edges": [
                edge(11, "MADHOUSE", main=True),
                edge(20, "KADOKAWA"),
                edge(20, "KADOKAWA"),
                edge(30, "Aniplex"),
            ]
        }
    }
    h.overrides[101] = details(101) | {
        "studios": {
            "edges": [
                edge(20, "KADOKAWA"),
                edge(30, "Aniplex"),
            ]
        }
    }
    h.overrides[102] = details(102) | {"studios": {"edges": [edge(21, "KADOKAWA")]}}
    h.overrides[103] = details(103)
    assert await h.run() == "anilist_details:4:failed:0"
    yield ids
    await reset()


async def admin_write_headers(api_client, admin_headers):
    token = await _sign_in(api_client, admin_headers)
    return {**admin_headers, "X-CSRF-Token": token}


async def test_stored_studio_pages_group_by_id_without_external_requests(
    h, catalog, api_client
) -> None:
    first, second, same_name, other = catalog
    payload = (await api_client.get(f"/api/v1/titles/{first}")).json()["details"]
    assert payload["studios"] == [{"anilist_id": 11, "name": "MADHOUSE"}]
    assert payload["other_studios"] == [
        {"anilist_id": 20, "name": "KADOKAWA"},
        {"anilist_id": 30, "name": "Aniplex"},
    ]

    studio = await api_client.get("/api/v1/studios/20")
    assert studio.status_code == 200
    assert studio.json()["name"] == "KADOKAWA"
    assert [title["id"] for title in studio.json()["titles"]] == [first, second]

    different = (await api_client.get("/api/v1/studios/21")).json()
    assert [title["id"] for title in different["titles"]] == [same_name]
    main = (await api_client.get("/api/v1/studios/11")).json()
    assert [title["id"] for title in main["titles"]] == [first, other]
    assert all(title["is_main"] for title in main["titles"])

    assert (await api_client.get("/api/v1/studios/999")).status_code == 404
    assert (await api_client.get("/api/v1/studios/0")).status_code == 422
    assert (await api_client.get("/api/v1/studios/2147483648")).status_code == 422

    async with h.factory() as session:
        title = await session.get(Title, second)
        title.external_id = "9999"
        await session.commit()
    studio = (await api_client.get("/api/v1/studios/20")).json()
    assert [title["id"] for title in studio["titles"]] == [first]
    assert len(h.requests) == 1


async def test_admin_confirmation_links_titles_and_preserves_manual_mappings(
    h, catalog, api_client, admin_headers
) -> None:
    first, second, same_name, _ = catalog
    headers = await admin_write_headers(api_client, admin_headers)

    overview = await api_client.get(ADMIN, headers=admin_headers)
    assert overview.status_code == 200
    suggestions = overview.json()["suggestions"]
    assert {(item["anilist_studio_id"], item["symbol"]) for item in suggestions} == {
        (20, "9468.T"),
        (21, "9468.T"),
        (30, "6758.T"),
    }
    assert overview.json()["confirmed"] == []
    assert (await api_client.get("/api/v1/companies/9468.T")).json()["titles"] == []
    assert (await api_client.get(f"/api/v1/titles/{first}")).json()["companies"] == []

    manual = await api_client.post(
        "/api/v1/admin/title-tickers",
        headers=headers,
        json={"title_id": first, "symbol": "9468.T"},
    )
    assert manual.status_code == 200

    body = {"anilist_studio_id": 20, "symbol": "9468.T", "confirmed": True}
    confirmed = await api_client.post(ADMIN, headers=headers, json=body)
    assert confirmed.status_code == 200
    mapping_id = confirmed.json()["id"]
    assert (await api_client.post(ADMIN, headers=headers, json=body)).status_code == 400

    company = (await api_client.get("/api/v1/companies/9468.T")).json()
    assert [title["id"] for title in company["titles"]] == [first, second]
    assert same_name not in [title["id"] for title in company["titles"]]
    listed = (await api_client.get("/api/v1/companies")).json()["items"]
    assert (
        next(item for item in listed if item["symbol"] == "9468.T")["titles"] == company["titles"]
    )
    for title_id in (first, second):
        companies = (await api_client.get(f"/api/v1/titles/{title_id}")).json()["companies"]
        assert [item["symbol"] for item in companies] == ["9468.T"]

    overview = (await api_client.get(ADMIN, headers=admin_headers)).json()
    assert 20 not in {item["anilist_studio_id"] for item in overview["suggestions"]}
    assert overview["confirmed"][0]["title_count"] == 2

    # A main animation studio can also be mapped by an explicit admin decision.
    main = await api_client.post(
        ADMIN,
        headers=headers,
        json={"anilist_studio_id": 11, "symbol": "9468.T", "confirmed": True},
    )
    assert main.status_code == 200
    company = (await api_client.get("/api/v1/companies/9468.T")).json()
    assert [title["id"] for title in company["titles"]] == [first, second, catalog[3]]
    assert (
        await api_client.delete(f"{ADMIN}/{main.json()['id']}", headers=headers)
    ).status_code == 200

    # Daily refresh updates derived titles without changing admin decisions.
    later = await h.add(104)
    h.overrides[104] = details(104) | {"studios": {"edges": [edge(20, "KADOKAWA")]}}
    assert await h.run() == "anilist_details:1:failed:0"
    company = (await api_client.get("/api/v1/companies/9468.T")).json()
    assert [title["id"] for title in company["titles"]] == [first, second, later]

    removed = await api_client.delete(f"{ADMIN}/{mapping_id}", headers=headers)
    assert removed.status_code == 200
    assert (await api_client.delete(f"{ADMIN}/{mapping_id}", headers=headers)).status_code == 404
    company = (await api_client.get("/api/v1/companies/9468.T")).json()
    assert [title["id"] for title in company["titles"]] == [first]

    async with h.factory() as session:
        manual_links = (await session.execute(select(TitleTicker))).scalars().all()
        assert [link.title_id for link in manual_links] == [first]
        assert (await session.execute(select(StudioTicker))).scalars().all() == []
        actions = (await session.execute(select(AdminAuditLog.action))).scalars().all()
        assert "anilist_studio_map" in actions
        assert "anilist_studio_unmap" in actions


async def test_mapping_endpoints_require_admin_and_explicit_confirmation(
    h, catalog, api_client, admin_headers
) -> None:
    body = {"anilist_studio_id": 30, "symbol": "6758.T", "confirmed": True}
    assert (await api_client.get(ADMIN)).status_code == 404
    assert (await api_client.post(ADMIN, json=body)).status_code == 404
    assert (await api_client.delete(f"{ADMIN}/1")).status_code == 404

    token = await _csrf(api_client, admin_headers)
    assert (await api_client.get(ADMIN, headers=admin_headers)).status_code == 401
    assert (
        await api_client.post(ADMIN, headers={**admin_headers, "X-CSRF-Token": token}, json=body)
    ).status_code == 401

    headers = await admin_write_headers(api_client, admin_headers)
    assert (await api_client.post(ADMIN, headers=admin_headers, json=body)).status_code == 403
    assert (await api_client.delete(f"{ADMIN}/1", headers=admin_headers)).status_code == 403

    for confirmation in (None, False, 1, "true"):
        invalid = {**body, "confirmed": confirmation}
        assert (await api_client.post(ADMIN, headers=headers, json=invalid)).status_code == 422
    missing = {key: value for key, value in body.items() if key != "confirmed"}
    assert (await api_client.post(ADMIN, headers=headers, json=missing)).status_code == 422
    assert (
        await api_client.post(ADMIN, headers=headers, json={**body, "symbol": "UNKNOWN"})
    ).status_code == 400
    assert (
        await api_client.post(ADMIN, headers=headers, json={**body, "anilist_studio_id": 999})
    ).status_code == 404
    assert (await api_client.get(ADMIN, headers=headers)).json()["confirmed"] == []
    assert (await api_client.get("/api/v1/companies/6758.T")).json()["titles"] == []


@pytest.mark.parametrize("status_code", [429, 503])
async def test_refresh_preserves_other_companies_on_failure_and_replaces_on_success(
    h, catalog, api_client, status_code
) -> None:
    first = catalog[0]
    h.clock.value += timedelta(days=1)
    h.failure = (status_code, {})
    result = await h.run()
    assert "failed:1" in result
    async with h.factory() as session:
        stored = await session.get(TitleDetails, first)
        assert stored.other_studios == [
            {"anilist_id": 20, "name": "KADOKAWA"},
            {"anilist_id": 30, "name": "Aniplex"},
        ]
    assert len(h.requests) == 2
    if status_code == 429:
        assert await h.run() == "anilist_details:skipped"
        assert len(h.requests) == 2

    h.failure = None
    h.clock.value += timedelta(minutes=15)
    h.overrides[100] = details(100)
    assert await h.run() == "anilist_details:4:failed:0"
    payload = (await api_client.get(f"/api/v1/titles/{first}")).json()["details"]
    assert "other_studios" not in payload
    assert payload["studios"] == [{"anilist_id": 11, "name": "MADHOUSE"}]
    assert len(h.requests) == 3
