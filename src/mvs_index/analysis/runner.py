from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.scorer import HeadlineSentimentScorer
from mvs_index.db.models import ServiceStatus


class AnalysisRunner:
    """Scores stored headlines when a provider is configured, then records a heartbeat."""

    def __init__(self, scorer: HeadlineSentimentScorer | None = None) -> None:
        self._scorer = scorer

    async def run(self, session: AsyncSession) -> None:
        detail = "skeleton"
        if self._scorer is not None:
            detail = await self._scorer.score_unscored(session)
        now = datetime.now(UTC)
        status = await session.get(ServiceStatus, "analysis")
        if status is None:
            session.add(ServiceStatus(name="analysis", last_seen_at=now, detail=detail))
        else:
            status.last_seen_at = now
            status.detail = detail
        await session.commit()
