import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, select, update
from tests.integration.test_mikai import h  # noqa: F401
from tests.integration.test_series_stage2 import rows

from mvs_index.collection.errors import ProviderError
from mvs_index.db.models import TitleDetails
from mvs_index.db.source_models import SourceFetchSchedule, TitleExternalId
from mvs_index.db.timeseries_models import (
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsRun,
    TsSeries,
)
from mvs_index.settings import Settings
from mvs_index.sources import anisearch, annict
from mvs_index.sources.factory import daily_collectors
from mvs_index.sources.http import SourceHttpClient
from mvs_index.timeseries.anisearch import AniSearchCollector
from mvs_index.timeseries.annict import AnnictCollector

pytestmark = pytest.mark.integration
NOW = datetime(2027, 1, 2, 12, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


@pytest.fixture
async def db(h):  # noqa: F811
    async def reset():
        async with h.factory() as session:
            await session.execute(delete(SourceFetchSchedule))
            await session.commit()

    await reset()
    yield h
    await reset()


async def add(db, mal):
    title_id = await db.add(mal)
    async with db.factory() as session:
        session.add(
            TitleExternalId(
                title_id=title_id,
                mapping_source="fribb",
                provider="mal",
                anchor=str(mal),
                status="resolved",
                external_id=str(mal),
                candidates=[str(mal)],
                extra={},
                collected_at=NOW,
            )
        )
        await session.execute(
            update(TitleDetails)
            .where(TitleDetails.title_id == title_id)
            .values(season="FALL", season_year=2026)
        )
        await session.commit()
    return title_id


def client(host, handle):
    return SourceHttpClient(
        "test",
        {host},
        interval_seconds=0,
        api_host=host,
        headers={"Authorization": "Bearer test"},
        transport=httpx.MockTransport(handle),
    )


async def values(db):
    async with db.factory() as session:
        found = await session.execute(
            select(TsMetric.code, TsObservation.value)
            .join(TsSeries, TsSeries.metric_id == TsMetric.id)
            .join(TsObservation, TsObservation.series_id == TsSeries.id)
        )
        return sorted(tuple(r) for r in found)


async def assert_private(api_client, title_id, code):
    params = {"title_id": title_id, "to": str(NOW.date())}
    assert (await api_client.get("/api/v1/series", params=params)).json()["series"] == []
    hidden = await api_client.get("/api/v1/series", params={**params, "metric": code})
    assert hidden.status_code == 404


class Annict:
    def __init__(self):
        self.calls, self.status, self.lookup_down = [], 200, False

    def handle(self, request):
        assert request.headers["Authorization"] == "Bearer test"
        body = json.loads(request.content)
        self.calls.append(body)
        if self.status != 200:
            return httpx.Response(self.status)
        if self.lookup_down and "seasons" in body["query"]:
            return httpx.Response(500)
        data = fixture("annict_works")
        found = data["data"]["searchWorks"]
        if "annictIds" in body["query"]:
            found["nodes"] = [
                n for n in found["nodes"] if n["annictId"] in body["variables"]["keys"]
            ]
        elif body["variables"]["after"] is None:
            found["nodes"] = found["nodes"][:1]
            found["pageInfo"] = {"hasNextPage": True, "endCursor": "MQ"}
        else:
            found["nodes"] = found["nodes"][1:]
        return httpx.Response(200, json=data)

    def collector(self, db):
        return AnnictCollector(
            db.factory, annict.AnnictClient(client(annict.API_HOST, self.handle))
        )


async def test_annict_collects_daily(db, api_client):
    first = await add(db, 21)
    await add(db, 22)
    await add(db, 50)
    api = Annict()
    await api.collector(db).run(NOW)
    assert api.calls[0]["variables"]["keys"] == ["2026-autumn", "2026-summer", "2027-winter"]
    assert len(api.calls) == 2
    assert await values(db) == [
        ("annict.reviews", 0),
        ("annict.reviews", 120),
        ("annict.watchers", 0),
        ("annict.watchers", 5400),
    ]
    [run] = await rows(db, TsRun, source="annict")
    assert (run.received, run.expected, run.missing) == (2, 3, {"no_mapping": 1})
    await assert_private(api_client, first, "annict.watchers")

    await api.collector(db).run(NOW + timedelta(hours=6))
    assert len(api.calls) == 2
    await api.collector(db).run(NOW + timedelta(days=1))
    assert len(api.calls) == 3 and api.calls[2]["variables"]["keys"] == [100, 101]
    assert await db.count(TsObservation) == 8


async def test_annict_keeps_snapshots_when_lookup_fails(db):
    await add(db, 21)
    api = Annict()
    await api.collector(db).run(NOW)
    await add(db, 22)
    api.lookup_down = True
    later = NOW + timedelta(days=1)
    await api.collector(db).run(later)
    assert await db.count(TsObservation) == 4
    [run] = await rows(db, TsRun, source="annict", target_day=later.date())
    assert run.missing == {"error": 1}


async def test_annict_failure_backs_off(db):
    await add(db, 21)
    api = Annict()
    api.status = 401
    with pytest.raises(ProviderError):
        await api.collector(db).run(NOW)
    await api.collector(db).run(NOW + timedelta(hours=5))
    assert len(api.calls) == 1
    assert (await rows(db, TsRun, source="annict"))[0].status == "failed"


class AniSearch:
    def __init__(self):
        self.calls, self.status, self.headers, self.body = [], 200, {}, None

    def handle(self, request):
        name = request.url.path.rsplit("/", 1)[-1]
        self.calls.append(name)
        if self.status != 200:
            return httpx.Response(self.status, headers=self.headers, json={"error": "x"})
        return httpx.Response(200, json=self.body or fixture(f"anisearch_{name}"))

    def collector(self, db, credential=""):
        http = client(anisearch.API_HOST, self.handle)
        return AniSearchCollector(db.factory, anisearch.AniSearchClient(http), credential)


async def test_anisearch_cadence_survives_restarts(db, api_client):
    first = await add(db, 21)
    for mal in (22, 24):
        await add(db, mal)
    api = AniSearch()
    await api.collector(db).run(NOW)
    assert api.calls == ["associated", "ratings", "slugs"]
    assert await values(db) == [
        ("anisearch.members", 8400),
        ("anisearch.rank", 2),
        ("anisearch.ratings", 7385),
        ("anisearch.score", 90),
    ]
    [run] = await rows(db, TsRun, source="anisearch", kind="collect")
    assert run.missing == {"ambiguous": 1, "not_in_source": 1}
    [entity] = await rows(db, TsEntity, external_key="1")
    assert entity.url == "https://www.anisearch.com/anime/1,one-piece"
    assert len(await rows(db, TsEntityLink)) == 2
    await assert_private(api_client, first, "anisearch.members")

    api.calls.clear()
    await api.collector(db).run(NOW + timedelta(hours=24))
    assert api.calls == []
    await api.collector(db).run(NOW + timedelta(hours=25))
    assert api.calls == ["ratings"]
    api.calls.clear()
    await api.collector(db).run(NOW + timedelta(days=7))
    assert api.calls == ["associated", "ratings"]


@pytest.mark.parametrize("status", [401, 403])
async def test_anisearch_stops_when_rejected(db, status):
    await add(db, 21)
    api = AniSearch()
    api.status = status
    await api.collector(db).run(NOW)
    await api.collector(db).run(NOW + timedelta(days=30))
    assert len(api.calls) == 1
    api.status = 200
    await api.collector(db, "new").run(NOW + timedelta(days=30))
    assert len(api.calls) == 4


async def test_anisearch_waits_after_rate_limit_and_errors(db):
    await add(db, 21)
    api = AniSearch()
    api.status, api.headers = 429, {"Retry-After": str(3 * 86400)}
    await api.collector(db).run(NOW)
    await api.collector(db).run(NOW + timedelta(days=2))
    assert len(api.calls) == 1
    api.status = 500
    await api.collector(db).run(NOW + timedelta(days=3))
    await api.collector(db).run(NOW + timedelta(days=3, hours=12))
    assert len(api.calls) == 2
    api.status, api.body = 200, {"unexpected": 1}
    await api.collector(db).run(NOW + timedelta(days=5))
    await api.collector(db).run(NOW + timedelta(days=9))
    assert len(api.calls) == 3


def test_collectors_follow_settings():
    def names(**kw):
        base = {"annict_token": "", "anisearch_enabled": False, "anisearch_token": ""}
        return [c.source for c in daily_collectors(Settings(**(base | kw)), None)]

    assert names() == [] and names(annict_token="  ") == []
    assert names(annict_token="t", anisearch_enabled=True) == ["annict", "anisearch"]
    assert names(anisearch_token="t") == []
