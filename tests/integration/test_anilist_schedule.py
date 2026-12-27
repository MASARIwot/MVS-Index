import json
import logging
from datetime import UTC, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, select
from tests.integration.test_mentions import _reset_mentions
from tests.unit.test_posters import JPEG_BYTES

from mvs_index.collection.anilist import (
    IDS_QUERY,
    POPULARITY_SORT,
    TRENDING_SORT,
    AniListChartProvider,
)
from mvs_index.collection.factory import live_collectors
from mvs_index.collection.http import HttpxTextFetcher
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import EpisodeAiring, MentionSnapshot, ServiceStatus, Title

pytestmark = pytest.mark.integration

ANILIST_COLLECTORS = ("anilist", "calendar", "episode_airings")
STATUSES = (
    "anilist",
    "anilist_cooldown",
    "calendar",
    "episode_airings",
    "episode_airings_success",
    "episode_posters",
)


class MutableClock:
    def __init__(self, now: datetime) -> None:
        self.value = now

    def now(self) -> datetime:
        return self.value


def media(media_id: int, value: int = 10, cover: bool = False) -> dict:
    row = {
        "id": media_id,
        "title": {"english": f"Title {media_id}", "romaji": f"Title {media_id}"},
        "trending": value,
        "popularity": value * 100,
    }
    if cover:
        row["coverImage"] = {
            "large": f"https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/{media_id}.jpg"
        }
    return row


class FakeAniList:
    def __init__(self) -> None:
        self.requests: list[str] = []
        self.batches: list[list[int]] = []
        self.chart_ids: list[int] = []
        self.failures: dict[str, tuple[int, dict[str, str]]] = {}
        self.value = 10
        self.covers = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            kind = "poster"
        else:
            body = json.loads(request.content)
            query = body["query"]
            variables = body["variables"]
            if query == IDS_QUERY:
                self.batches.append(list(variables["ids"]))
                kind = f"ids:{len(self.batches)}"
            elif "query Premieres" in query:
                kind = "calendar"
            elif "query Finales" in query:
                kind = "finales"
            elif "query Episodes" in query:
                kind = "episodes"
            elif variables.get("sort") == [TRENDING_SORT]:
                kind = "trending"
            elif variables.get("sort") == [POPULARITY_SORT]:
                kind = "popularity"
            else:
                raise AssertionError("unexpected AniList request")
        self.requests.append(kind)
        failure = self.failures.get(kind) or self.failures.get("*")
        if failure is not None:
            status, headers = failure
            return httpx.Response(status, headers=headers, json={"errors": [{"message": "secret"}]})
        if kind == "poster":
            return httpx.Response(200, content=JPEG_BYTES)
        if kind == "episodes":
            return httpx.Response(
                200,
                json={
                    "data": {"Page": {"pageInfo": {"hasNextPage": False}, "airingSchedules": []}}
                },
            )
        if kind in ("calendar", "finales"):
            rows = []
        elif kind.startswith("ids:"):
            ids = variables["ids"]
            assert len(ids) <= 50
            assert variables["perPage"] == len(ids)
            rows = [media(media_id, self.value, self.covers) for media_id in ids]
        else:
            rows = [media(media_id, self.value, self.covers) for media_id in self.chart_ids]
        return httpx.Response(
            200,
            json={"data": {"Page": {"pageInfo": {"hasNextPage": False}, "media": rows}}},
        )


class Harness:
    def __init__(self, settings, factory) -> None:
        self.settings = settings
        self.factory = factory
        self.clock = MutableClock(datetime(2026, 12, 27, 0, 5, tzinfo=UTC))
        self.api = FakeAniList()

    async def run(self, *names: str) -> dict[str, str]:
        # The worker rebuilds its collectors on every cycle.
        collectors = {
            collector.name: collector for collector in live_collectors(self.settings, self.clock)
        }
        results = {}
        async with self.factory() as session:
            for name in names or ("anilist",):
                results[name] = await collectors[name].collect(session)
        return results

    async def add_titles(self, ids, kind: str = "anime") -> None:
        async with self.factory() as session:
            session.add_all(
                Title(
                    kind=kind,
                    name_en=f"Title {media_id}",
                    name_uk=f"Title {media_id}",
                    external_id=str(media_id),
                )
                for media_id in ids
            )
            await session.commit()

    async def status(self, name: str = "anilist") -> ServiceStatus | None:
        async with self.factory() as session:
            return await session.get(ServiceStatus, name)

    async def snapshots(self) -> list[tuple[str, object, str, int]]:
        async with self.factory() as session:
            rows = (
                await session.execute(
                    select(
                        Title.external_id,
                        MentionSnapshot.snapshot_date,
                        MentionSnapshot.source,
                        MentionSnapshot.value,
                    )
                    .join(MentionSnapshot, MentionSnapshot.title_id == Title.id)
                    .order_by(
                        Title.external_id,
                        MentionSnapshot.snapshot_date,
                        MentionSnapshot.source,
                    )
                )
            ).all()
        return [(row[0], row[1], row[2], int(row[3])) for row in rows]


@pytest.fixture
async def harness(api_client, settings, monkeypatch, tmp_path: Path):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            await _reset_mentions(session)
            await session.execute(delete(EpisodeAiring))
            await session.execute(delete(ServiceStatus).where(ServiceStatus.name.in_(STATUSES)))
            await session.commit()

    await reset()
    settings = settings.model_copy(
        update={
            "poster_dir": str(tmp_path),
            "calendar_interval_seconds": 0,
            "episode_interval_seconds": 0,
        }
    )
    instance = Harness(settings, factory)
    transport = httpx.MockTransport(instance.api.handle)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client_class(**({"transport": transport} | kwargs)),
    )
    yield instance
    await reset()


async def test_collects_twice_per_utc_day_and_persists_schedule(harness: Harness) -> None:
    h = harness
    h.api.chart_ids = [21]

    assert await h.run() == {"anilist": "anilist:2:failed:0"}
    status = await h.status()
    assert status is not None
    assert status.detail == "anilist:2:failed:0"
    assert status.last_seen_at == h.clock.now()

    for moment in (
        datetime(2026, 12, 27, 0, 5, 30, tzinfo=UTC),
        datetime(2026, 12, 27, 11, 59, 59, tzinfo=UTC),
    ):
        h.clock.value = moment
        assert await h.run() == {"anilist": "anilist:skipped"}
    assert len(h.api.requests) == 2

    h.api.value = 20
    h.clock.value = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    assert await h.run() == {"anilist": "anilist:2:failed:0"}
    assert {row[3] for row in await h.snapshots()} == {20, 2000}

    h.clock.value = datetime(2026, 12, 27, 23, 59, 59, tzinfo=UTC)
    assert await h.run() == {"anilist": "anilist:skipped"}
    assert len(h.api.requests) == 4

    h.clock.value = datetime(2026, 12, 28, 0, 0, tzinfo=UTC)
    assert await h.run() == {"anilist": "anilist:2:failed:0"}
    assert len(h.api.requests) == 6
    assert {row[1] for row in await h.snapshots()} == {
        datetime(2026, 12, 27).date(),
        datetime(2026, 12, 28).date(),
    }


async def test_schedule_uses_utc_for_non_utc_clock(harness: Harness) -> None:
    h = harness
    h.api.chart_ids = [21]
    oslo = timezone(timedelta(hours=1))
    h.clock.value = datetime(2026, 12, 27, 23, 30, tzinfo=UTC).astimezone(oslo)
    await h.run()
    h.clock.value = datetime(2026, 12, 27, 23, 45, tzinfo=UTC).astimezone(oslo)
    assert await h.run() == {"anilist": "anilist:skipped"}
    h.clock.value = datetime(2026, 12, 28, 0, 1, tzinfo=UTC).astimezone(oslo)
    assert await h.run() == {"anilist": "anilist:2:failed:0"}
    assert {row[1] for row in await h.snapshots()} == {
        datetime(2026, 12, 27).date(),
        datetime(2026, 12, 28).date(),
    }


@pytest.mark.parametrize("count", [0, 50, 51, 100, 121])
async def test_fetches_every_saved_anime_title_in_batches(harness: Harness, count: int) -> None:
    h = harness
    ids = list(range(1001, 1001 + count))
    await h.add_titles(ids)
    await h.add_titles([9999], kind="game")

    result = await h.run()

    assert result == {"anilist": f"anilist:{count * 2}:failed:0"}
    assert [len(batch) for batch in h.api.batches] == [
        min(50, count - offset) for offset in range(0, count, 50)
    ]
    assert [media_id for batch in h.api.batches for media_id in batch] == ids
    snapshots = await h.snapshots()
    assert {row[0] for row in snapshots} == {str(media_id) for media_id in ids}
    assert len(snapshots) == count * 2


async def test_provider_batches_direct_requests_and_removes_duplicates(harness: Harness) -> None:
    h = harness
    ids = list(range(1, 102))
    result = await AniListChartProvider(HttpxTextFetcher()).media_by_ids([*ids, 1, 2])
    assert [item.media_id for item in result] == ids
    assert [len(batch) for batch in h.api.batches] == [50, 50, 1]


@pytest.mark.parametrize("failed_request", ["trending", "popularity", "ids:2"])
async def test_partial_failure_is_not_complete_and_preserves_stored_data(
    harness: Harness, api_client, failed_request: str
) -> None:
    h = harness
    await h.add_titles(range(1001, 1122))
    await h.run()
    before = await h.snapshots()
    public_before = (await api_client.get("/api/v1/mentions")).json()["items"]

    h.clock.value = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    h.api.batches.clear()
    h.api.requests.clear()
    h.api.value = 10
    h.api.failures[failed_request] = (503, {})

    result = await h.run()
    assert result["anilist"].endswith(":failed:1")
    status = await h.status()
    assert status is not None
    assert not (status.detail or "").endswith(":failed:0")
    assert await h.snapshots() == before
    assert (await api_client.get("/api/v1/mentions")).json()["items"] == public_before

    requests = list(h.api.requests)
    h.clock.value += timedelta(minutes=4)
    assert await h.run() == {"anilist": "anilist:skipped"}
    assert h.api.requests == requests

    h.api.failures.clear()
    h.clock.value += timedelta(minutes=1)
    assert await h.run() == {"anilist": "anilist:242:failed:0"}
    status = await h.status()
    assert status is not None and status.detail == "anilist:242:failed:0"


@pytest.mark.parametrize(
    ("retry_after", "wait_seconds"),
    [("120", 120), (None, 60), ("invalid", 60), ("http-date", 90)],
)
@pytest.mark.parametrize(
    ("origin", "failed_request"),
    [
        ("anilist", "trending"),
        ("anilist", "ids:2"),
        ("calendar", "calendar"),
        ("episode_airings", "episodes"),
    ],
)
async def test_rate_limit_pauses_all_anilist_collectors(
    harness: Harness,
    api_client,
    caplog,
    retry_after: str | None,
    wait_seconds: int,
    origin: str,
    failed_request: str,
) -> None:
    h = harness
    await h.add_titles(range(1001, 1122))
    await h.run()
    before = await h.snapshots()
    public_before = (await api_client.get("/api/v1/mentions")).json()["items"]

    h.clock.value = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    headers = {}
    if retry_after == "http-date":
        headers["Retry-After"] = format_datetime(
            h.clock.now() + timedelta(seconds=wait_seconds), usegmt=True
        )
    elif retry_after is not None:
        headers["Retry-After"] = retry_after
    h.api.requests.clear()
    h.api.batches.clear()
    h.api.failures[failed_request] = (429, headers)

    with caplog.at_level(logging.WARNING):
        result = await h.run(origin)
    assert "failed:1" in result[origin]
    assert h.api.requests[-1] == failed_request
    assert f"collector={origin} status=429" in caplog.text
    assert "secret" not in caplog.text
    cooldown = await h.status("anilist_cooldown")
    assert cooldown is not None
    assert cooldown.last_seen_at == h.clock.now() + timedelta(seconds=wait_seconds)

    if origin == "anilist":
        status = await h.status()
        assert status is not None
        assert not (status.detail or "").endswith(":failed:0")

    h.api.failures.clear()
    sent = list(h.api.requests)
    for elapsed in (30, wait_seconds - 1):
        h.clock.value = datetime(2026, 12, 27, 12, 0, tzinfo=UTC) + timedelta(seconds=elapsed)
        assert await h.run(*ANILIST_COLLECTORS) == {
            name: f"{name}:skipped" for name in ANILIST_COLLECTORS
        }
        assert h.api.requests == sent

    assert await h.snapshots() == before
    assert (await api_client.get("/api/v1/mentions")).json()["items"] == public_before

    h.clock.value = datetime(2026, 12, 27, 12, 0, tzinfo=UTC) + timedelta(seconds=wait_seconds)
    resumed = await h.run(*ANILIST_COLLECTORS)
    assert all(value.endswith(":failed:0") for value in resumed.values()), resumed
    assert {"trending", "popularity", "calendar", "episodes"} <= set(h.api.requests[len(sent) :])


async def test_poster_rate_limit_stops_remaining_anilist_requests(harness: Harness, caplog) -> None:
    h = harness
    h.api.chart_ids = [21, 22]
    h.api.covers = True
    h.api.failures["poster"] = (429, {"Retry-After": "60"})

    with caplog.at_level(logging.WARNING):
        result = await h.run(*ANILIST_COLLECTORS)

    assert result == {
        "anilist": "anilist:4:failed:0",
        "calendar": "calendar:skipped",
        "episode_airings": "episode_airings:skipped",
    }
    assert h.api.requests == ["trending", "popularity", "poster"]
    assert "collector=anilist status=429" in caplog.text

    h.api.failures.clear()
    h.clock.value += timedelta(seconds=60)
    resumed = await h.run(*ANILIST_COLLECTORS)
    assert resumed["anilist"] == "anilist:skipped"
    assert resumed["calendar"].endswith(":failed:0")
    assert resumed["episode_airings"].endswith(":failed:0")
