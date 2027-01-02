"""Public read-only endpoints for shared time series."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.timeseries.aggregates import COMPARISONS
from mvs_index.timeseries.read import read_regional, read_series

Day = Annotated[date | None, Query(ge=date(2000, 1, 1), le=date(2100, 1, 1))]
FromDay = Annotated[date | None, Query(alias="from", ge=date(2000, 1, 1), le=date(2100, 1, 1))]
ToDay = Annotated[date | None, Query(alias="to", ge=date(2000, 1, 1), le=date(2100, 1, 1))]


def date_range(start: date | None, end: date, default: int, maximum: int) -> tuple[date, date]:
    start = start or end - timedelta(days=default - 1)
    if start > end or (end - start).days >= maximum:
        raise HTTPException(422, f"Date range must be ordered and at most {maximum} days")
    return start, end


def register_series_routes(app: FastAPI, *, db_session: Callable[..., Any]) -> None:
    @app.get("/api/v1/series")
    async def series(
        title_id: Annotated[int, Query(ge=1, le=2**31 - 1)],
        metric: Annotated[str | None, Query(max_length=64)] = None,
        start: FromDay = None,
        end: ToDay = None,
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, Any]:
        first, last = date_range(start, end or datetime.now(UTC).date(), 90, 366)
        payload = await read_series(session, title_id, metric, first, last)
        if payload is None:
            raise HTTPException(404, "Metric not found")
        return payload

    @app.get("/api/v1/regional")
    async def regional(
        comparison: str = "europe",
        window: Literal["7", "28"] = "28",
        day: Day = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, Any]:
        if comparison not in COMPARISONS:
            raise HTTPException(422, f"comparison must be one of {', '.join(COMPARISONS)}")
        payload = await read_regional(session, comparison, int(window), day, limit)
        if payload is None:
            raise HTTPException(404, "Metric not found")
        return payload
