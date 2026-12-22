import asyncio
import logging
from datetime import UTC, datetime

from mvs_index.analysis.runner import AnalysisRunner
from mvs_index.collection.runner import CollectionRunner
from mvs_index.collection.stubs import default_stub_collectors
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import ServiceStatus
from mvs_index.settings import get_settings

logger = logging.getLogger("mvs_index.worker")


async def run_once() -> None:
    factory = get_session_factory()
    collection = CollectionRunner(default_stub_collectors())
    analysis = AnalysisRunner()
    async with factory() as session:
        await collection.run(session)
    async with factory() as session:
        await analysis.run(session)
    async with factory() as session:
        now = datetime.now(UTC)
        status = await session.get(ServiceStatus, "worker")
        if status is None:
            session.add(ServiceStatus(name="worker", last_seen_at=now, detail="skeleton"))
        else:
            status.last_seen_at = now
            status.detail = "skeleton"
        await session.commit()


async def loop() -> None:
    settings = get_settings()
    init_engine(settings)
    try:
        while True:
            try:
                await run_once()
            except Exception:
                logger.exception("worker cycle failed")
            await asyncio.sleep(settings.worker_interval_seconds)
    finally:
        await dispose_engine()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(loop())


if __name__ == "__main__":
    main()
