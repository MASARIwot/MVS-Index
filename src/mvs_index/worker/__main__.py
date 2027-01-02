import asyncio
import logging
from datetime import UTC, datetime

from mvs_index.analysis.factory import live_sentiment_scorer
from mvs_index.analysis.news_summary_factory import live_news_summary_job
from mvs_index.analysis.news_summary_job import NewsSummaryJob
from mvs_index.analysis.runner import AnalysisRunner
from mvs_index.analysis.scorer import HeadlineSentimentScorer
from mvs_index.collection.factory import live_collectors
from mvs_index.collection.ports import Collector
from mvs_index.collection.runner import CollectionRunner
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import ServiceStatus
from mvs_index.settings import Settings, get_settings
from mvs_index.sources.factory import series_jobs, supplemental_runner

logger = logging.getLogger("mvs_index.worker")


async def run_once(
    settings: Settings | None = None,
    collectors: list[Collector] | None = None,
    scorer: HeadlineSentimentScorer | None = None,
    summarizer: NewsSummaryJob | None = None,
) -> None:
    resolved = settings or get_settings()
    factory = get_session_factory()
    collection = CollectionRunner(collectors or live_collectors(resolved))
    analysis = AnalysisRunner(scorer or live_sentiment_scorer(resolved))
    async with factory() as session:
        await seed_collection_defaults(session)
    async with factory() as session:
        await collection.run(session)
    async with factory() as session:
        await analysis.run(session)
    if collectors is None or summarizer is not None:
        try:
            job = summarizer if summarizer is not None else live_news_summary_job(resolved)
            async with factory() as session:
                await job.run(session)
        except Exception as exc:
            logger.warning("news summary worker failed: %s", type(exc).__name__)
    async with factory() as session:
        now = datetime.now(UTC)
        status = await session.get(ServiceStatus, "worker")
        if status is None:
            session.add(ServiceStatus(name="worker", last_seen_at=now, detail="collecting"))
        else:
            status.last_seen_at = now
            status.detail = "collecting"
        await session.commit()


async def supplemental_loop(settings: Settings) -> None:
    """Collect supplemental anime data independently of the primary worker cycle."""
    try:
        runner = supplemental_runner(settings, get_session_factory())
    except Exception as exc:
        logger.warning("supplemental collection could not start: %s", type(exc).__name__)
        return
    while True:
        try:
            await runner.run()
        except Exception as exc:
            logger.warning("supplemental worker cycle failed: %s", type(exc).__name__)
        await asyncio.sleep(max(30, settings.worker_interval_seconds))


async def series_loop(settings: Settings) -> None:
    jobs = series_jobs(settings, get_session_factory())
    while True:
        try:
            await jobs.run()
        except Exception as exc:
            logger.warning("series worker cycle failed: %s", type(exc).__name__)
        await asyncio.sleep(max(30, settings.worker_interval_seconds))


async def loop() -> None:
    settings = get_settings()
    init_engine(settings)
    supplemental: asyncio.Task[None] | None = None
    series = asyncio.create_task(series_loop(settings))
    try:
        if settings.supplemental_sources_enabled:
            supplemental = asyncio.create_task(supplemental_loop(settings))
        while True:
            try:
                await run_once(settings)
            except Exception:
                logger.exception("worker cycle failed")
            if settings.supplemental_sources_enabled and (
                supplemental is None or supplemental.done()
            ):
                supplemental = asyncio.create_task(supplemental_loop(settings))
            await asyncio.sleep(settings.worker_interval_seconds)
    finally:
        series.cancel()
        await asyncio.gather(series, return_exceptions=True)
        if supplemental is not None:
            supplemental.cancel()
            await asyncio.gather(supplemental, return_exceptions=True)
        await dispose_engine()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(loop())


if __name__ == "__main__":
    main()
