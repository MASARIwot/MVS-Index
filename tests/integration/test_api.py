import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_healthz(api_client: AsyncClient) -> None:
    response = await api_client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_public_status_tickers_prices_and_fx(api_client: AsyncClient) -> None:
    status = await api_client.get("/api/v1/status")
    tickers = await api_client.get("/api/v1/tickers")
    prices = await api_client.get("/api/v1/prices")
    fx = await api_client.get("/api/v1/fx")
    assert status.status_code == 200
    assert "as_of" in status.json()
    assert tickers.status_code == 200
    assert isinstance(tickers.json()["items"], list)
    assert prices.status_code == 200
    assert isinstance(prices.json()["items"], list)
    assert fx.status_code == 200
    assert "usd_jpy" in fx.json()
    assert "usd_uah" in fx.json()


@pytest.mark.asyncio
async def test_admin_routes_are_hidden_without_gateway(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/v1/admin/me")
    assert response.status_code == 404
    login = await api_client.post("/api/v1/admin/login", json={"password": "x"})
    assert login.status_code == 404
