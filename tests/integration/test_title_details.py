import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select
from tests.integration.test_anilist_schedule import MutableClock
from tests.integration.test_mentions import _reset_mentions

from mvs_index.collection.anilist_details import DETAILS_BATCH_SIZE, DETAILS_QUERY
from mvs_index.collection.factory import live_collectors
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import (
    MentionSnapshot,
    ServiceStatus,
    Studio,
    StudioTicker,
    Ticker,
    Title,
    TitleDetails,
    TitleTicker,
)

pytestmark = pytest.mark.integration


def relation(kind: str, media_id: int, name: str) -> dict:
    return {
        "relationType": kind,
        "node": {
            "id": media_id,
            "type": "ANIME",
            "isAdult": False,
            "title": {"english": name, "romaji": name},
        },
    }


def details(media_id: int) -> dict:
    return {
        "id": media_id,
        "description": "<i>A traveler</i> finds a new home.<br><br>The journey begins.",
        "genres": ["Adventure", "Drama"],
        "averageScore": 84,
        "format": "TV",
        "season": "FALL",
        "seasonYear": 2026,
        "status": "FINISHED",
        "episodes": 12,
        "studios": {
            "edges": [
                {
                    "isMain": True,
                    "node": {"id": 11, "name": "MADHOUSE", "isAnimationStudio": True},
                }
            ]
        },
        "relations": {"edges": []},
    }


class Harness:
    def __init__(self, settings) -> None:
        self.settings = settings
        self.factory = get_session_factory()
        self.clock = MutableClock(datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
        self.requests: list[list[int]] = []
        self.overrides: dict[int, dict] = {}
        self.missing: set[int] = set()
        self.failure: tuple[int, dict[str, str]] | None = None
        self.graphql_error = False
        self.extra: list[dict] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["query"] == DETAILS_QUERY
        ids = body["variables"]["ids"]
        assert 0 < len(ids) <= DETAILS_BATCH_SIZE
        assert body["variables"]["perPage"] == len(ids)
        self.requests.append(list(ids))
        if self.failure is not None:
            status, headers = self.failure
            return httpx.Response(status, headers=headers, json={})
        if self.graphql_error:
            return httpx.Response(200, json={"errors": [{"message": "unavailable"}]})
        rows = [
            self.overrides.get(media_id, details(media_id))
            for media_id in ids
            if media_id not in self.missing
        ]
        return httpx.Response(200, json={"data": {"Page": {"media": rows + self.extra}}})

    def collectors(self):
        return {
            collector.name: collector for collector in live_collectors(self.settings, self.clock)
        }

    async def run(self, name: str = "anilist_details") -> str:
        async with self.factory() as session:
            return await self.collectors()[name].collect(session)

    async def add(self, media_id: int | str | None, kind: str = "anime") -> int:
        async with self.factory() as session:
            title = Title(
                kind=kind,
                name_en=f"Title {media_id}",
                name_uk=f"Title {media_id}",
                external_id=None if media_id is None else str(media_id),
            )
            session.add(title)
            await session.commit()
            return title.id


@pytest.fixture
async def h(api_client, settings, monkeypatch):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            await _reset_mentions(session)
            await session.execute(
                delete(ServiceStatus).where(ServiceStatus.name == "anilist_cooldown")
            )
            await session.commit()

    await reset()
    instance = Harness(settings)
    transport = httpx.MockTransport(instance.handle)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client_class(**({"transport": transport} | kwargs)),
    )
    yield instance
    async with factory() as session:
        tickers = select(Ticker.id).where(Ticker.symbol == "DETAILS.TEST")
        await session.execute(delete(StudioTicker).where(StudioTicker.ticker_id.in_(tickers)))
        await session.execute(delete(TitleTicker).where(TitleTicker.ticker_id.in_(tickers)))
        await session.execute(delete(Studio).where(Studio.name_en == "Details test studio"))
        await session.execute(delete(Ticker).where(Ticker.symbol == "DETAILS.TEST"))
        await session.commit()
    await reset()


async def test_collects_only_stored_titles_and_serves_stored_details(h, api_client) -> None:
    assert await h.run() == "anilist_details:skipped"
    current = await h.add(100)
    previous = await h.add(99)
    game = await h.add(101, kind="game")
    await h.add(None)
    await h.add("manual-title")

    h.overrides[100] = details(100) | {
        "relations": {
            "edges": [
                relation("PREQUEL", 99, "Previous season"),
                relation("SEQUEL", 101, "Announced season"),
                relation("SIDE_STORY", 102, "Side story"),
            ]
        }
    }
    h.overrides[99] = {"id": 99, "description": None, "genres": [], "episodes": None}
    h.extra = [details(101)]

    async with h.factory() as session:
        ticker = Ticker(
            symbol="DETAILS.TEST",
            name_en="Mapped company",
            name_uk="Компанія",
            exchange="TEST",
            currency="USD",
        )
        studio = Studio(name_en="Details test studio", name_uk="Студія")
        session.add_all([ticker, studio])
        await session.flush()
        session.add_all(
            [
                TitleTicker(title_id=current, ticker_id=ticker.id),
                StudioTicker(studio_id=studio.id, ticker_id=ticker.id),
                MentionSnapshot(
                    title_id=current,
                    snapshot_date=date(2026, 12, 27),
                    source="anilist_popularity",
                    value=Decimal(123),
                ),
            ]
        )
        await session.commit()

    before = (await api_client.get(f"/api/v1/titles/{current}")).json()
    assert "details" not in before
    assert h.requests == []

    assert await h.run() == "anilist_details:2:failed:0"
    assert h.requests == [[100, 99]]

    response = await api_client.get(f"/api/v1/titles/{current}")
    assert response.status_code == 200
    payload = response.json()
    provenance = payload["details"].pop("provenance")
    assert set(provenance) >= set(payload["details"])
    assert all(item["source"] == "anilist" for item in provenance.values())
    assert payload["details"] == {
        "description": "A traveler finds a new home. The journey begins.",
        "average_score": 84,
        "genres": ["Adventure", "Drama"],
        "studios": [{"anilist_id": 11, "name": "MADHOUSE"}],
        "format": "TV",
        "season": "FALL",
        "season_year": 2026,
        "status": "FINISHED",
        "episodes": 12,
        "relations": [
            {
                "type": "PREQUEL",
                "anilist_id": 99,
                "name": "Title 99",
                "title_id": previous,
            },
            {"type": "SEQUEL", "anilist_id": 101, "name": "Announced season"},
        ],
    }
    assert payload["companies"] == [
        {"symbol": "DETAILS.TEST", "name_en": "Mapped company", "name_uk": "Компанія"}
    ]
    assert payload["history"] == before["history"]
    assert "details" not in (await api_client.get(f"/api/v1/titles/{previous}")).json()
    assert "details" not in (await api_client.get(f"/api/v1/titles/{game}")).json()
    assert (await api_client.get("/api/v1/titles/99999999")).status_code == 404
    assert h.requests == [[100, 99]]

    async with h.factory() as session:
        titles = (await session.execute(select(Title))).scalars().all()
        assert len(titles) == 5
        assert len((await session.execute(select(MentionSnapshot))).scalars().all()) == 1
        mappings = (
            (
                await session.execute(
                    select(StudioTicker)
                    .join(Ticker, Ticker.id == StudioTicker.ticker_id)
                    .where(Ticker.symbol == "DETAILS.TEST")
                )
            )
            .scalars()
            .all()
        )
        assert len(mappings) == 1

    # A related title stored later becomes a link without another AniList request.
    later = await h.add(101)
    payload = (await api_client.get(f"/api/v1/titles/{current}")).json()
    assert payload["details"]["relations"][1]["title_id"] == later
    assert h.requests == [[100, 99]]

    async with h.factory() as session:
        await session.execute(delete(Title).where(Title.id == previous))
        await session.commit()
        assert await session.get(TitleDetails, previous) is None
    payload = (await api_client.get(f"/api/v1/titles/{current}")).json()
    assert payload["details"]["relations"][0] == {
        "type": "PREQUEL",
        "anilist_id": 99,
        "name": "Previous season",
    }


async def test_daily_refresh_covers_every_batch_and_survives_restarts(h) -> None:
    ids = list(range(1000, 1056))
    for media_id in ids:
        await h.add(media_id)
    h.missing.add(ids[-1])

    for _ in range(3):
        await h.run()
    assert [len(batch) for batch in h.requests] == [25, 25, 6]
    assert [media_id for batch in h.requests for media_id in batch] == ids

    # The worker creates new collectors on every cycle.
    h.clock.value += timedelta(hours=23, minutes=59)
    assert await h.run() == "anilist_details:skipped"
    assert len(h.requests) == 3

    new_title = await h.add(2000)
    assert await h.run() == "anilist_details:1:failed:0"
    assert h.requests[-1] == [2000]

    h.clock.value += timedelta(minutes=1)
    for _ in range(3):
        await h.run()
    assert len(h.requests) == 7
    assert [media_id for batch in h.requests[4:] for media_id in batch] == ids
    async with h.factory() as session:
        assert await session.get(TitleDetails, new_title) is not None


@pytest.mark.parametrize("failure", ["http", "graphql", "missing"])
async def test_failed_or_missing_refresh_preserves_stored_details(h, api_client, failure) -> None:
    title_id = await h.add(100)
    await h.run()
    before = (await api_client.get(f"/api/v1/titles/{title_id}")).json()["details"]

    h.clock.value += timedelta(days=1)
    if failure == "http":
        h.failure = (503, {})
    elif failure == "graphql":
        h.graphql_error = True
    else:
        h.missing.add(100)
    await h.run()
    assert len(h.requests) == 2
    assert (await api_client.get(f"/api/v1/titles/{title_id}")).json()["details"] == before

    h.failure = None
    h.graphql_error = False
    h.missing.clear()
    h.overrides[100] = {"id": 100, "genres": ["Comedy"]}
    h.clock.value += timedelta(minutes=14)
    assert await h.run() == "anilist_details:skipped"
    assert len(h.requests) == 2

    if failure == "missing":
        h.clock.value += timedelta(days=1)
    else:
        h.clock.value += timedelta(minutes=1)
    assert await h.run() == "anilist_details:1:failed:0"
    details = (await api_client.get(f"/api/v1/titles/{title_id}")).json()["details"]
    assert details.pop("provenance")["genres"]["source"] == "anilist"
    assert details == {"genres": ["Comedy"]}


async def test_initial_failure_does_not_show_empty_details(h, api_client) -> None:
    title_id = await h.add(100)
    h.failure = (503, {})
    assert await h.run() == "anilist_details:0:failed:1"
    assert "details" not in (await api_client.get(f"/api/v1/titles/{title_id}")).json()


@pytest.mark.parametrize(("header", "seconds"), [("120", 120), (None, 60)])
async def test_rate_limit_uses_shared_cooldown(h, api_client, header, seconds) -> None:
    title_id = await h.add(100)
    await h.run()
    before = (await api_client.get(f"/api/v1/titles/{title_id}")).json()["details"]
    h.clock.value += timedelta(days=1)
    h.failure = (429, {} if header is None else {"Retry-After": header})

    assert await h.run() == "anilist_details:0:failed:1:rate_limited"
    async with h.factory() as session:
        cooldown = await session.get(ServiceStatus, "anilist_cooldown")
        assert cooldown is not None
        assert cooldown.last_seen_at == h.clock.value + timedelta(seconds=seconds)

    h.failure = None
    h.clock.value += timedelta(seconds=seconds - 1)
    for name in ("anilist_details", "anilist", "calendar", "episode_airings"):
        assert await h.run(name) == f"{name}:skipped"
    assert len(h.requests) == 2
    assert (await api_client.get(f"/api/v1/titles/{title_id}")).json()["details"] == before

    h.clock.value += timedelta(seconds=1)
    assert await h.run() == "anilist_details:1:failed:0"
    assert len(h.requests) == 3


async def test_changed_title_identifier_does_not_show_previous_metadata(h, api_client) -> None:
    title_id = await h.add(100)
    await h.run()
    async with h.factory() as session:
        title = await session.get(Title, title_id)
        title.external_id = "200"
        await session.commit()

    assert "details" not in (await api_client.get(f"/api/v1/titles/{title_id}")).json()
    h.failure = (503, {})
    await h.run()
    assert h.requests[-1] == [200]
    assert "details" not in (await api_client.get(f"/api/v1/titles/{title_id}")).json()

    h.failure = None
    h.clock.value += timedelta(minutes=15)
    h.overrides[200] = {"id": 200, "description": "New title"}
    await h.run()
    details = (await api_client.get(f"/api/v1/titles/{title_id}")).json()["details"]
    assert details.pop("provenance")["description"]["url"] == "https://anilist.co/anime/200"
    assert details == {"description": "New title"}
