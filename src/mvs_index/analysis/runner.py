from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.digest_job import DigestJob
from mvs_index.analysis.fact_job import FactJob
from mvs_index.analysis.index_job import IndexJob
from mvs_index.analysis.journal import DemoJournal
from mvs_index.analysis.scorer import HeadlineSentimentScorer
from mvs_index.analysis.trend_job import TrendJob
from mvs_index.db.models import ServiceStatus


class AnalysisRunner:
    """Scores headlines when configured, then stores facts, trends, the demo journal, and the digest."""

    def __init__(self, scorer: HeadlineSentimentScorer | None = None) -> None:
        self._scorer = scorer
        self._index = IndexJob()
        self._facts = FactJob(self._index)
        self._trends = TrendJob()
        self._journal = DemoJournal()
        self._digest = DigestJob()

    async def run(self, session: AsyncSession) -> None:
        parts: list[str] = []
        if self._scorer is not None:
            parts.append(await self._scorer.score_unscored(session))
        else:
            parts.append("sentiment:skipped")
        parts.append(await self._index.run(session))
        parts.append(await self._facts.run(session))
        parts.append(await self._trends.run(session))
        parts.append(await self._journal.record(session))
        parts.append(await self._journal.settle(session))
        parts.append(await self._digest.run(session))
        detail = ";".join(parts)
        now = datetime.now(UTC)
        status = await session.get(ServiceStatus, "analysis")
        if status is None:
            session.add(ServiceStatus(name="analysis", last_seen_at=now, detail=detail))
        else:
            status.last_seen_at = now
            status.detail = detail
        await session.commit()
