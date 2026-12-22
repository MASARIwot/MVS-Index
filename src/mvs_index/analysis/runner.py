from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import ServiceStatus


class AnalysisRunner:
    """Runs stored analysis. The walking skeleton records a heartbeat only."""

    async def run(self, session: AsyncSession) -> None:
        now = datetime.now(UTC)
        status = await session.get(ServiceStatus, "analysis")
        if status is None:
            session.add(ServiceStatus(name="analysis", last_seen_at=now, detail="skeleton"))
        else:
            status.last_seen_at = now
            status.detail = "skeleton"
        await session.commit()
