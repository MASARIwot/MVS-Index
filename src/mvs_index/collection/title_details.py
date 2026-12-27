"""Collect descriptive metadata once a day within the existing worker cycle."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist_details import (
    DETAILS_BATCH_SIZE,
    AniListDetails,
    anilist_id,
)
from mvs_index.collection.anilist_rate_limit import AniListCooldown, utc
from mvs_index.collection.clock import Clock
from mvs_index.collection.errors import (
    AniListCooldownError,
    HttpRateLimitError,
    ProviderError,
)
from mvs_index.collection.title_details_completeness import TitleDetailsCompleteness
from mvs_index.db.models import Title, TitleDetails

REFRESH_INTERVAL = timedelta(days=1)
RETRY_INTERVAL = timedelta(minutes=15)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DueTitle:
    title_id: int
    external_id: str
    anilist_id: int
    incomplete: bool = False


class TitleDetailsProvider(Protocol):
    async def details(self, media_ids: list[int]) -> dict[int, AniListDetails]: ...


class TitleDetailsStore:
    def __init__(self, completeness: TitleDetailsCompleteness | None = None) -> None:
        self._completeness = completeness or TitleDetailsCompleteness()

    async def due(self, session: AsyncSession, now: datetime) -> list[DueTitle]:
        rows = (
            await session.execute(
                select(Title.id, Title.external_id, TitleDetails.anilist_id)
                .outerjoin(TitleDetails, TitleDetails.title_id == Title.id)
                .where(
                    Title.kind == "anime",
                    Title.external_id.is_not(None),
                )
                .add_columns(
                    TitleDetails.next_refresh_at,
                    TitleDetails.collected_at,
                    TitleDetails.collected_fields,
                    TitleDetails.backfill_retry_at,
                )
                .order_by(TitleDetails.next_refresh_at.asc().nulls_first(), Title.id)
            )
        ).all()
        candidates: list[tuple[DueTitle, int]] = []
        for (
            title_id,
            external_id,
            stored_id,
            next_refresh_at,
            collected_at,
            collected_fields,
            backfill_retry_at,
        ) in rows:
            media_id = anilist_id(external_id)
            if media_id is None or external_id is None:
                continue
            incomplete = stored_id == media_id and self._completeness.is_incomplete(
                collected_at, collected_fields
            )
            if incomplete:
                if backfill_retry_at is not None and utc(backfill_retry_at) > now:
                    continue
            elif (
                next_refresh_at is not None and stored_id == media_id and utc(next_refresh_at) > now
            ):
                continue
            if next_refresh_at is None:
                priority = 0
            elif incomplete and backfill_retry_at is None:
                priority = 1
            else:
                priority = 2
            candidates.append((DueTitle(title_id, external_id, media_id, incomplete), priority))

        # Stable sorting preserves the existing order within each priority.
        candidates.sort(key=lambda candidate: candidate[1])
        batch: list[DueTitle] = []
        media_ids: set[int] = set()
        for due, _ in candidates:
            if due.anilist_id not in media_ids and len(media_ids) >= DETAILS_BATCH_SIZE:
                break
            media_ids.add(due.anilist_id)
            batch.append(due)
        return batch

    async def save(
        self,
        session: AsyncSession,
        batch: list[DueTitle],
        details: dict[int, AniListDetails] | None,
        now: datetime,
    ) -> int:
        """Save a response, or defer a failed request when details is None."""
        current = {
            title.id: title
            for title in (
                await session.execute(
                    select(Title)
                    .where(Title.id.in_([item.title_id for item in batch]))
                    .with_for_update(read=True, key_share=True)
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        }
        stored = 0
        for due in batch:
            title = current.get(due.title_id)
            if title is None or title.kind != "anime" or title.external_id != due.external_id:
                continue
            item = details.get(due.anilist_id) if details is not None else None
            if due.incomplete and item is not None and item.partial:
                item = None
            retry_backfill = due.incomplete and item is None
            if details is None or retry_backfill:
                next_refresh = now + RETRY_INTERVAL
            else:
                next_refresh = now + REFRESH_INTERVAL
            values: dict[str, Any] = {
                "title_id": due.title_id,
                "anilist_id": due.anilist_id,
                "description": None,
                "average_score": None,
                "genres": [],
                "studios": [],
                "other_studios": [],
                "relations": [],
                "format": None,
                "season": None,
                "season_year": None,
                "status": None,
                "episodes": None,
                "collected_at": None,
                "collected_fields": [],
                "backfill_retry_at": now + RETRY_INTERVAL if retry_backfill else None,
                "next_refresh_at": next_refresh,
            }
            if item is not None:
                values.update(
                    description=item.description,
                    average_score=item.average_score,
                    genres=list(item.genres),
                    studios=[
                        {"anilist_id": studio_id, "name": name} for studio_id, name in item.studios
                    ],
                    other_studios=[
                        {"anilist_id": studio_id, "name": name}
                        for studio_id, name in item.other_studios
                    ],
                    relations=[
                        {"type": kind, "anilist_id": related_id, "name": name}
                        for kind, related_id, name in item.relations
                    ],
                    format=item.format,
                    season=item.season,
                    season_year=item.season_year,
                    status=item.status,
                    episodes=item.episodes,
                    collected_at=now,
                    collected_fields=list(self._completeness.required_fields),
                )
                update = {key: value for key, value in values.items() if key != "title_id"}
                statement = insert(TitleDetails).values(**values)
                await session.execute(
                    statement.on_conflict_do_update(
                        index_elements=[TitleDetails.title_id], set_=update
                    )
                )
                stored += 1
            else:
                # Preserve previously collected metadata for the same AniList title.
                statement = insert(TitleDetails).values(**values)
                preserve = {
                    key: case(
                        (TitleDetails.anilist_id == due.anilist_id, getattr(TitleDetails, key)),
                        else_=statement.excluded[key],
                    )
                    for key in values
                    if key not in ("title_id", "next_refresh_at", "backfill_retry_at")
                }
                preserve["next_refresh_at"] = statement.excluded.next_refresh_at
                preserve["backfill_retry_at"] = statement.excluded.backfill_retry_at
                await session.execute(
                    statement.on_conflict_do_update(
                        index_elements=[TitleDetails.title_id], set_=preserve
                    )
                )
        return stored


class TitleDetailsCollector:
    """Fetch at most one batch per worker cycle; each title refreshes daily."""

    name = "anilist_details"

    def __init__(
        self,
        provider: TitleDetailsProvider,
        clock: Clock,
        cooldown: AniListCooldown | None = None,
        store: TitleDetailsStore | None = None,
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._cooldown = cooldown
        self._store = store or TitleDetailsStore()

    async def collect(self, session: AsyncSession) -> str:
        batch: list[DueTitle] = []
        try:
            if self._cooldown is not None and await self._cooldown.active():
                return "anilist_details:skipped"
            batch = await self._store.due(session, utc(self._clock.now()))
            # Release the read transaction before contacting AniList.
            await session.commit()
            if not batch:
                return "anilist_details:skipped"
            return await self._collect_batch(session, batch)
        except Exception as exc:
            logger.warning("AniList title details collection failed: %s", type(exc).__name__)
            try:
                await session.rollback()
                incomplete = [item for item in batch if item.incomplete]
                if incomplete:
                    await self._save(session, incomplete, None)
            except Exception as retry_exc:
                logger.warning(
                    "AniList title details retry could not be saved: %s",
                    type(retry_exc).__name__,
                )
            return "anilist_details:0:failed:1"

    async def _collect_batch(self, session: AsyncSession, batch: list[DueTitle]) -> str:
        media_ids = list(dict.fromkeys(item.anilist_id for item in batch))
        try:
            details = await self._provider.details(media_ids)
        except (AniListCooldownError, HttpRateLimitError):
            return "anilist_details:0:failed:1:rate_limited"
        except ProviderError as exc:
            if not exc.logged:
                logger.warning(
                    "AniList collection failed collector=anilist_details status=%s",
                    exc.status_code if exc.status_code is not None else "unavailable",
                )
            await self._save(session, batch, None)
            return "anilist_details:0:failed:1"

        stored = await self._save(session, batch, details)
        partial = any(
            item.incomplete and ((found := details.get(item.anilist_id)) is None or found.partial)
            for item in batch
        )
        if partial:
            logger.warning("AniList title details backfill was partial; retrying later")
            return f"anilist_details:{stored}:failed:1"
        return f"anilist_details:{stored}:failed:0"

    async def _save(
        self,
        session: AsyncSession,
        batch: list[DueTitle],
        details: dict[int, AniListDetails] | None,
    ) -> int:
        try:
            stored = await self._store.save(session, batch, details, utc(self._clock.now()))
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        return stored
