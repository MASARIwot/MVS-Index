import os

import pytest
from httpx import AsyncClient

TEST_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "test-admin-password")

pytestmark = pytest.mark.integration


async def _csrf(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.get("/api/v1/admin/csrf", headers=headers)
    assert response.status_code == 200
    token = response.json()["csrf_token"]
    assert "mvs_csrf" in response.cookies
    return token


@pytest.mark.asyncio
async def test_admin_login_sets_cookie_flags(
    api_client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    token = await _csrf(api_client, admin_headers)
    response = await api_client.post(
        "/api/v1/admin/login",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"password": TEST_ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    cookie = response.headers.get("set-cookie", "")
    assert "mvs_admin_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie or "SameSite=Strict" in cookie
    me = await api_client.get("/api/v1/admin/me", headers=admin_headers)
    assert me.status_code == 200
    assert me.json()["subject"] == "admin"


@pytest.mark.asyncio
async def test_login_requires_csrf(api_client: AsyncClient, admin_headers: dict[str, str]) -> None:
    response = await api_client.post(
        "/api/v1/admin/login",
        headers=admin_headers,
        json={"password": TEST_ADMIN_PASSWORD},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_wrong_password_is_rejected(
    api_client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    token = await _csrf(api_client, admin_headers)
    response = await api_client.post(
        "/api/v1/admin/login",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"password": "definitely-wrong"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_rate_limit(api_client: AsyncClient, admin_headers: dict[str, str]) -> None:
    token = await _csrf(api_client, admin_headers)
    headers = {**admin_headers, "X-CSRF-Token": token, "X-Forwarded-For": "203.0.113.9"}
    for _ in range(5):
        failed = await api_client.post(
            "/api/v1/admin/login",
            headers=headers,
            json={"password": "definitely-wrong"},
        )
        assert failed.status_code == 401
    blocked = await api_client.post(
        "/api/v1/admin/login",
        headers=headers,
        json={"password": TEST_ADMIN_PASSWORD},
    )
    assert blocked.status_code == 429


@pytest.mark.asyncio
async def test_logout_requires_session_and_csrf(
    api_client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    token = await _csrf(api_client, admin_headers)
    login = await api_client.post(
        "/api/v1/admin/login",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={"password": TEST_ADMIN_PASSWORD},
    )
    assert login.status_code == 200
    missing_csrf = await api_client.post("/api/v1/admin/logout", headers=admin_headers)
    assert missing_csrf.status_code == 403
    logout = await api_client.post(
        "/api/v1/admin/logout",
        headers={**admin_headers, "X-CSRF-Token": token},
    )
    assert logout.status_code == 200
    me = await api_client.get("/api/v1/admin/me", headers=admin_headers)
    assert me.status_code == 401
