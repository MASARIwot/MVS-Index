from __future__ import annotations

import logging
import re
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist import ID_BATCH_SIZE, POPULARITY_SORT, TRENDING_SORT
from mvs_index.collection.anilist_rate_limit import AniListCooldown, utc
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import AniListCooldownError, HttpRateLimitError, ProviderError
from mvs_index.collection.ports import AniListMedia, AniListProvider, SteamPlayersProvider
from mvs_index.collection.posters import PosterCollector
from mvs_index.collection.store import (
    get_or_create_title,
    mapped_titles,
    titles_with_external_id,
    upsert_mention_snapshot,
)
from mvs_index.db.models import ServiceStatus
from mvs_index.timeseries.mentions import record_run

ANIME_KIND = "anime"
GAME_KIND = "game"
SOURCE_TRENDING = "anilist_trending"
SOURCE_POPULARITY = "anilist_popularity"
SOURCE_STEAM = "steam"
ANILIST_STATUS_NAME = "anilist"
ANILIST_DAY_STATUS_NAME = "anilist_collection_day"
ANILIST_PARTIAL_PREFIX = "anilist_partial:"
ANILIST_RETRY_SECONDS = 300

logger = logging.getLogger(__name__)


def collection_failed(detail: str | None) -> bool:
    match = re.fullmatch(r"anilist:\d+:failed:(\d+)(?::rate_limited)?", detail or "")
    return bool(match and int(match.group(1)) > 0)


def _collection_window(moment: datetime) -> tuple[date, int]:
    """Each UTC day has two collection windows: 00:00–12:00 and 12:00–24:00."""
    moment = utc(moment)
    return moment.date(), moment.hour // 12


def _media_id(value: str | None) -> int | None:
    if value is None or not value.isdigit():
        return None
    return int(value)


class AniListCollector:
    """Stores today's AniList trending and popularity. Earlier days are not filled."""

    name = "anilist"

    def __init__(
        self,
        provider: AniListProvider,
        clock: Clock,
        posters: PosterCollector | None = None,
        cooldown: AniListCooldown | None = None,
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._posters = posters
        self._cooldown = cooldown

    async def collect(self, session: AsyncSession) -> str:
        now = utc(self._clock.now())
        today = now.date()
        status = await session.get(ServiceStatus, ANILIST_STATUS_NAME)
        if status is not None and self._waiting(status, now):
            return "anilist:skipped"
        if self._cooldown is not None and await self._cooldown.active():
            return "anilist:skipped"

        stored = 0
        failed = 0
        rate_limited = False
        media_by_id: dict[int, AniListMedia] = {}

        for sort in (TRENDING_SORT, POPULARITY_SORT):
            try:
                for item in await self._provider.chart(sort):
                    media_by_id[item.media_id] = item
            except (AniListCooldownError, HttpRateLimitError):
                failed += 1
                rate_limited = True
                break
            except ProviderError as exc:
                failed += 1
                self._log_failure(exc)

        if not rate_limited:
            known_ids = list(
                dict.fromkeys(
                    media_id
                    for title in await titles_with_external_id(session, ANIME_KIND)
                    if (media_id := _media_id(title.external_id)) is not None
                    and media_id not in media_by_id
                )
            )
            for offset in range(0, len(known_ids), ID_BATCH_SIZE):
                batch = known_ids[offset : offset + ID_BATCH_SIZE]
                try:
                    for item in await self._provider.media_by_ids(batch):
                        media_by_id[item.media_id] = item
                except (AniListCooldownError, HttpRateLimitError):
                    failed += 1
                    rate_limited = True
                    break
                except ProviderError as exc:
                    failed += 1
                    self._log_failure(exc)

        for item in media_by_id.values():
            title = await get_or_create_title(
                session,
                ANIME_KIND,
                str(item.media_id),
                item.name_en,
                item.name_en,
            )
            await upsert_mention_snapshot(
                session, title.id, today, SOURCE_TRENDING, Decimal(item.trending)
            )
            await upsert_mention_snapshot(
                session, title.id, today, SOURCE_POPULARITY, Decimal(item.popularity)
            )
            if self._posters is not None and title.external_id:
                poster_path = await self._posters.store(title.external_id, item.cover_url)
                if poster_path is not None:
                    title.poster_path = poster_path
            stored += 2

        detail = f"anilist:{stored}:failed:{failed}"
        recorded_at = now if failed == 0 else utc(self._clock.now())
        saved_detail = f"{detail}:rate_limited" if rate_limited else detail
        await self._remember_day(session, status, today, recorded_at, saved_detail, failed > 0)
        await record_run(session, "anilist", today, recorded_at, failed)
        if status is None:
            session.add(
                ServiceStatus(
                    name=ANILIST_STATUS_NAME,
                    last_seen_at=recorded_at,
                    detail=saved_detail,
                )
            )
        else:
            status.last_seen_at = recorded_at
            status.detail = saved_detail
        await session.commit()
        return detail

    async def _remember_day(
        self,
        session: AsyncSession,
        previous: ServiceStatus | None,
        today: date,
        recorded_at: datetime,
        saved_detail: str,
        failed: bool,
    ) -> None:
        """Retain partial days by snapshot date without changing retry scheduling."""
        marker = await session.get(ServiceStatus, ANILIST_DAY_STATUS_NAME)
        if previous is not None:
            previous_time = utc(previous.last_seen_at)
            tracked = (
                marker is not None
                and utc(marker.last_seen_at) == previous_time
                and (marker.detail or "").partition("|")[2] == (previous.detail or "")
            )
            if not tracked and collection_failed(previous.detail):
                await self._set_partial_day(session, previous_time.date(), previous_time, True)
                await session.flush()

        await self._set_partial_day(session, today, recorded_at, failed)
        marker_detail = f"{today.isoformat()}|{saved_detail}"
        if marker is None:
            session.add(
                ServiceStatus(
                    name=ANILIST_DAY_STATUS_NAME,
                    last_seen_at=recorded_at,
                    detail=marker_detail,
                )
            )
        else:
            marker.last_seen_at = recorded_at
            marker.detail = marker_detail

    @staticmethod
    async def _set_partial_day(
        session: AsyncSession, day: date, recorded_at: datetime, partial: bool
    ) -> None:
        name = f"{ANILIST_PARTIAL_PREFIX}{day.isoformat()}"
        row = await session.get(ServiceStatus, name)
        if partial:
            if row is None:
                session.add(ServiceStatus(name=name, last_seen_at=recorded_at, detail="partial"))
            else:
                row.last_seen_at = recorded_at
        elif row is not None:
            await session.delete(row)

    @staticmethod
    def _waiting(status: ServiceStatus, now: datetime) -> bool:
        last = utc(status.last_seen_at)
        if _collection_window(last) != _collection_window(now):
            return False
        detail = status.detail or ""
        if detail.endswith(":failed:0"):
            return True
        if detail.endswith(":rate_limited"):
            # The shared cooldown determines when a rate-limited collection can resume.
            return False
        elapsed = (now - last).total_seconds()
        return 0 <= elapsed < ANILIST_RETRY_SECONDS

    @staticmethod
    def _log_failure(exc: ProviderError) -> None:
        if not exc.logged:
            logger.warning(
                "AniList collection failed collector=anilist status=%s",
                exc.status_code if exc.status_code is not None else "unavailable",
            )


class SteamCollector:
    """Stores today's Steam player counts for admin-mapped games. No backfill."""

    name = "steam"

    def __init__(self, provider: SteamPlayersProvider, clock: Clock) -> None:
        self._provider = provider
        self._clock = clock

    async def collect(self, session: AsyncSession) -> str:
        today = self._clock.now().date()
        stored = 0
        failed = 0
        # Plan and starter seed data name companies, not game titles.
        # An empty mapping therefore stores no Steam rows.
        for title in await mapped_titles(session, GAME_KIND):
            app_id = title.external_id
            if app_id is None or not app_id.isdigit():
                continue
            try:
                players = await self._provider.current_players(app_id)
            except ProviderError:
                failed += 1
                continue
            await upsert_mention_snapshot(session, title.id, today, SOURCE_STEAM, Decimal(players))
            stored += 1
        if stored or failed:
            await record_run(session, "steam", today, utc(self._clock.now()), failed)
        await session.commit()
        return f"steam:{stored}:failed:{failed}"
