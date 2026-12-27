"""Public calendar reads and loopback admin calendar writes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mentions import visible_poster_url
from mvs_index.calendar.draft import CalendarDraft, CalendarError, CalendarNotFound
from mvs_index.calendar.payloads import calendar_event_payload
from mvs_index.calendar.store import CalendarStore, StoredCalendarEvent
from mvs_index.calendar.week import parse_date_window
from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.models import AdminAuditLog
from mvs_index.sources.reader import SupplementalReader


class CalendarEventBody(BaseModel):
    event_date: date
    kind: str = Field(min_length=1, max_length=32)
    title_en: str = Field(min_length=1, max_length=300)
    title_uk: str | None = Field(default=None, max_length=300)
    symbol: str | None = Field(default=None, max_length=32)
    title_id: int | None = Field(default=None, ge=1)


def register_calendar_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    require_admin_gateway: Callable[..., Any],
    require_session: Callable[[Request], None],
    require_csrf: Callable[[Request], None],
    posters: PosterLibrary,
    enabled_sources: frozenset[str] = frozenset(),
) -> None:
    store = CalendarStore()
    supplemental = SupplementalReader(enabled_sources)

    def event_payload(event: StoredCalendarEvent) -> dict[str, object]:
        return calendar_event_payload(
            event,
            poster_url=visible_poster_url(event.poster_path, posters),
        )

    def draft_from_body(body: CalendarEventBody) -> CalendarDraft:
        try:
            return CalendarDraft.from_fields(
                event_date=body.event_date,
                kind=body.kind,
                title_en=body.title_en,
                title_uk=body.title_uk,
                symbol=body.symbol,
                title_id=body.title_id,
            )
        except CalendarError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def raise_calendar_error(exc: CalendarError) -> None:
        if isinstance(exc, CalendarNotFound):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.get("/api/v1/calendar")
    async def list_calendar(
        session: AsyncSession = Depends(db_session),
        start: date | None = Query(default=None, alias="from"),
        end: date | None = Query(default=None, alias="to"),
    ) -> dict[str, object]:
        try:
            window_start, window_end = parse_date_window(start, end)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        events = await store.list_events(session, start=window_start, end=window_end)
        events = await supplemental.calendar_events(
            session, events, start=window_start, end=window_end
        )
        payload: dict[str, object] = {
            "as_of": datetime.now(UTC).isoformat(),
            "items": [event_payload(event) for event in events],
        }
        if window_start is not None and window_end is not None:
            payload["from"] = window_start.isoformat()
            payload["to"] = window_end.isoformat()
        return payload

    @app.get("/api/v1/admin/calendar")
    async def admin_list_calendar(
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_session(request)
        events = await store.list_events(session)
        return {"items": [event_payload(event) for event in events]}

    @app.get("/api/v1/admin/calendar/options")
    async def admin_calendar_options(
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_session(request)
        tickers = await store.list_tickers(session)
        titles = await store.list_titles(session)
        return {
            "tickers": [
                {"symbol": ticker.symbol, "name_en": ticker.name_en, "name_uk": ticker.name_uk}
                for ticker in tickers
            ],
            "titles": [
                {
                    "id": title.id,
                    "kind": title.kind,
                    "name_en": title.name_en,
                    "name_uk": title.name_uk,
                }
                for title in titles
            ],
        }

    @app.post("/api/v1/admin/calendar")
    async def admin_create_calendar(
        body: CalendarEventBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = draft_from_body(body)
        try:
            stored = await store.create(session, draft)
        except CalendarError as exc:
            await session.rollback()
            raise_calendar_error(exc)
            raise
        session.add(
            AdminAuditLog(
                action="calendar_create",
                detail=f"{stored.id}:{stored.event_date.isoformat()}:{stored.kind}",
            )
        )
        await session.commit()
        return event_payload(stored)

    @app.put("/api/v1/admin/calendar/{event_id}")
    async def admin_update_calendar(
        event_id: int,
        body: CalendarEventBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = draft_from_body(body)
        try:
            stored = await store.update(session, event_id, draft)
        except CalendarError as exc:
            await session.rollback()
            raise_calendar_error(exc)
            raise
        session.add(
            AdminAuditLog(
                action="calendar_update",
                detail=f"{stored.id}:{stored.event_date.isoformat()}:{stored.kind}",
            )
        )
        await session.commit()
        return event_payload(stored)
