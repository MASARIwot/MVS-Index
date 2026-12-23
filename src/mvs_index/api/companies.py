"""Public company-card reads and loopback admin mapping writes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.companies.draft import (
    CompanyError,
    CompanyNotFound,
    StudioDraft,
    StudioLinkDraft,
    TitleDraft,
    TitleLinkDraft,
)
from mvs_index.companies.payloads import (
    catalog_studio_payload,
    catalog_title_payload,
    company_card_payload,
    studio_link_payload,
    title_link_payload,
)
from mvs_index.companies.store import CompanyStore
from mvs_index.db.models import AdminAuditLog


class TitleBody(BaseModel):
    kind: str = Field(min_length=1, max_length=16)
    name_en: str = Field(min_length=1, max_length=200)
    name_uk: str | None = Field(default=None, max_length=200)
    external_id: str | None = Field(default=None, max_length=64)


class StudioBody(BaseModel):
    name_en: str = Field(min_length=1, max_length=200)
    name_uk: str | None = Field(default=None, max_length=200)


class TitleLinkBody(BaseModel):
    title_id: int = Field(ge=1)
    symbol: str = Field(min_length=1, max_length=32)


class StudioLinkBody(BaseModel):
    studio_id: int = Field(ge=1)
    symbol: str = Field(min_length=1, max_length=32)


def register_company_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    require_admin_gateway: Callable[..., Any],
    require_session: Callable[[Request], None],
    require_csrf: Callable[[Request], None],
) -> None:
    store = CompanyStore()

    def raise_company_error(exc: CompanyError) -> None:
        if isinstance(exc, CompanyNotFound):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def title_draft(body: TitleBody) -> TitleDraft:
        try:
            return TitleDraft.from_fields(
                kind=body.kind,
                name_en=body.name_en,
                name_uk=body.name_uk,
                external_id=body.external_id,
            )
        except CompanyError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def studio_draft(body: StudioBody) -> StudioDraft:
        try:
            return StudioDraft.from_fields(name_en=body.name_en, name_uk=body.name_uk)
        except CompanyError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def title_link_draft(body: TitleLinkBody) -> TitleLinkDraft:
        try:
            return TitleLinkDraft.from_fields(title_id=body.title_id, symbol=body.symbol)
        except CompanyError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def studio_link_draft(body: StudioLinkBody) -> StudioLinkDraft:
        try:
            return StudioLinkDraft.from_fields(studio_id=body.studio_id, symbol=body.symbol)
        except CompanyError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.get("/api/v1/companies")
    async def list_companies(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        cards = await store.list_cards(session)
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": [company_card_payload(card) for card in cards],
        }

    @app.get("/api/v1/companies/{symbol}")
    async def get_company(
        symbol: str,
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, object]:
        try:
            card = await store.get_card(session, symbol)
        except CompanyError as exc:
            raise_company_error(exc)
            raise
        payload = company_card_payload(card)
        payload["as_of"] = datetime.now(UTC).isoformat()
        return payload

    @app.get("/api/v1/admin/companies")
    async def admin_list_companies(
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_session(request)
        return {
            "tickers": [
                {"symbol": ticker.symbol, "name_en": ticker.name_en, "name_uk": ticker.name_uk}
                for ticker in await store.list_tickers(session)
            ],
            "titles": [catalog_title_payload(title) for title in await store.list_titles(session)],
            "studios": [
                catalog_studio_payload(studio) for studio in await store.list_studios(session)
            ],
            "title_links": [
                title_link_payload(link) for link in await store.list_title_links(session)
            ],
            "studio_links": [
                studio_link_payload(link) for link in await store.list_studio_links(session)
            ],
        }

    @app.post("/api/v1/admin/titles")
    async def admin_create_title(
        body: TitleBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = title_draft(body)
        try:
            stored = await store.create_title(session, draft)
        except CompanyError as exc:
            await session.rollback()
            raise_company_error(exc)
            raise
        session.add(AdminAuditLog(action="title_create", detail=f"{stored.id}:{stored.kind}"))
        await session.commit()
        return catalog_title_payload(stored)

    @app.post("/api/v1/admin/studios")
    async def admin_create_studio(
        body: StudioBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = studio_draft(body)
        stored = await store.create_studio(session, draft)
        session.add(AdminAuditLog(action="studio_create", detail=str(stored.id)))
        await session.commit()
        return catalog_studio_payload(stored)

    @app.post("/api/v1/admin/title-tickers")
    async def admin_map_title(
        body: TitleLinkBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = title_link_draft(body)
        try:
            stored = await store.map_title(session, draft)
        except CompanyError as exc:
            await session.rollback()
            raise_company_error(exc)
            raise
        session.add(
            AdminAuditLog(
                action="title_map",
                detail=f"{stored.id}:{stored.title_id}:{stored.symbol}",
            )
        )
        await session.commit()
        return title_link_payload(stored)

    @app.delete("/api/v1/admin/title-tickers/{link_id}")
    async def admin_unmap_title(
        link_id: int,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        try:
            stored = await store.unmap_title(session, link_id)
        except CompanyError as exc:
            await session.rollback()
            raise_company_error(exc)
            raise
        session.add(AdminAuditLog(action="title_unmap", detail=f"{stored.id}:{stored.symbol}"))
        await session.commit()
        return title_link_payload(stored)

    @app.post("/api/v1/admin/studio-tickers")
    async def admin_map_studio(
        body: StudioLinkBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = studio_link_draft(body)
        try:
            stored = await store.map_studio(session, draft)
        except CompanyError as exc:
            await session.rollback()
            raise_company_error(exc)
            raise
        session.add(
            AdminAuditLog(
                action="studio_map",
                detail=f"{stored.id}:{stored.studio_id}:{stored.symbol}",
            )
        )
        await session.commit()
        return studio_link_payload(stored)

    @app.delete("/api/v1/admin/studio-tickers/{link_id}")
    async def admin_unmap_studio(
        link_id: int,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        try:
            stored = await store.unmap_studio(session, link_id)
        except CompanyError as exc:
            await session.rollback()
            raise_company_error(exc)
            raise
        session.add(AdminAuditLog(action="studio_unmap", detail=f"{stored.id}:{stored.symbol}"))
        await session.commit()
        return studio_link_payload(stored)
