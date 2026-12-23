from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.ports import Collector
from mvs_index.db.models import ServiceStatus


class CollectionRunner:
    def __init__(self, collectors: list[Collector]) -> None:
        self._collectors = collectors

    async def run(self, session: AsyncSession) -> list[str]:
        results = [await collector.collect(session) for collector in self._collectors]
        now = datetime.now(UTC)
        status = await session.get(ServiceStatus, "collection")
        detail = ",".join(results)
        if status is None:
            session.add(ServiceStatus(name="collection", last_seen_at=now, detail=detail))
        else:
            status.last_seen_at = now
            status.detail = detail
        await session.commit()
        return results
