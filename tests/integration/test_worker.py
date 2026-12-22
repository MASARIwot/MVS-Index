import pytest
from sqlalchemy import select

from mvs_index.collection.stubs import default_stub_collectors
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import ServiceStatus, Ticker
from mvs_index.settings import Settings
from mvs_index.worker.__main__ import run_once

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_worker_cycle_writes_heartbeat(settings: Settings) -> None:
    init_engine(settings)
    await run_once(settings, collectors=default_stub_collectors())
    factory = get_session_factory()
    async with factory() as session:
        rows = (await session.execute(select(ServiceStatus))).scalars().all()
        tickers = (await session.execute(select(Ticker))).scalars().all()
    names = {row.name for row in rows}
    await dispose_engine()
    assert {"worker", "collection", "analysis"} <= names
    assert tickers
