"""Public MelodicVoice reads and loopback admin story writes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import AdminAuditLog
from mvs_index.melodicvoice.draft import (
    MAX_BODY_LENGTH,
    MAX_TITLE_LENGTH,
    StoryDraft,
    StoryError,
    StoryNotFound,
)
from mvs_index.melodicvoice.payloads import (
    admin_story_payload,
    public_story_payload,
    public_story_summary,
)
from mvs_index.melodicvoice.store import StoryStore


class StoryBody(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_TITLE_LENGTH)
    body: str = Field(min_length=1, max_length=MAX_BODY_LENGTH)


def register_melodicvoice_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    require_admin_gateway: Callable[..., Any],
    require_session: Callable[[Request], None],
    require_csrf: Callable[[Request], None],
) -> None:
    store = StoryStore()

    def draft_from_body(body: StoryBody) -> StoryDraft:
        try:
            return StoryDraft.from_fields(title=body.title, body=body.body)
        except StoryError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    def raise_story_error(exc: StoryError) -> None:
        if isinstance(exc, StoryNotFound):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.get("/api/v1/melodicvoice")
    async def list_stories(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        stories = await store.list_published(session)
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": [public_story_summary(story) for story in stories],
        }

    @app.get("/api/v1/melodicvoice/{story_id}")
    async def get_story(
        story_id: int,
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, object]:
        story = await store.get_published(session, story_id)
        if story is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Story not found")
        payload = public_story_payload(story)
        payload["as_of"] = datetime.now(UTC).isoformat()
        return payload

    @app.get("/api/v1/admin/melodicvoice")
    async def admin_list_stories(
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_session(request)
        stories = await store.list_all(session)
        return {"items": [admin_story_payload(story) for story in stories]}

    @app.post("/api/v1/admin/melodicvoice")
    async def admin_create_story(
        body: StoryBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = draft_from_body(body)
        stored = await store.create(session, draft)
        session.add(AdminAuditLog(action="melodicvoice_create", detail=str(stored.id)))
        await session.commit()
        return admin_story_payload(stored)

    @app.put("/api/v1/admin/melodicvoice/{story_id}")
    async def admin_update_story(
        story_id: int,
        body: StoryBody,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        draft = draft_from_body(body)
        try:
            stored = await store.update(session, story_id, draft)
        except StoryError as exc:
            await session.rollback()
            raise_story_error(exc)
            raise
        session.add(AdminAuditLog(action="melodicvoice_update", detail=str(stored.id)))
        await session.commit()
        return admin_story_payload(stored)

    @app.post("/api/v1/admin/melodicvoice/{story_id}/publish")
    async def admin_publish_story(
        story_id: int,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        try:
            stored = await store.publish(session, story_id)
        except StoryError as exc:
            await session.rollback()
            raise_story_error(exc)
            raise
        session.add(AdminAuditLog(action="melodicvoice_publish", detail=str(stored.id)))
        await session.commit()
        return admin_story_payload(stored)

    @app.post("/api/v1/admin/melodicvoice/{story_id}/unpublish")
    async def admin_unpublish_story(
        story_id: int,
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_csrf(request)
        require_session(request)
        try:
            stored = await store.unpublish(session, story_id)
        except StoryError as exc:
            await session.rollback()
            raise_story_error(exc)
            raise
        session.add(AdminAuditLog(action="melodicvoice_unpublish", detail=str(stored.id)))
        await session.commit()
        return admin_story_payload(stored)
