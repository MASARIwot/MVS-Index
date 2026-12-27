from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

from sqlalchemy import text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anime_news_sources import COSMONAUTA_GEEK
from mvs_index.collection.ann_news import article_image_url
from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.errors import NewsLicenseError
from mvs_index.collection.news_summary_queue import SUMMARY_LOCK
from mvs_index.collection.ports import AnimeNewsHeadline, AnimeNewsProvider, TextFetcher
from mvs_index.collection.store import store_unique_anime_news, stored_anime_news_images
from mvs_index.db.models import NewsSummary, ServiceStatus

IMAGE_FETCH_LIMIT = 4
FEED_TIMEOUT_SECONDS = 60
logger = logging.getLogger(__name__)


@dataclass
class _Source:
    provider: AnimeNewsProvider
    fetcher: TextFetcher | None
    interval: timedelta

    @property
    def status_name(self) -> str:
        return f"news:{self.provider.name}"[:32]


class AnimeNewsCollector:
    """Stores current anime headlines. Does not backfill older news."""

    name = "anime-news"

    def __init__(
        self,
        provider: AnimeNewsProvider,
        fetcher: TextFetcher | None = None,
        *,
        additional_providers: Sequence[AnimeNewsProvider] = (),
        additional_interval_seconds: int = 1800,
        clock: Clock | None = None,
    ) -> None:
        self._sources = [_Source(provider, fetcher, timedelta(0))]
        self._sources.extend(
            _Source(additional, None, timedelta(seconds=additional_interval_seconds))
            for additional in additional_providers
        )
        self._clock = clock or SystemClock()

    async def collect(self, session: AsyncSession) -> str:
        now = self._clock.now()
        due: list[_Source] = []
        stored = 0
        failed = 0
        # The worker creates new collectors each cycle, so keep the schedule in the database.
        for source in self._sources:
            try:
                if source.interval:
                    status = await session.get(
                        ServiceStatus, source.status_name, populate_existing=True
                    )
                    if status is not None:
                        last = status.last_seen_at
                        if last.tzinfo is not None and timedelta(0) <= now - last < source.interval:
                            continue
                    statement = insert(ServiceStatus).values(
                        name=source.status_name,
                        last_seen_at=now,
                        detail="anime news collection",
                    )
                    await session.execute(
                        statement.on_conflict_do_update(
                            index_elements=[ServiceStatus.name],
                            set_={"last_seen_at": now, "detail": "anime news collection"},
                        )
                    )
                    await session.commit()
                due.append(source)
            except Exception as exc:  # noqa: BLE001 - isolate each news source
                failed += 1
                await self._record_failure(session, source, exc)

        fetched = await asyncio.gather(
            *(self._fetch(source) for source in due), return_exceptions=True
        )
        for source, result in zip(due, fetched, strict=True):
            try:
                if isinstance(result, BaseException):
                    raise result
                if source.fetcher is not None:
                    known_images = await stored_anime_news_images(session)
                    result = await self._with_article_images(result, known_images, source.fetcher)
                count = await store_unique_anime_news(session, result)
                await session.commit()
                stored += count
            except Exception as exc:  # noqa: BLE001 - isolate each news source
                failed += 1
                await self._record_failure(session, source, exc)
                if (
                    isinstance(exc, NewsLicenseError)
                    and source.provider.name == COSMONAUTA_GEEK.key
                ):
                    try:
                        await session.execute(
                            text("SELECT pg_advisory_xact_lock(:key)"), {"key": SUMMARY_LOCK}
                        )
                        await session.execute(
                            update(NewsSummary)
                            .where(
                                NewsSummary.source == COSMONAUTA_GEEK.name,
                                NewsSummary.status != "completed",
                            )
                            .values(source_text=None, license=None)
                        )
                        await session.commit()
                    except Exception as revoke_exc:  # noqa: BLE001 - isolate each news source
                        await self._record_failure(session, source, revoke_exc)
        return f"anime-news:{stored}:failed:{failed}"

    async def _record_failure(self, session: AsyncSession, source: _Source, exc: Exception) -> None:
        logger.warning(
            "anime news collection failed source=%s error=%s",
            getattr(source.provider, "name", "unknown"),
            type(exc).__name__,
        )
        try:
            await session.rollback()
        except Exception as rollback_exc:  # noqa: BLE001 - continue with other news sources
            logger.warning("anime news rollback failed error=%s", type(rollback_exc).__name__)

    async def _fetch(self, source: _Source) -> list[AnimeNewsHeadline]:
        async with asyncio.timeout(FEED_TIMEOUT_SECONDS):
            return await source.provider.headlines()

    async def _with_article_images(
        self,
        headlines: list[AnimeNewsHeadline],
        known_images: dict[str, str],
        fetcher: TextFetcher,
    ) -> list[AnimeNewsHeadline]:
        semaphore = asyncio.Semaphore(IMAGE_FETCH_LIMIT)

        async def resolve(item: AnimeNewsHeadline) -> AnimeNewsHeadline:
            if item.image_url:
                return item
            known = known_images.get(item.url)
            if known:
                return replace(item, image_url=known)
            async with semaphore:
                image_url = await article_image_url(fetcher, item.url)
            if image_url is None:
                return item
            return replace(item, image_url=image_url)

        return await asyncio.gather(*(resolve(item) for item in headlines))
