import os

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import MelodicVoiceStory

pytestmark = pytest.mark.integration

TEST_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "test-admin-password")

STORY_TITLE = "Fixture story title"
STORY_BODY = "Fixture paragraph one.\n\nFixture paragraph two."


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


async def _clear_stories() -> None:
    factory = get_session_factory()
    async with factory() as session:
        await session.execute(delete(MelodicVoiceStory))
        await session.commit()


@pytest.mark.asyncio
async def test_empty_public_story_list_is_valid(api_client: AsyncClient) -> None:
    await _clear_stories()
    response = await api_client.get("/api/v1/melodicvoice")
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == []
    assert "as_of" in body


@pytest.mark.asyncio
async def test_admin_publishes_then_public_reads_and_unpublish_hides(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    await _clear_stories()
    token = await _sign_in(api_client, admin_headers)
    created = await api_client.post(
        "/api/v1/admin/melodicvoice",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"title": STORY_TITLE, "body": STORY_BODY},
    )
    assert created.status_code == 200
    story_id = created.json()["id"]
    assert created.json()["status"] == "draft"
    assert created.json()["published_at"] is None

    hidden_list = await api_client.get("/api/v1/melodicvoice")
    assert hidden_list.json()["items"] == []
    hidden_story = await api_client.get(f"/api/v1/melodicvoice/{story_id}")
    assert hidden_story.status_code == 404

    edited = await api_client.put(
        f"/api/v1/admin/melodicvoice/{story_id}",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"title": "Edited fixture title", "body": STORY_BODY},
    )
    assert edited.status_code == 200
    assert edited.json()["title"] == "Edited fixture title"
    assert edited.json()["status"] == "draft"

    published = await api_client.post(
        f"/api/v1/admin/melodicvoice/{story_id}/publish",
        headers={**admin_headers, "X-CSRF-Token": token},
    )
    assert published.status_code == 200
    assert published.json()["status"] == "published"
    assert published.json()["published_at"]

    public_list = await api_client.get("/api/v1/melodicvoice")
    assert public_list.status_code == 200
    items = public_list.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == story_id
    assert items[0]["title"] == "Edited fixture title"
    assert "body" not in items[0]

    public_story = await api_client.get(f"/api/v1/melodicvoice/{story_id}")
    assert public_story.status_code == 200
    assert public_story.json()["title"] == "Edited fixture title"
    assert public_story.json()["body"] == STORY_BODY
    assert public_story.json()["published_at"]

    unpublished = await api_client.post(
        f"/api/v1/admin/melodicvoice/{story_id}/unpublish",
        headers={**admin_headers, "X-CSRF-Token": token},
    )
    assert unpublished.status_code == 200
    assert unpublished.json()["status"] == "draft"
    assert (await api_client.get("/api/v1/melodicvoice")).json()["items"] == []
    assert (await api_client.get(f"/api/v1/melodicvoice/{story_id}")).status_code == 404

    admin_list = await api_client.get("/api/v1/admin/melodicvoice", headers=admin_headers)
    assert admin_list.status_code == 200
    assert admin_list.json()["items"][0]["id"] == story_id
    assert admin_list.json()["items"][0]["status"] == "draft"


@pytest.mark.asyncio
async def test_html_story_text_is_rejected(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    await _clear_stories()
    token = await _sign_in(api_client, admin_headers)
    rejected = await api_client.post(
        "/api/v1/admin/melodicvoice",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"title": STORY_TITLE, "body": "Hello <script>alert(1)</script>"},
    )
    assert rejected.status_code == 400
    assert (await api_client.get("/api/v1/melodicvoice")).json()["items"] == []


@pytest.mark.asyncio
async def test_admin_story_writes_need_session_csrf_and_gateway(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    hidden = await api_client.get("/api/v1/admin/melodicvoice")
    assert hidden.status_code == 404
    public_write = await api_client.post(
        "/api/v1/admin/melodicvoice",
        json={"title": STORY_TITLE, "body": STORY_BODY},
    )
    assert public_write.status_code == 404

    token = await _csrf(api_client, admin_headers)
    unsigned = await api_client.post(
        "/api/v1/admin/melodicvoice",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"title": STORY_TITLE, "body": STORY_BODY},
    )
    assert unsigned.status_code == 401

    await _sign_in(api_client, admin_headers)
    missing_csrf = await api_client.post(
        "/api/v1/admin/melodicvoice",
        headers=admin_headers,
        json={"title": STORY_TITLE, "body": STORY_BODY},
    )
    assert missing_csrf.status_code == 403
