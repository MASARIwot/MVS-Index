from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.models import MentionSnapshot, Title


def visible_poster_url(poster_path: str | None, posters: PosterLibrary | None) -> str | None:
    if posters is None:
        return None
    return posters.visible_url(poster_path)


def _snapshot_payload(
    snapshot: MentionSnapshot,
    title_id: int,
    name_en: str,
    kind: str,
    poster_path: str | None,
    posters: PosterLibrary | None,
) -> dict[str, object]:
    return {
        "title_id": title_id,
        "title": name_en,
        "kind": kind,
        "source": snapshot.source,
        "value": str(snapshot.value),
        "snapshot_date": snapshot.snapshot_date.isoformat(),
        "poster_url": visible_poster_url(poster_path, posters),
    }


async def latest_mention_payloads(
    session: AsyncSession,
    posters: PosterLibrary | None = None,
) -> list[dict[str, object]]:
    latest = await session.scalar(select(func.max(MentionSnapshot.snapshot_date)))
    if latest is None:
        return []
    rows = (
        await session.execute(
            select(MentionSnapshot, Title.id, Title.name_en, Title.kind, Title.poster_path)
            .join(Title, Title.id == MentionSnapshot.title_id)
            .where(MentionSnapshot.snapshot_date == latest)
            .order_by(Title.name_en, MentionSnapshot.source)
        )
    ).all()
    return [
        _snapshot_payload(snapshot, title_id, name_en, kind, poster_path, posters)
        for snapshot, title_id, name_en, kind, poster_path in rows
    ]


async def mention_history_payloads(
    session: AsyncSession,
    posters: PosterLibrary | None = None,
    *,
    start: date,
    end: date,
) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(MentionSnapshot, Title.id, Title.name_en, Title.kind, Title.poster_path)
            .join(Title, Title.id == MentionSnapshot.title_id)
            .where(MentionSnapshot.snapshot_date.between(start, end))
            .order_by(Title.name_en, MentionSnapshot.source, MentionSnapshot.snapshot_date)
        )
    ).all()
    return [
        _snapshot_payload(snapshot, title_id, name_en, kind, poster_path, posters)
        for snapshot, title_id, name_en, kind, poster_path in rows
    ]


async def mention_history_bounds(session: AsyncSession) -> tuple[date | None, date | None]:
    first, last = (
        await session.execute(
            select(func.min(MentionSnapshot.snapshot_date), func.max(MentionSnapshot.snapshot_date))
        )
    ).one()
    return first, last
