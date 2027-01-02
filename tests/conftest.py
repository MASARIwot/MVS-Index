import os
import tempfile
from collections.abc import AsyncIterator

import pytest
from argon2 import PasswordHasher
from httpx import ASGITransport, AsyncClient

from mvs_index.api.app import create_app
from mvs_index.db.engine import dispose_engine, init_engine
from mvs_index.settings import Settings, clear_settings_cache

TEST_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "test-admin-password")


def pytest_configure() -> None:
    os.environ.setdefault("SESSION_SECRET", "test-session-secret-not-for-production")
    os.environ.setdefault("ADMIN_GATEWAY_TOKEN", "test-admin-gateway-token")
    os.environ.setdefault("COOKIE_SECURE", "false")
    os.environ.setdefault("DB_POOL_SIZE", "3")
    os.environ.setdefault("DB_MAX_OVERFLOW", "2")
    os.environ.setdefault("OPENAI_API_KEY", "")
    os.environ.setdefault("POSTER_DIR", tempfile.mkdtemp(prefix="mvs-posters-"))
    if not os.environ.get("ADMIN_PASSWORD_HASH"):
        os.environ["ADMIN_PASSWORD_HASH"] = PasswordHasher().hash(TEST_ADMIN_PASSWORD)


@pytest.fixture
def settings() -> Settings:
    clear_settings_cache()
    return Settings()


@pytest.fixture
async def api_client(settings: Settings) -> AsyncIterator[AsyncClient]:
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL is required for API integration tests")
    init_engine(settings)
    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    await dispose_engine()


@pytest.fixture
def admin_headers(settings: Settings) -> dict[str, str]:
    return {"X-MVS-Admin-Gateway": settings.admin_gateway_token}


@pytest.fixture(autouse=True)
def _no_anilist_pacing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mvs_index.collection.factory.REQUEST_INTERVAL_SECONDS", 0.0)
