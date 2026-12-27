"""Public read-only endpoint for the anime popularity index."""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.popularity.domain import PopularityQuery
from mvs_index.popularity.repository import SqlPopularityRepository
from mvs_index.popularity.response import PopularityIndexResponse
from mvs_index.popularity.service import PopularityIndexService

FilterValue = Annotated[str | None, Query(min_length=1, max_length=210)]


def register_popularity_routes(app: FastAPI, *, db_session: Callable[..., Any]) -> None:
    @app.get("/api/v1/popularity", response_model=PopularityIndexResponse)
    async def read_popularity(
        response: Response,
        day: date | None = None,
        format: FilterValue = None,
        status: FilterValue = None,
        genre: FilterValue = None,
        season: FilterValue = None,
        year: FilterValue = None,
        studio: FilterValue = None,
        session: AsyncSession = Depends(db_session),
    ) -> PopularityIndexResponse:
        candidates = {
            "format": format,
            "status": status,
            "genre": genre,
            "season": season,
            "year": year,
            "studio": studio,
        }
        filters = {key: value for key, value in candidates.items() if value is not None}
        response.headers["Cache-Control"] = "no-store"
        service = PopularityIndexService(SqlPopularityRepository(session))
        return await service.read(PopularityQuery(day=day, filters=filters))
