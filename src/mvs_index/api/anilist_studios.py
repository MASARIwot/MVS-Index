"""Public stored-studio pages and admin-confirmed AniList studio mappings."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Path, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mentions import visible_poster_url
from mvs_index.collection.posters import PosterLibrary
from mvs_index.companies.anilist_mappings import AniListMappingStore, ConfirmedStudioMapping
from mvs_index.companies.anilist_studios import AniListStudioCatalog
from mvs_index.companies.draft import CompanyError, CompanyNotFound
from mvs_index.db.models import AdminAuditLog

MAX_ID = 2_147_483_647


class ConfirmMappingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anilist_studio_id: int = Field(ge=1, le=MAX_ID, strict=True)
    symbol: str = Field(min_length=1, max_length=32)
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_explicit_confirmation(cls, value: Any) -> Any:
        if value is not True:
            raise ValueError("Explicit admin confirmation is required")
        return value


def _mapping_payload(mapping: ConfirmedStudioMapping) -> dict[str, object]:
    return {
        "id": mapping.id,
        "anilist_studio_id": mapping.anilist_studio_id,
        "studio_name": mapping.studio_name,
        "symbol": mapping.symbol,
        "company_name": mapping.company_name,
    }


def _raise(exc: CompanyError) -> HTTPException:
    code = status.HTTP_404_NOT_FOUND if isinstance(exc, CompanyNotFound) else 400
    return HTTPException(status_code=code, detail=str(exc))


def register_anilist_studio_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    require_admin_gateway: Callable[..., Any],
    require_session: Callable[[Request], None],
    require_csrf: Callable[[Request], None],
    posters: PosterLibrary,
) -> None:
    catalog = AniListStudioCatalog()
    mappings = AniListMappingStore(catalog=catalog)

    @app.get("/api/v1/studios/{studio_id}")
    async def get_studio(
        studio_id: int = Path(ge=1, le=MAX_ID),
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, object]:
        studio = await catalog.get_studio(session, studio_id)
        if studio is None:
            raise HTTPException(status_code=404, detail="Studio not found")
        return {
            "anilist_id": studio.anilist_id,
            "name": studio.name,
            "titles": [
                {
                    "id": title.id,
                    "kind": title.kind,
                    "name_en": title.name_en,
                    "name_uk": title.name_uk,
                    "poster_url": visible_poster_url(title.poster_path, posters),
                    "is_main": title.is_main,
                }
                for title in studio.titles
            ],
        }

    @app.get("/api/v1/admin/anilist-studio-tickers")
    async def admin_overview(
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_session(request)
        return await mappings.admin_overview(session)

    @app.post("/api/v1/admin/anilist-studio-tickers")
    async def admin_confirm(
        body: ConfirmMappingBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        try:
            mapping = await mappings.confirm(session, body.anilist_studio_id, body.symbol)
        except CompanyError as exc:
            await session.rollback()
            raise _raise(exc) from exc
        session.add(
            AdminAuditLog(
                action="anilist_studio_map",
                detail=f"{mapping.id}:{mapping.anilist_studio_id}:{mapping.symbol}",
            )
        )
        await session.commit()
        return _mapping_payload(mapping)

    @app.delete("/api/v1/admin/anilist-studio-tickers/{mapping_id}")
    async def admin_remove(
        request: Request,
        mapping_id: int = Path(ge=1, le=MAX_ID),
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        try:
            mapping = await mappings.remove(session, mapping_id)
        except CompanyError as exc:
            await session.rollback()
            raise _raise(exc) from exc
        session.add(
            AdminAuditLog(
                action="anilist_studio_unmap",
                detail=f"{mapping.id}:{mapping.anilist_studio_id}:{mapping.symbol}",
            )
        )
        await session.commit()
        return _mapping_payload(mapping)
