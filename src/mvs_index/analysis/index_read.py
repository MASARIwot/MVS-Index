"""Read stored index values for the public API. Does not compute a new series."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.index import daily_return
from mvs_index.db.models import IndexValue, IndexVersion


async def latest_index_payload(session: AsyncSession) -> dict[str, object]:
    version = await session.scalar(select(IndexVersion).order_by(IndexVersion.valid_from.desc()))
    payload: dict[str, object] = {
        "value": None,
        "previous_value": None,
        "day_change": None,
        "base_value": None,
        "start_date": None,
        "session_date": None,
        "currency": None,
        "stale": True,
    }
    if version is None:
        return payload
    payload["base_value"] = str(version.base_value)
    payload["start_date"] = version.start_date.isoformat()
    payload["currency"] = version.base_currency
    rows = (
        await session.execute(
            select(IndexValue)
            .where(IndexValue.version_id == version.id)
            .order_by(IndexValue.session_date.desc())
            .limit(2)
        )
    ).scalars().all()
    if not rows:
        return payload
    latest = rows[0]
    payload["value"] = str(latest.value)
    payload["session_date"] = latest.session_date.isoformat()
    payload["stale"] = latest.stale
    if len(rows) == 2:
        payload["previous_value"] = str(rows[1].value)
        try:
            payload["day_change"] = str(daily_return(rows[1].value, latest.value))
        except ValueError:
            payload["day_change"] = None
    return payload
