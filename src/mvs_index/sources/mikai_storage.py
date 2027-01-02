"""Persist and read Mikai localization and its separate popularity series."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist_details import truncate_description
from mvs_index.db.models import Title
from mvs_index.db.source_models import MikaiRecord, MikaiStats
from mvs_index.sources.domain import SOURCE_NAMES, TrackedTitle, utc
from mvs_index.sources.mikai_domain import (
    MIKAI_CREDIT,
    MIKAI_SITE,
    MikaiCached,
    MikaiFetch,
    MikaiScore,
    MikaiTitle,
)
from mvs_index.timeseries import mikai as series

STAT_FIELDS = (
    "views",
    "list_users",
    "lists",
    "mikai_score",
    "mikai_votes",
    "hikka_score",
    "hikka_votes",
)


def _decimal(score: MikaiScore | None) -> Decimal | None:
    return Decimal(str(score.value)) if score else None


def _float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _serialize_stats(row: MikaiStats) -> dict[str, Any]:
    point: dict[str, Any] = {"snapshot_date": row.snapshot_date.isoformat()}
    point.update({name: getattr(row, name) for name in STAT_FIELDS})
    point["mikai_score"] = _float(row.mikai_score)
    point["hikka_score"] = _float(row.hikka_score)
    return point


class MikaiStorage:
    async def validators(
        self, session: AsyncSession, titles: list[TrackedTitle]
    ) -> dict[int, MikaiCached]:
        anchors = {title.id: title.anchor for title in titles}
        rows = (
            await session.execute(select(MikaiRecord).where(MikaiRecord.title_id.in_(anchors)))
        ).scalars()
        return {
            row.title_id: MikaiCached(row.mikai_id, row.etag)
            for row in rows
            if row.etag and row.anchor == anchors[row.title_id]
        }

    async def save(
        self, session: AsyncSession, title: Title, outcome: MikaiFetch | None, now: datetime
    ) -> bool:
        if outcome is None:
            return False
        record = await session.get(MikaiRecord, title.id)
        if outcome.unchanged:
            if record is None or record.anchor != title.external_id:
                return False
            await self._carry_forward(session, record, now)
            record.collected_at = now
            return True
        if outcome.title is None:
            await series.unlink(session, title.id, now.date())
            if record is not None:
                await session.delete(record)
            return False

        card = outcome.title
        await session.execute(
            delete(MikaiStats).where(
                MikaiStats.title_id == title.id,
                or_(
                    MikaiStats.mikai_id != card.mikai_id,
                    MikaiStats.anchor.is_distinct_from(title.external_id),
                ),
            )
        )
        if record is None:
            record = MikaiRecord(title_id=title.id)
            session.add(record)
        record.anchor = title.external_id
        record.mikai_id = card.mikai_id
        record.url = card.url
        record.title_uk = card.title_uk
        record.description = card.description
        record.releases = card.releases
        record.etag = card.etag
        record.collected_at = now
        await series.link(session, record, now.date())
        await self._save_stats(session, title, card, now)
        return True

    async def _save_stats(
        self, session: AsyncSession, title: Title, card: MikaiTitle, now: datetime
    ) -> None:
        snapshot = card.snapshot
        if snapshot.empty:
            return
        await self._upsert_stats(
            session,
            {
                "title_id": title.id,
                "snapshot_date": now.date(),
                "anchor": title.external_id,
                "mikai_id": card.mikai_id,
                "views": snapshot.views,
                "list_users": snapshot.list_users,
                "lists": snapshot.lists,
                "mikai_score": _decimal(snapshot.mikai),
                "mikai_votes": snapshot.mikai.votes if snapshot.mikai else None,
                "hikka_score": _decimal(snapshot.hikka),
                "hikka_votes": snapshot.hikka.votes if snapshot.hikka else None,
                "collected_at": now,
            },
        )

    async def _carry_forward(
        self, session: AsyncSession, record: MikaiRecord, now: datetime
    ) -> None:
        """An unchanged card confirms the latest values, so record them for today."""
        latest = await session.scalar(
            select(MikaiStats)
            .where(
                MikaiStats.title_id == record.title_id,
                MikaiStats.mikai_id == record.mikai_id,
            )
            .order_by(MikaiStats.snapshot_date.desc())
            .limit(1)
        )
        if latest is None or latest.collected_at != record.collected_at:
            return
        await self._upsert_stats(
            session,
            carried=True,
            values={
                "title_id": record.title_id,
                "snapshot_date": now.date(),
                "anchor": record.anchor,
                "mikai_id": record.mikai_id,
                "collected_at": now,
                **{name: getattr(latest, name) for name in STAT_FIELDS},
            },
        )

    @staticmethod
    async def _upsert_stats(
        session: AsyncSession, values: dict[str, Any], *, carried: bool = False
    ) -> None:
        keys = ["title_id", "snapshot_date"]
        statement = insert(MikaiStats).values(**values)
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=keys,
                set_={key: statement.excluded[key] for key in values if key not in keys},
            )
        )
        await series.mirror(session, values, carried=carried)

    async def for_title(self, session: AsyncSession, title: Title) -> dict[str, Any] | None:
        record = await session.get(MikaiRecord, title.id)
        if record is None or title.kind != "anime" or record.anchor != title.external_id:
            return None
        stats = (
            await session.execute(
                select(MikaiStats)
                .where(
                    MikaiStats.title_id == title.id,
                    MikaiStats.mikai_id == record.mikai_id,
                    MikaiStats.anchor.is_not_distinct_from(title.external_id),
                )
                .order_by(MikaiStats.snapshot_date)
            )
        ).scalars()
        return {
            "source": "mikai",
            "name": SOURCE_NAMES["mikai"],
            "external_id": str(record.mikai_id),
            "url": record.url,
            "collected_at": utc(record.collected_at).isoformat(),
            "title_uk": record.title_uk,
            "description": record.description,
            "short_description": truncate_description(record.description),
            "releases": record.releases,
            "stats": [_serialize_stats(row) for row in stats],
            "attribution": {"text": MIKAI_CREDIT, "url": MIKAI_SITE},
        }
