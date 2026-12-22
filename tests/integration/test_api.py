import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_healthz(api_client: AsyncClient) -> None:
    response = await api_client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_public_status_and_tickers(api_client: AsyncClient) -> None:
    status = await api_client.get("/api/v1/status")
    tickers = await api_client.get("/api/v1/tickers")
    assert status.status_code == 200
    assert "as_of" in status.json()
    assert tickers.status_code == 200
    assert tickers.json()["items"] == []


@pytest.mark.asyncio
async def test_admin_routes_are_hidden_without_gateway(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/v1/admin/me")
    assert response.status_code == 404
    login = await api_client.post("/api/v1/admin/login", json={"password": "x"})
    assert login.status_code == 404
