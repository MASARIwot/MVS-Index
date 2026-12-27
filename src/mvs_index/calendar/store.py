"""Persist calendar events from admin writes and collected public dates."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.draft import CalendarDraft, CalendarError, CalendarNotFound
from mvs_index.db.models import CalendarEvent, Ticker, Title


@dataclass(frozen=True)
class StoredCalendarEvent:
    id: int
    event_date: date
    kind: str
    title_en: str
    title_uk: str
    title_id: int | None
    related_title: str | None
    related_title_uk: str | None
    ticker_id: int | None
    symbol: str | None
    poster_path: str | None = None
    source: str | None = None
    source_name: str | None = None
    source_url: str | None = None


class CalendarStore:
    """Reads and writes stored calendar events. Does not invent dates or titles."""

    async def list_events(
        self,
        session: AsyncSession,
        *,
        start: date | None = None,
        end: date | None = None,
    ) -> list[StoredCalendarEvent]:
        statement = (
            select(
                CalendarEvent,
                Title.name_en,
                Title.name_uk,
                Title.poster_path,
                Ticker.symbol,
            )
            .outerjoin(Title, Title.id == CalendarEvent.title_id)
            .outerjoin(Ticker, Ticker.id == CalendarEvent.ticker_id)
            .order_by(CalendarEvent.event_date, CalendarEvent.id)
        )
        if start is not None:
            statement = statement.where(CalendarEvent.event_date >= start)
        if end is not None:
            statement = statement.where(CalendarEvent.event_date <= end)
        rows = (await session.execute(statement)).all()
        return [
            self._stored(event, related_en, related_uk, poster_path, symbol)
            for event, related_en, related_uk, poster_path, symbol in rows
        ]

    async def get_event(self, session: AsyncSession, event_id: int) -> StoredCalendarEvent | None:
        row = (
            await session.execute(
                select(
                    CalendarEvent,
                    Title.name_en,
                    Title.name_uk,
                    Title.poster_path,
                    Ticker.symbol,
                )
                .outerjoin(Title, Title.id == CalendarEvent.title_id)
                .outerjoin(Ticker, Ticker.id == CalendarEvent.ticker_id)
                .where(CalendarEvent.id == event_id)
            )
        ).one_or_none()
        if row is None:
            return None
        event, related_en, related_uk, poster_path, symbol = row
        return self._stored(event, related_en, related_uk, poster_path, symbol)

    async def create(self, session: AsyncSession, draft: CalendarDraft) -> StoredCalendarEvent:
        title_id, ticker_id = await self._resolve_relations(session, draft)
        event = CalendarEvent(
            title_id=title_id,
            ticker_id=ticker_id,
            event_date=draft.event_date,
            kind=draft.kind,
            label_en=draft.title_en,
            label_uk=draft.title_uk,
        )
        session.add(event)
        await session.flush()
        stored = await self.get_event(session, event.id)
        if stored is None:
            raise CalendarError("Calendar event was not stored")
        return stored

    async def update(
        self,
        session: AsyncSession,
        event_id: int,
        draft: CalendarDraft,
    ) -> StoredCalendarEvent:
        event = await session.get(CalendarEvent, event_id)
        if event is None:
            raise CalendarNotFound("Calendar event not found")
        title_id, ticker_id = await self._resolve_relations(session, draft)
        event.title_id = title_id
        event.ticker_id = ticker_id
        event.event_date = draft.event_date
        event.kind = draft.kind
        event.label_en = draft.title_en
        event.label_uk = draft.title_uk
        await session.flush()
        stored = await self.get_event(session, event.id)
        if stored is None:
            raise CalendarError("Calendar event was not stored")
        return stored

    async def upsert_collected(
        self,
        session: AsyncSession,
        *,
        source: str,
        external_id: str,
        event_date: date,
        kind: str,
        title_en: str,
        title_uk: str,
        title_id: int | None,
    ) -> CalendarEvent:
        """Insert or refresh one collected event. Admin ticker links stay in place."""
        existing = await session.scalar(
            select(CalendarEvent).where(
                CalendarEvent.source == source,
                CalendarEvent.external_id == external_id,
            )
        )
        if existing is None:
            event = CalendarEvent(
                title_id=title_id,
                event_date=event_date,
                kind=kind,
                label_en=title_en,
                label_uk=title_uk,
                source=source,
                external_id=external_id,
            )
            session.add(event)
            await session.flush()
            return event
        existing.title_id = title_id
        existing.event_date = event_date
        existing.kind = kind
        existing.label_en = title_en
        existing.label_uk = title_uk
        await session.flush()
        return existing

    async def delete_missing_upcoming(
        self,
        session: AsyncSession,
        *,
        source: str,
        today: date,
        keep_external_ids: set[str],
    ) -> None:
        """Drop collected upcoming rows the source no longer lists. Past rows stay."""
        statement = delete(CalendarEvent).where(
            CalendarEvent.source == source,
            CalendarEvent.event_date >= today,
        )
        if keep_external_ids:
            statement = statement.where(CalendarEvent.external_id.not_in(keep_external_ids))
        await session.execute(statement)

    async def list_tickers(self, session: AsyncSession) -> list[Ticker]:
        result = await session.execute(select(Ticker).order_by(Ticker.symbol))
        return list(result.scalars().all())

    async def list_titles(self, session: AsyncSession) -> list[Title]:
        result = await session.execute(select(Title).order_by(Title.name_en, Title.id))
        return list(result.scalars().all())

    async def _resolve_relations(
        self,
        session: AsyncSession,
        draft: CalendarDraft,
    ) -> tuple[int | None, int | None]:
        title_id = draft.title_id
        ticker_id = None
        if title_id is not None:
            title = await session.get(Title, title_id)
            if title is None:
                raise CalendarError("Related title was not found")
        if draft.symbol is not None:
            ticker = await session.scalar(select(Ticker).where(Ticker.symbol == draft.symbol))
            if ticker is None:
                raise CalendarError("Related ticker was not found")
            ticker_id = ticker.id
        return title_id, ticker_id

    def _stored(
        self,
        event: CalendarEvent,
        related_en: str | None,
        related_uk: str | None,
        poster_path: str | None,
        symbol: str | None,
    ) -> StoredCalendarEvent:
        return StoredCalendarEvent(
            id=event.id,
            event_date=event.event_date,
            kind=event.kind,
            title_en=event.label_en,
            title_uk=event.label_uk,
            title_id=event.title_id,
            related_title=related_en,
            related_title_uk=related_uk,
            ticker_id=event.ticker_id,
            symbol=symbol,
            poster_path=poster_path,
        )
