from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import MentionSnapshot, Title

DEFAULT_MENTION_LIMIT = 50


async def latest_mention_payloads(
    session: AsyncSession,
    limit: int = DEFAULT_MENTION_LIMIT,
) -> list[dict[str, object]]:
    latest = await session.scalar(select(func.max(MentionSnapshot.snapshot_date)))
    if latest is None:
        return []
    rows = (
        await session.execute(
            select(MentionSnapshot, Title.name_en, Title.kind)
            .join(Title, Title.id == MentionSnapshot.title_id)
            .where(MentionSnapshot.snapshot_date == latest)
            .order_by(Title.name_en, MentionSnapshot.source)
            .limit(limit)
        )
    ).all()
    return [
        {
            "title": name_en,
            "kind": kind,
            "source": snapshot.source,
            "value": str(snapshot.value),
            "snapshot_date": snapshot.snapshot_date.isoformat(),
        }
        for snapshot, name_en, kind in rows
    ]
