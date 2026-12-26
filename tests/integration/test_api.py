import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_healthz(api_client: AsyncClient) -> None:
    response = await api_client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_public_status_tickers_prices_fx_news_and_mentions(api_client: AsyncClient) -> None:
    status = await api_client.get("/api/v1/status")
    tickers = await api_client.get("/api/v1/tickers")
    prices = await api_client.get("/api/v1/prices")
    fx = await api_client.get("/api/v1/fx")
    news = await api_client.get("/api/v1/news")
    anime_news = await api_client.get("/api/v1/anime-news")
    mentions = await api_client.get("/api/v1/mentions")
    facts = await api_client.get("/api/v1/facts")
    trends = await api_client.get("/api/v1/trends")
    demo = await api_client.get("/api/v1/demo")
    journal = await api_client.get("/api/v1/journal")
    calendar = await api_client.get("/api/v1/calendar")
    feed = await api_client.get("/api/v1/feed")
    companies = await api_client.get("/api/v1/companies")
    favorites = await api_client.get("/api/v1/favorites")
    index = await api_client.get("/api/v1/index")
    index_history = await api_client.get("/api/v1/index/history")
    digest = await api_client.get("/api/v1/digest")
    news_items = news.json()["items"]
    anime_news_items = anime_news.json()["items"]
    assert status.status_code == 200
    assert "as_of" in status.json()
    assert tickers.status_code == 200
    assert isinstance(tickers.json()["items"], list)
    assert prices.status_code == 200
    assert isinstance(prices.json()["items"], list)
    assert "session_date" in prices.json()
    assert "currency" in prices.json()
    assert "stale" in prices.json()
    assert "uk" in prices.json()["text"]
    assert "en" in prices.json()["text"]
    assert fx.status_code == 200
    assert "usd_jpy" in fx.json()
    assert "usd_uah" in fx.json()
    assert news.status_code == 200
    assert isinstance(news_items, list)
    if news_items:
        assert "sentiment_score" in news_items[0]
    assert anime_news.status_code == 200
    assert isinstance(anime_news_items, list)
    if anime_news_items:
        assert "headline" in anime_news_items[0]
        assert "url" in anime_news_items[0]
        assert "source" in anime_news_items[0]
        assert "published_at" in anime_news_items[0]
        assert "image_url" in anime_news_items[0]
        assert "symbol" not in anime_news_items[0]
    assert mentions.status_code == 200
    assert isinstance(mentions.json()["items"], list)
    if mentions.json()["items"]:
        assert "title_id" in mentions.json()["items"][0]
    assert facts.status_code == 200
    assert isinstance(facts.json()["items"], list)
    assert trends.status_code == 200
    assert isinstance(trends.json()["items"], list)
    assert demo.status_code == 200
    assert demo.json()["disclaimer"] == "Demo, not a buy signal."
    assert isinstance(demo.json()["items"], list)
    assert journal.status_code == 200
    assert isinstance(journal.json()["items"], list)
    assert calendar.status_code == 200
    assert isinstance(calendar.json()["items"], list)
    assert feed.status_code == 200
    assert isinstance(feed.json()["items"], list)
    assert companies.status_code == 200
    assert isinstance(companies.json()["items"], list)
    assert favorites.status_code == 200
    assert isinstance(favorites.json()["studios"], list)
    assert isinstance(favorites.json()["games"], list)
    assert index.status_code == 200
    assert index_history.status_code == 200
    assert isinstance(index_history.json()["items"], list)
    assert "session_date" in index.json()
    assert "currency" in index.json()
    assert "stale" in index.json()
    assert "uk" in index.json()["text"]
    assert "en" in index.json()["text"]
    assert digest.status_code == 200
    assert "session_date" in digest.json()
    assert "currency" in digest.json()
    assert "stale" in digest.json()
    assert "uk" in digest.json()["text"]
    assert "en" in digest.json()["text"]


@pytest.mark.asyncio
async def test_admin_routes_are_hidden_without_gateway(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/v1/admin/me")
    assert response.status_code == 404
    login = await api_client.post("/api/v1/admin/login", json={"password": "x"})
    assert login.status_code == 404
    calendar = await api_client.get("/api/v1/admin/calendar")
    assert calendar.status_code == 404
    companies = await api_client.get("/api/v1/admin/companies")
    assert companies.status_code == 404
    stories = await api_client.get("/api/v1/admin/melodicvoice")
    assert stories.status_code == 404
