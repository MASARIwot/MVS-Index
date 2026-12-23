import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

from mvs_index.db.urls import as_async_url
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration


def _require_db() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is required")
    return url


@pytest.mark.asyncio
async def test_app_role_connects_to_mvs_index_database() -> None:
    engine = create_async_engine(as_async_url(_require_db()), pool_size=3, max_overflow=2)
    async with engine.connect() as connection:
        db_name = (await connection.execute(text("SELECT current_database()"))).scalar_one()
        user = (await connection.execute(text("SELECT current_user"))).scalar_one()
        superuser = (
            await connection.execute(
                text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            )
        ).scalar_one()
        tables = (
            await connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
            )
        ).scalars().all()
    await engine.dispose()
    assert db_name == "mvs_index"
    assert user == "mvs_index"
    assert superuser is False
    assert "tickers" in tables
    assert "calendar_events" in tables
    assert "title_tickers" in tables
    assert "studio_tickers" in tables
    assert "news_items" in tables
    assert "anime_news_items" in tables
    assert "ticker_facts" in tables
    assert "mention_trends" in tables
    assert "demo_trend_calls" in tables
    assert "digests" in tables
    assert "admin_audit_log" in tables


@pytest.mark.asyncio
async def test_app_role_cannot_connect_to_yuko_database() -> None:
    yuko_url = os.environ.get("YUKO_DATABASE_URL")
    if not yuko_url:
        pytest.skip("YUKO_DATABASE_URL is required")

    mvs_to_yuko = as_async_url(_require_db()).rsplit("/", 1)[0] + "/yuko"
    engine = create_async_engine(mvs_to_yuko)
    with pytest.raises((OperationalError, InterfaceError, DBAPIError, OSError)):
        async with engine.connect() as connection:
            await connection.execute(text("SELECT note FROM yuko_private"))
    await engine.dispose()

    yuko_engine = create_async_engine(as_async_url(yuko_url))
    async with yuko_engine.connect() as connection:
        yuko_note = (await connection.execute(text("SELECT note FROM yuko_private"))).scalar_one()
    await yuko_engine.dispose()
    assert yuko_note == "yuko-only"


@pytest.mark.asyncio
async def test_pool_defaults_match_shared_postgres_budget(settings: Settings) -> None:
    assert settings.db_pool_size == 3
    assert settings.db_max_overflow == 2
