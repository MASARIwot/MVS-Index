from datetime import timedelta

import pytest
from sqlalchemy import select, update
from tests.integration import test_title_details
from tests.integration.test_title_details import details

from mvs_index.collection.anilist_details import STORED_DETAIL_FIELDS, AniListDetailsProvider
from mvs_index.collection.title_details import TitleDetailsStore
from mvs_index.collection.title_details_completeness import TitleDetailsCompleteness
from mvs_index.db.models import ServiceStatus, TitleDetails

pytestmark = pytest.mark.integration
h = test_title_details.h


async def make_legacy(h, title_ids: list[int]) -> None:
    async with h.factory() as session:
        await session.execute(
            update(TitleDetails)
            .where(TitleDetails.title_id.in_(title_ids))
            .values(
                collected_fields=[
                    field for field in STORED_DETAIL_FIELDS if field != "other_studios"
                ],
                other_studios=[],
                backfill_retry_at=None,
            )
        )
        await session.commit()


async def snapshot(h, title_id: int) -> dict:
    async with h.factory() as session:
        row = await session.get(TitleDetails, title_id)
        assert row is not None
        return {column.name: getattr(row, column.name) for column in TitleDetails.__table__.columns}


def metadata(row: dict) -> dict:
    return {
        key: value
        for key, value in row.items()
        if key not in {"next_refresh_at", "backfill_retry_at"}
    }


def with_company(media_id: int) -> dict:
    payload = details(media_id)
    payload["studios"]["edges"].append(
        {
            "isMain": False,
            "node": {"id": 20, "name": "KADOKAWA", "isAnimationStudio": False},
        }
    )
    return payload


async def test_backfill_uses_daily_batches_and_stops_when_complete(h, api_client) -> None:
    ids = list(range(1000, 1056))
    titles = [await h.add(media_id) for media_id in ids]
    for _ in range(3):
        await h.run()
    assert await h.run() == "anilist_details:skipped"

    # Leave one title complete to ensure only incomplete titles are requested.
    await make_legacy(h, titles[1:])
    h.overrides[ids[1]] = with_company(ids[1])
    h.requests.clear()
    h.clock.value += timedelta(hours=1)

    for _ in range(3):
        await h.run()
    assert [len(batch) for batch in h.requests] == [25, 25, 5]
    assert [media_id for batch in h.requests for media_id in batch] == ids[1:]

    async with h.factory() as session:
        rows = (await session.execute(select(TitleDetails))).scalars().all()
        assert all(set(row.collected_fields) == set(STORED_DETAIL_FIELDS) for row in rows)
        assert all(row.backfill_retry_at is None for row in rows)

    first = (await api_client.get(f"/api/v1/titles/{titles[1]}")).json()["details"]
    assert first["other_studios"] == [{"anilist_id": 20, "name": "KADOKAWA"}]
    empty = await snapshot(h, titles[2])
    assert empty["other_studios"] == []

    # Every run creates new collectors, as the worker does after a restart.
    for _ in range(2):
        assert await h.run() == "anilist_details:skipped"
    h.clock.value += timedelta(hours=22, minutes=59)
    assert await h.run() == "anilist_details:skipped"
    assert len(h.requests) == 3

    # The title that was already complete keeps its original daily schedule.
    h.clock.value += timedelta(minutes=1)
    assert await h.run() == "anilist_details:1:failed:0"
    assert h.requests[-1] == [ids[0]]

    h.clock.value += timedelta(hours=1)
    for _ in range(3):
        await h.run()
    assert [media_id for batch in h.requests[4:] for media_id in batch] == ids[1:]
    assert await h.run() == "anilist_details:skipped"


@pytest.mark.parametrize("failure", ["http", "graphql", "unexpected", "missing", "fields"])
async def test_failed_backfill_preserves_metadata_and_retries_later(h, monkeypatch, failure):
    title_id = await h.add(100)
    await h.run()
    await make_legacy(h, [title_id])
    before = await snapshot(h, title_id)
    h.clock.value += timedelta(hours=1)

    original = AniListDetailsProvider.details
    fail_unexpectedly = failure == "unexpected"

    async def unexpected(self, media_ids):
        nonlocal fail_unexpectedly
        if fail_unexpectedly:
            h.requests.append(list(media_ids))
            raise RuntimeError("unexpected failure")
        return await original(self, media_ids)

    monkeypatch.setattr(AniListDetailsProvider, "details", unexpected)

    if failure == "http":
        h.failure = (503, {})
    elif failure == "graphql":
        h.graphql_error = True
    elif failure == "missing":
        h.missing.add(100)
    else:
        payload = details(100)
        del payload["studios"]
        h.overrides[100] = payload

    assert await h.run() == "anilist_details:0:failed:1"
    failed = await snapshot(h, title_id)
    assert metadata(failed) == metadata(before)
    assert failed["backfill_retry_at"] == h.clock.value + timedelta(minutes=15)

    fail_unexpectedly = False
    h.failure = None
    h.graphql_error = False
    h.missing.clear()
    h.overrides[100] = with_company(100)

    h.clock.value += timedelta(minutes=14, seconds=59)
    assert await h.run() == "anilist_details:skipped"
    assert len(h.requests) == 2

    h.clock.value += timedelta(seconds=1)
    assert await h.run() == "anilist_details:1:failed:0"
    saved = await snapshot(h, title_id)
    assert saved["other_studios"] == [{"anilist_id": 20, "name": "KADOKAWA"}]
    assert saved["backfill_retry_at"] is None
    assert saved["next_refresh_at"] == h.clock.value + timedelta(days=1)
    assert await h.run() == "anilist_details:skipped"


async def test_partial_batch_saves_complete_titles_and_retries_only_the_rest(h) -> None:
    titles = [await h.add(media_id) for media_id in (100, 101, 102)]
    await h.run()
    await make_legacy(h, titles)
    before = await snapshot(h, titles[2])

    h.overrides[100] = with_company(100)
    h.missing.add(101)
    h.overrides[102] = details(102) | {"studios": {"edges": "invalid"}, "description": "Changed"}

    assert await h.run() == "anilist_details:1:failed:1"
    assert (await snapshot(h, titles[0]))["other_studios"] == [
        {"anilist_id": 20, "name": "KADOKAWA"}
    ]
    assert metadata(await snapshot(h, titles[2])) == metadata(before)

    h.missing.clear()
    h.overrides[102] = {key: None for key in details(102)} | {"id": 102}
    h.clock.value += timedelta(minutes=15)
    assert await h.run() == "anilist_details:2:failed:0"
    assert h.requests[-1] == [101, 102]

    # Explicit null values are valid AniList data and complete the backfill.
    assert (await snapshot(h, titles[2]))["collected_fields"] == list(STORED_DETAIL_FIELDS)
    assert await h.run() == "anilist_details:skipped"


@pytest.mark.parametrize(("header", "seconds"), [("120", 120), (None, 60)])
async def test_backfill_respects_shared_cooldown_and_retry_after(h, header, seconds) -> None:
    title_id = await h.add(100)
    await h.run()
    await make_legacy(h, [title_id])
    before = await snapshot(h, title_id)

    h.failure = (429, {} if header is None else {"Retry-After": header})
    assert await h.run() == "anilist_details:0:failed:1:rate_limited"
    assert await snapshot(h, title_id) == before
    async with h.factory() as session:
        cooldown = await session.get(ServiceStatus, "anilist_cooldown")
        assert cooldown is not None
        assert cooldown.last_seen_at == h.clock.value + timedelta(seconds=seconds)

    h.failure = None
    h.clock.value += timedelta(seconds=seconds - 1)
    for name in ("anilist_details", "anilist", "calendar", "episode_airings"):
        assert await h.run(name) == f"{name}:skipped"
    assert len(h.requests) == 2

    h.clock.value += timedelta(seconds=1)
    assert await h.run() == "anilist_details:1:failed:0"
    assert await h.run() == "anilist_details:skipped"


async def test_database_failure_rolls_back_backfill_and_retries(h, monkeypatch) -> None:
    titles = [await h.add(media_id) for media_id in (100, 101)]
    await h.run()
    await make_legacy(h, titles)
    before = [await snapshot(h, title_id) for title_id in titles]
    h.overrides = {media_id: with_company(media_id) for media_id in (100, 101)}

    original = TitleDetailsStore.save

    async def fail_after_writing(self, session, batch, found, now):
        result = await original(self, session, batch, found, now)
        if found is not None:
            raise RuntimeError("database write failed")
        return result

    monkeypatch.setattr(TitleDetailsStore, "save", fail_after_writing)
    assert await h.run() == "anilist_details:0:failed:1"
    for title_id, previous in zip(titles, before, strict=True):
        assert metadata(await snapshot(h, title_id)) == metadata(previous)

    monkeypatch.setattr(TitleDetailsStore, "save", original)
    assert await h.run() == "anilist_details:skipped"
    h.clock.value += timedelta(minutes=15)
    assert await h.run() == "anilist_details:2:failed:0"


async def test_future_collector_fields_trigger_another_backfill(h) -> None:
    title_id = await h.add(100)
    await h.run()
    store = TitleDetailsStore(TitleDetailsCompleteness((*STORED_DETAIL_FIELDS, "future_field")))
    async with h.factory() as session:
        due = await store.due(session, h.clock.value)
        assert [(item.title_id, item.incomplete) for item in due] == [(title_id, True)]
        assert await TitleDetailsStore().due(session, h.clock.value) == []


async def test_initial_failed_collection_keeps_its_retry_schedule(h) -> None:
    await h.add(100)
    h.failure = (503, {})
    assert await h.run() == "anilist_details:0:failed:1"
    h.failure = None
    assert await h.run() == "anilist_details:skipped"
    h.clock.value += timedelta(minutes=15)
    assert await h.run() == "anilist_details:1:failed:0"
