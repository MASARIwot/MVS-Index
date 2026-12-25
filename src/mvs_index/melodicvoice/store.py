"""Persist MelodicVoice stories. Public reads see published rows only."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import MelodicVoiceStory
from mvs_index.melodicvoice.draft import STATUS_DRAFT, STATUS_PUBLISHED, StoryDraft, StoryNotFound


@dataclass(frozen=True)
class StoredStory:
    id: int
    title: str
    body: str
    status: str
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class StoryStore:
    """Reads and writes MelodicVoice stories. Does not invent story text."""

    async def list_published(self, session: AsyncSession) -> list[StoredStory]:
        rows = (
            await session.execute(
                select(MelodicVoiceStory)
                .where(MelodicVoiceStory.status == STATUS_PUBLISHED)
                .order_by(MelodicVoiceStory.published_at.desc(), MelodicVoiceStory.id.desc())
            )
        ).scalars().all()
        return [self._stored(row) for row in rows]

    async def list_all(self, session: AsyncSession) -> list[StoredStory]:
        rows = (
            await session.execute(
                select(MelodicVoiceStory).order_by(
                    MelodicVoiceStory.updated_at.desc(),
                    MelodicVoiceStory.id.desc(),
                )
            )
        ).scalars().all()
        return [self._stored(row) for row in rows]

    async def get_published(self, session: AsyncSession, story_id: int) -> StoredStory | None:
        row = await session.get(MelodicVoiceStory, story_id)
        if row is None or row.status != STATUS_PUBLISHED:
            return None
        return self._stored(row)

    async def create(self, session: AsyncSession, draft: StoryDraft) -> StoredStory:
        now = datetime.now(UTC)
        row = MelodicVoiceStory(
            title=draft.title,
            body=draft.body,
            status=STATUS_DRAFT,
            published_at=None,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        await session.flush()
        return self._stored(row)

    async def update(self, session: AsyncSession, story_id: int, draft: StoryDraft) -> StoredStory:
        row = await self._require(session, story_id)
        row.title = draft.title
        row.body = draft.body
        row.updated_at = datetime.now(UTC)
        await session.flush()
        return self._stored(row)

    async def publish(self, session: AsyncSession, story_id: int) -> StoredStory:
        row = await self._require(session, story_id)
        now = datetime.now(UTC)
        row.status = STATUS_PUBLISHED
        if row.published_at is None:
            row.published_at = now
        row.updated_at = now
        await session.flush()
        return self._stored(row)

    async def unpublish(self, session: AsyncSession, story_id: int) -> StoredStory:
        row = await self._require(session, story_id)
        row.status = STATUS_DRAFT
        row.updated_at = datetime.now(UTC)
        await session.flush()
        return self._stored(row)

    async def _require(self, session: AsyncSession, story_id: int) -> MelodicVoiceStory:
        row = await session.get(MelodicVoiceStory, story_id)
        if row is None:
            raise StoryNotFound("Story not found")
        return row

    def _stored(self, row: MelodicVoiceStory) -> StoredStory:
        return StoredStory(
            id=row.id,
            title=row.title,
            body=row.body,
            status=row.status,
            published_at=row.published_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
