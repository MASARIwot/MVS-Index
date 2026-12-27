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
from mvs_index.collection.errors import AniListCooldownError, HttpRateLimitError, ProviderError
from mvs_index.db.models import Title, TitleDetails

REFRESH_INTERVAL = timedelta(days=1)
RETRY_INTERVAL = timedelta(minutes=15)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DueTitle:
    title_id: int
    external_id: str
    anilist_id: int


class TitleDetailsProvider(Protocol):
    async def details(self, media_ids: list[int]) -> dict[int, AniListDetails]: ...


class TitleDetailsStore:
    async def due(self, session: AsyncSession, now: datetime) -> list[DueTitle]:
        rows = (
            await session.execute(
                select(Title.id, Title.external_id, TitleDetails.anilist_id)
                .outerjoin(TitleDetails, TitleDetails.title_id == Title.id)
                .where(
                    Title.kind == "anime",
                    Title.external_id.is_not(None),
                )
                .add_columns(TitleDetails.next_refresh_at)
                .order_by(TitleDetails.next_refresh_at.asc().nulls_first(), Title.id)
            )
        ).all()
        batch: list[DueTitle] = []
        media_ids: set[int] = set()
        for title_id, external_id, stored_id, next_refresh_at in rows:
            media_id = anilist_id(external_id)
            if media_id is None or external_id is None:
                continue
            if next_refresh_at is not None and stored_id == media_id and utc(next_refresh_at) > now:
                continue
            if media_id not in media_ids and len(media_ids) >= DETAILS_BATCH_SIZE:
                break
            media_ids.add(media_id)
            batch.append(DueTitle(title_id, external_id, media_id))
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
            next_refresh = now + (RETRY_INTERVAL if details is None else REFRESH_INTERVAL)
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
                    if key not in ("title_id", "next_refresh_at")
                }
                preserve["next_refresh_at"] = statement.excluded.next_refresh_at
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
        if self._cooldown is not None and await self._cooldown.active():
            return "anilist_details:skipped"
        batch = await self._store.due(session, utc(self._clock.now()))
        # Release the read transaction before contacting AniList.
        await session.commit()
        if not batch:
            return "anilist_details:skipped"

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
