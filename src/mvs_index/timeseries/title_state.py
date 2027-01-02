"""Record changes of release status, format and catalog membership as daily intervals."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import Title, TitleDetails, TitleTicker
from mvs_index.db.timeseries_models import TitleStateHistory


async def record_title_states(session: AsyncSession, day: date) -> int:
    """Close and reopen the interval of each changed title. Return the number changed."""
    linked = set((await session.execute(select(TitleTicker.title_id))).scalars())
    current = {
        row.title_id: row
        for row in (
            await session.execute(
                select(TitleStateHistory).where(TitleStateHistory.valid_to.is_(None))
            )
        ).scalars()
    }
    rows = await session.execute(
        select(Title.id, Title.kind, Title.external_id, TitleDetails.status, TitleDetails.format)
        .outerjoin(TitleDetails, TitleDetails.title_id == Title.id)
        .where(Title.kind.in_(("anime", "game")))
    )
    changed = 0
    for title_id, kind, external_id, status, fmt in rows:
        # The same membership rules the AniList and Steam collectors use.
        tracked = bool(external_id and external_id.isdigit()) and (
            kind == "anime" or title_id in linked
        )
        state = (status, fmt, tracked)
        row = current.get(title_id)
        if row is not None:
            if (row.status, row.format, row.tracked) == state:
                continue
            if row.valid_from >= day:
                row.status, row.format, row.tracked = state
                changed += 1
                continue
            row.valid_to = day
        session.add(
            TitleStateHistory(
                title_id=title_id, valid_from=day, status=status, format=fmt, tracked=tracked
            )
        )
        changed += 1
    await session.flush()
    return changed
