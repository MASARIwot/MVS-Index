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
from mvs_index.timeseries.anilist_ids import AniListIds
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
        self.newest, self.titled, self.anilist = [], [], None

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
                n
                for n in found["nodes"] + self.newest + self.titled
                if n["annictId"] in body["variables"]["keys"]
            ]
        elif "titles" in body["query"]:
            found["nodes"] = self.titled
        elif "seasons" not in body["query"]:
            found["nodes"] = self.newest
        elif body["variables"]["after"] is None:
            found["nodes"] = found["nodes"][:1]
            found["pageInfo"] = {"hasNextPage": True, "endCursor": "MQ"}
        else:
            found["nodes"] = found["nodes"][1:]
        return httpx.Response(200, json=data)

    def collector(self, db):
        return AnnictCollector(
            db.factory, annict.AnnictClient(client(annict.API_HOST, self.handle)), self.anilist
        )


async def test_annict_collects_daily(db, api_client):
    first = await add(db, 21)
    await add(db, 22)
    await add(db, 50)
    api = Annict()
    await api.collector(db).run(NOW)
    assert [c["variables"]["keys"] for c in api.calls[:6:2]] == [
        ["2026-autumn"],
        ["2026-summer"],
        ["2027-winter"],
    ]
    assert len(api.calls) == 7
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
    assert len(api.calls) == 7
    await api.collector(db).run(NOW + timedelta(days=1))
    assert len(api.calls) == 8 and api.calls[7]["variables"]["keys"] == [100, 101]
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

    def collector(self, db, credential="", anilist=None):
        http = client(anisearch.API_HOST, self.handle)
        return AniSearchCollector(db.factory, anisearch.AniSearchClient(http), credential, anilist)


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


def work(annict_id, mal):
    return {
        "annictId": annict_id,
        "malAnimeId": str(mal),
        "syobocalTid": None,
        "watchersCount": 10,
        "reviewsCount": 1,
    }


class AniList:
    def __init__(self, ids):
        self.ids, self.calls, self.down = ids, 0, False

    async def post_json(self, url, payload):
        self.calls += 1
        if self.down:
            raise ProviderError("down")
        media = [
            {"id": i, "idMal": self.ids.get(i), "title": {"native": "あたしンちNEXT 第2期"}}
            for i in payload["variables"]["ids"]
        ]
        return json.dumps({"data": {"Page": {"media": media}}})


async def matches(db, source="annict"):
    return {
        r.title_id: r.external_id for r in await rows(db, TitleExternalId, mapping_source=source)
    }


async def age_misses(db):
    async with db.factory() as session:
        await session.execute(update(TitleExternalId).values(extra={}))
        await session.execute(
            delete(SourceFetchSchedule).where(SourceFetchSchedule.endpoint.like("remap-%"))
        )
        await session.commit()


async def test_annict_merges_walks_of_unstable_seasons(caplog):
    def handle(request):
        body = json.loads(request.content)
        second = body["variables"]["after"] is not None
        if "WATCHERS_COUNT" in body["query"]:
            ids = range(50, 60) if second else range(50)
        else:
            ids = range(49, 59) if second else range(50)
        page = {"hasNextPage": not second, "endCursor": "50"}
        nodes = [work(i + 1, i + 1) for i in ids]
        return httpx.Response(
            200, json={"data": {"searchWorks": {"pageInfo": page, "nodes": nodes}}}
        )

    found = await annict.AnnictClient(client(annict.API_HOST, handle)).by_seasons(["2027-winter"])
    assert len(found) == 60
    assert "repeated 1 works" in caplog.text


async def test_annict_fallback_and_anilist_ids(db):
    missing = await db.add(500)
    stale = await add(db, 60)
    both = await add(db, 22)
    unrelated = await add(db, 70)
    api = Annict()
    api.newest = [work(200, 80)]
    api.titled = [work(201, 81), work(202, 82)]
    api.anilist = AniListIds(db.factory, AniList({500: 80, 60: 81, 22: 82}))
    await api.collector(db).run(NOW)
    assert await matches(db) == {missing: "200", stale: "201", both: None, unrelated: None}
    searched = [c["variables"]["keys"] for c in api.calls if "titles" in c["query"]]
    assert searched == [["あたしンちNEX"]]
    await api.collector(db).run(NOW + timedelta(days=1))
    assert api.calls[-1]["variables"]["keys"] == [200, 201]


async def test_annict_retries_old_misses_once(db):
    await add(db, 21)
    late = await add(db, 50)
    api = Annict()
    await api.collector(db).run(NOW)
    await age_misses(db)
    anilist = AniList({})
    anilist.down = True
    api.anilist = AniListIds(db.factory, anilist)
    api.newest = [work(300, 50)]
    await api.collector(db).run(NOW + timedelta(hours=1))
    assert (await matches(db))[late] is None
    anilist.down = False
    await api.collector(db).run(NOW + timedelta(days=1))
    assert (await matches(db))[late] == "300"


async def test_anisearch_uses_anilist_ids_after_a_day(db):
    await add(db, 24)
    title = await add(db, 50)
    api = AniSearch()
    await api.collector(db).run(NOW)
    await age_misses(db)
    api.calls.clear()
    anilist = AniListIds(db.factory, AniList({50: 21}))
    await api.collector(db, anilist=anilist).run(NOW + timedelta(hours=12))
    assert "associated" not in api.calls
    await api.collector(db, anilist=anilist).run(NOW + timedelta(hours=25))
    assert "associated" in api.calls
    assert (await matches(db, "anisearch"))[title] == "1"
    api.calls.clear()
    await api.collector(db, anilist=anilist).run(NOW + timedelta(days=3))
    assert "associated" not in api.calls


@pytest.mark.parametrize(
    ("title", "term"),
    [("ONE PIECE", "ONE PIECE"), ("Re:ゼロから始める異世界生活", "ゼロから始める異"), ("x", None)],
)
def test_search_term(title, term):
    assert annict.search_term(title) == term
