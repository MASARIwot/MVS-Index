import pytest
from sqlalchemy import select

from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import ServiceStatus
from mvs_index.settings import Settings
from mvs_index.worker.__main__ import run_once

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_worker_cycle_writes_heartbeat(settings: Settings) -> None:
    init_engine(settings)
    await run_once()
    factory = get_session_factory()
    async with factory() as session:
        rows = (await session.execute(select(ServiceStatus))).scalars().all()
    names = {row.name for row in rows}
    await dispose_engine()
    assert {"worker", "collection", "analysis"} <= names
