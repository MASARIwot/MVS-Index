from datetime import UTC, date, datetime

import pytest
from sqlalchemy import delete, select
from tests.unit.fakes import FakeCalendarDateProvider

from mvs_index.calendar.draft import CalendarDraft
from mvs_index.calendar.kinds import PREMIERE, SEASON_FINALE
from mvs_index.calendar.store import CalendarStore
from mvs_index.collection.calendar import CalendarCollector
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.ports import CalendarDate
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import CalendarEvent, ServiceStatus, Title
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

TODAY = date(2026, 12, 23)
CLOCK = FrozenClock(datetime(2026, 12, 23, 8, 0, tzinfo=UTC))
LATER_CLOCK = FrozenClock(datetime(2026, 12, 23, 14, 0, tzinfo=UTC))
PREMIERE_DATE = CalendarDate(219548, date(2026, 12, 27), PREMIERE, "Spirit Circle")
FINALE_DATE = CalendarDate(195604, date(2026, 12, 26), SEASON_FINALE, "Black Clover Season 2")
IMMEDIATE = 0


async def _reset_calendar(session) -> None:
    await session.execute(delete(CalendarEvent))
    status = await session.get(ServiceStatus, "calendar")
    if status is not None:
        await session.delete(status)
    await session.commit()


@pytest.mark.asyncio
async def test_calendar_collector_stores_published_dates_once(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeCalendarDateProvider([PREMIERE_DATE, FINALE_DATE])

    async with factory() as session:
        await _reset_calendar(session)
        first = await CalendarCollector(provider, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        second = await CalendarCollector(provider, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        rows = (
            await session.execute(select(CalendarEvent).order_by(CalendarEvent.event_date))
        ).scalars().all()
        titles = (
            await session.execute(
                select(Title).where(Title.external_id.in_(("219548", "195604")))
            )
        ).scalars().all()

    await dispose_engine()

    assert first == "calendar:2:failed:0"
    assert second == "calendar:2:failed:0"
    assert [(row.event_date, row.kind, row.label_en, row.source) for row in rows] == [
        (date(2026, 12, 26), SEASON_FINALE, "Black Clover Season 2", "anilist"),
        (date(2026, 12, 27), PREMIERE, "Spirit Circle", "anilist"),
    ]
    assert {title.external_id for title in titles} == {"219548", "195604"}
    assert provider.calls == [TODAY, TODAY]


@pytest.mark.asyncio
async def test_calendar_collector_updates_a_moved_published_date(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    first_provider = FakeCalendarDateProvider([PREMIERE_DATE])
    moved = CalendarDate(219548, date(2027, 1, 3), PREMIERE, "Spirit Circle")
    second_provider = FakeCalendarDateProvider([moved])

    async with factory() as session:
        await _reset_calendar(session)
        await CalendarCollector(first_provider, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        await CalendarCollector(second_provider, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        rows = (await session.execute(select(CalendarEvent))).scalars().all()

    await dispose_engine()

    assert len(rows) == 1
    assert rows[0].event_date == date(2027, 1, 3)
    assert rows[0].external_id == "219548:premiere"


@pytest.mark.asyncio
async def test_calendar_collector_keeps_admin_rows_and_drops_missing_upcoming(
    settings: Settings,
) -> None:
    init_engine(settings)
    factory = get_session_factory()
    store = CalendarStore()
    first_provider = FakeCalendarDateProvider([PREMIERE_DATE, FINALE_DATE])
    later_provider = FakeCalendarDateProvider([FINALE_DATE])

    async with factory() as session:
        await _reset_calendar(session)
        admin = await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 12, 28),
                kind="studio_announcement",
                title_en="Studio note",
            ),
        )
        await session.commit()
        await CalendarCollector(first_provider, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        await CalendarCollector(later_provider, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        rows = (
            await session.execute(select(CalendarEvent).order_by(CalendarEvent.id))
        ).scalars().all()

    await dispose_engine()

    kinds = {(row.kind, row.label_en, row.source) for row in rows}
    assert ("studio_announcement", "Studio note", None) in kinds
    assert ("season_finale", "Black Clover Season 2", "anilist") in kinds
    assert ("premiere", "Spirit Circle", "anilist") not in kinds
    assert any(row.id == admin.id for row in rows)


@pytest.mark.asyncio
async def test_failed_calendar_source_stores_nothing_new(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    stored = FakeCalendarDateProvider([PREMIERE_DATE])
    failed = FakeCalendarDateProvider([], fail=True)

    async with factory() as session:
        await _reset_calendar(session)
        await CalendarCollector(stored, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        result = await CalendarCollector(failed, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        rows = (await session.execute(select(CalendarEvent))).scalars().all()

    await dispose_engine()

    assert result == "calendar:0:failed:1"
    assert len(rows) == 1
    assert rows[0].label_en == "Spirit Circle"


@pytest.mark.asyncio
async def test_empty_calendar_source_leaves_the_public_list_empty(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeCalendarDateProvider([])

    async with factory() as session:
        await _reset_calendar(session)
        result = await CalendarCollector(provider, CLOCK, interval_seconds=IMMEDIATE).collect(session)
        listed = await CalendarStore().list_events(session)

    await dispose_engine()

    assert result == "calendar:0:failed:0"
    assert listed == []


@pytest.mark.asyncio
async def test_calendar_collector_waits_for_its_own_interval(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeCalendarDateProvider([PREMIERE_DATE])

    async with factory() as session:
        await _reset_calendar(session)
        first = await CalendarCollector(provider, CLOCK).collect(session)
        skipped = await CalendarCollector(provider, CLOCK).collect(session)
        refreshed = await CalendarCollector(provider, LATER_CLOCK).collect(session)
        status = await session.get(ServiceStatus, "calendar")

    await dispose_engine()

    assert first == "calendar:1:failed:0"
    assert skipped == "calendar:skipped"
    assert refreshed == "calendar:1:failed:0"
    assert provider.calls == [TODAY, TODAY]
    assert status is not None
    assert status.detail == "calendar:1:failed:0"
    assert settings.calendar_interval_seconds == 21600
    assert settings.worker_interval_seconds == 30
