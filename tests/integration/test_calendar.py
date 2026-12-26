import os
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from tests.unit.test_posters import JPEG_BYTES

from mvs_index.api.app import create_app
from mvs_index.calendar.draft import CalendarDraft
from mvs_index.calendar.store import CalendarStore
from mvs_index.collection.posters import PosterLibrary
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import CalendarEvent, Title
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

TEST_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "test-admin-password")


async def _csrf(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.get("/api/v1/admin/csrf", headers=headers)
    assert response.status_code == 200
    return response.json()["csrf_token"]


async def _sign_in(client: AsyncClient, headers: dict[str, str]) -> str:
    token = await _csrf(client, headers)
    login = await client.post(
        "/api/v1/admin/login",
        headers={**headers, "X-CSRF-Token": token},
        json={"password": TEST_ADMIN_PASSWORD},
    )
    assert login.status_code == 200
    return token


async def _reset_calendar(session) -> Title:
    await session.execute(delete(CalendarEvent))
    await session.commit()
    await seed_collection_defaults(session)
    title = await session.scalar(
        select(Title).where(Title.kind == "anime", Title.external_id == "cal-1")
    )
    if title is None:
        title = Title(
            kind="anime",
            name_en="Example Anime",
            name_uk="Приклад аніме",
            external_id="cal-1",
        )
        session.add(title)
        await session.commit()
        await session.refresh(title)
    return title


@pytest.mark.asyncio
async def test_empty_calendar_is_valid(api_client: AsyncClient) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_calendar(session)

    response = await api_client.get("/api/v1/calendar")
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == []
    assert "as_of" in body


@pytest.mark.asyncio
async def test_store_keeps_date_kind_title_and_optional_relations(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    store = CalendarStore()
    async with factory() as session:
        title = await _reset_calendar(session)
        created = await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 4, 5),
                kind="premiere",
                title_en="Season premiere",
                title_uk="Прем'єра сезону",
                symbol="7974.T",
                title_id=title.id,
            ),
        )
        await session.commit()
        listed = await store.list_events(session)
        row = await session.get(CalendarEvent, created.id)
    await dispose_engine()

    assert row is not None
    assert row.event_date == date(2026, 4, 5)
    assert row.kind == "premiere"
    assert row.label_en == "Season premiere"
    assert row.ticker_id is not None
    assert row.title_id == title.id
    assert listed[0].symbol == "7974.T"
    assert listed[0].related_title == "Example Anime"
    assert listed[0].poster_path is None


@pytest.mark.asyncio
async def test_admin_creates_and_edits_then_public_reads(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        title = await _reset_calendar(session)
        title_id = title.id

    token = await _sign_in(api_client, admin_headers)
    created = await api_client.post(
        "/api/v1/admin/calendar",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={
            "event_date": "2026-04-05",
            "kind": "premiere",
            "title_en": "Season premiere",
            "title_uk": "Прем'єра сезону",
            "symbol": "7974.T",
            "title_id": title_id,
        },
    )
    assert created.status_code == 200
    event_id = created.json()["id"]

    edited = await api_client.put(
        f"/api/v1/admin/calendar/{event_id}",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={
            "event_date": "2026-04-12",
            "kind": "season_finale",
            "title_en": "Season finale",
            "title_uk": "Фінал сезону",
            "symbol": "6758.T",
            "title_id": title_id,
        },
    )
    assert edited.status_code == 200
    assert edited.json()["kind"] == "season_finale"
    assert edited.json()["event_date"] == "2026-04-12"
    assert edited.json()["symbol"] == "6758.T"

    public = await api_client.get("/api/v1/calendar")
    assert public.status_code == 200
    items = public.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == event_id
    assert items[0]["title_en"] == "Season finale"
    assert items[0]["related_title"] == "Example Anime"
    assert items[0]["symbol"] == "6758.T"
    assert items[0]["poster_url"] is None

    admin_list = await api_client.get("/api/v1/admin/calendar", headers=admin_headers)
    assert admin_list.status_code == 200
    assert admin_list.json()["items"][0]["id"] == event_id


@pytest.mark.asyncio
async def test_admin_calendar_writes_need_session_csrf_and_gateway(
    api_client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    hidden = await api_client.get("/api/v1/admin/calendar")
    assert hidden.status_code == 404
    public_write = await api_client.post(
        "/api/v1/admin/calendar",
        json={
            "event_date": "2026-04-05",
            "kind": "premiere",
            "title_en": "Should stay hidden",
        },
    )
    assert public_write.status_code == 404

    token = await _csrf(api_client, admin_headers)
    unsigned = await api_client.post(
        "/api/v1/admin/calendar",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={
            "event_date": "2026-04-05",
            "kind": "premiere",
            "title_en": "Needs a session",
        },
    )
    assert unsigned.status_code == 401

    await _sign_in(api_client, admin_headers)
    missing_csrf = await api_client.post(
        "/api/v1/admin/calendar",
        headers=admin_headers,
        json={
            "event_date": "2026-04-05",
            "kind": "premiere",
            "title_en": "Needs CSRF",
        },
    )
    assert missing_csrf.status_code == 403


@pytest.mark.asyncio
async def test_unknown_related_ticker_or_title_is_rejected(
    api_client: AsyncClient,
    admin_headers: dict[str, str],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_calendar(session)

    token = await _sign_in(api_client, admin_headers)
    unknown_ticker = await api_client.post(
        "/api/v1/admin/calendar",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={
            "event_date": "2026-04-05",
            "kind": "game_release",
            "title_en": "Unknown ticker",
            "symbol": "NOPE",
        },
    )
    assert unknown_ticker.status_code == 400
    unknown_title = await api_client.post(
        "/api/v1/admin/calendar",
        headers={**admin_headers, "X-CSRF-Token": token},
        json={
            "event_date": "2026-04-05",
            "kind": "studio_announcement",
            "title_en": "Unknown title",
            "title_id": 999999,
        },
    )
    assert unknown_title.status_code == 400
    public = await api_client.get("/api/v1/calendar")
    assert public.json()["items"] == []


@pytest.mark.asyncio
async def test_calendar_kind_constraint_is_enforced(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await _reset_calendar(session)
        session.add(
            CalendarEvent(
                event_date=date(2026, 4, 5),
                kind="earnings",
                label_en="Not allowed",
                label_uk="Not allowed",
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()
        remaining = (await session.execute(select(CalendarEvent))).scalars().all()
    await dispose_engine()
    assert remaining == []


@pytest.mark.asyncio
async def test_public_calendar_returns_stored_poster_only_when_file_exists(
    settings: Settings, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POSTER_DIR", str(tmp_path))
    settings = Settings()
    library = PosterLibrary(tmp_path)
    library.save("21", JPEG_BYTES)

    init_engine(settings)
    factory = get_session_factory()
    store = CalendarStore()
    async with factory() as session:
        await _reset_calendar(session)
        pictured = await session.scalar(
            select(Title).where(Title.kind == "anime", Title.external_id == "poster-cal-21")
        )
        if pictured is None:
            pictured = Title(
                kind="anime",
                name_en="Has poster",
                name_uk="Has poster",
                external_id="poster-cal-21",
            )
            session.add(pictured)
        pictured.poster_path = "/posters/21.jpg"
        missing = await session.scalar(
            select(Title).where(Title.kind == "anime", Title.external_id == "poster-cal-99")
        )
        if missing is None:
            missing = Title(
                kind="anime",
                name_en="No poster file",
                name_uk="No poster file",
                external_id="poster-cal-99",
            )
            session.add(missing)
        missing.poster_path = "/posters/99.jpg"
        await session.flush()
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 12, 23),
                kind="premiere",
                title_en="Has poster",
                title_id=pictured.id,
            ),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 12, 24),
                kind="season_finale",
                title_en="No poster file",
                title_id=missing.id,
            ),
        )
        await session.commit()

    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        public = await client.get("/api/v1/calendar")
    await dispose_engine()

    assert public.status_code == 200
    items = {item["title_en"]: item["poster_url"] for item in public.json()["items"]}
    assert items["Has poster"] == "/posters/21.jpg"
    assert items["No poster file"] is None


@pytest.mark.asyncio
async def test_calendar_date_window_returns_only_stored_events_in_range(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    store = CalendarStore()
    async with factory() as session:
        await _reset_calendar(session)
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 12, 20),
                kind="premiere",
                title_en="Previous Sunday",
            ),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 12, 23),
                kind="premiere",
                title_en="Week premiere",
            ),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 12, 27),
                kind="season_finale",
                title_en="Week finale",
            ),
        )
        await store.create(
            session,
            CalendarDraft.from_fields(
                event_date=date(2026, 12, 28),
                kind="premiere",
                title_en="Next Monday",
            ),
        )
        await session.commit()

    window = await api_client.get(
        "/api/v1/calendar",
        params={"from": "2026-12-21", "to": "2026-12-27"},
    )
    assert window.status_code == 200
    body = window.json()
    assert body["from"] == "2026-12-21"
    assert body["to"] == "2026-12-27"
    assert [item["title_en"] for item in body["items"]] == ["Week premiere", "Week finale"]

    missing_end = await api_client.get("/api/v1/calendar", params={"from": "2026-12-21"})
    assert missing_end.status_code == 400
    reversed_window = await api_client.get(
        "/api/v1/calendar",
        params={"from": "2026-12-27", "to": "2026-12-21"},
    )
    assert reversed_window.status_code == 400
