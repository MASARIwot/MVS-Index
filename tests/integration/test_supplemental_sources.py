from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import delete, select
from tests.integration.test_anilist_schedule import MutableClock
from tests.integration.test_mentions import _reset_mentions
from tests.unit.test_posters import JPEG_BYTES

from mvs_index.api.app import create_app
from mvs_index.collection.posters import PosterCollector, PosterLibrary
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import CalendarEvent, EpisodeAiring, Title, TitleDetails
from mvs_index.db.source_models import (
    SourceEpisode,
    SourcePopularity,
    SourcePoster,
    SourceStatus,
    TitleExternalId,
    TitleSourceRecord,
)
from mvs_index.sources.animeschedule import AnimeScheduleEpisodesProvider, AnimeScheduleProvider
from mvs_index.sources.ann import AnnEncyclopediaProvider
from mvs_index.sources.broadcasts import ShoboiProvider, TVmazeProvider
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.mapping import FribbProvider, WikidataProvider
from mvs_index.sources.runner import SupplementalRunner
from mvs_index.sources.tmdb import TmdbPosterProvider

pytestmark = pytest.mark.integration


def claim(value):
    return {
        "rank": "normal",
        "mainsnak": {"snaktype": "value", "datavalue": {"value": value}},
    }


def entity(qid, claims, **labels):
    return {
        "id": qid,
        "labels": {language: {"value": value} for language, value in labels.items()},
        "claims": {prop: [claim(value) for value in values] for prop, values in claims.items()},
    }


class Harness:
    def __init__(self, tmp_path):
        self.factory = get_session_factory()
        self.clock = MutableClock(datetime.now(UTC).replace(microsecond=0))
        self.root = tmp_path
        self.requests = []
        self.failures = {}
        self.enabled = frozenset({"animeschedule", "tmdb"})
        self.omit_ann_once = False
        self.fribb = [
            {
                "anilist_id": 100,
                "animenewsnetwork_id": 10,
                "mal_id": 1000,
                "themoviedb_id": {"tv": 500},
                "season": {"tmdb": 1},
            },
            {
                "anilist_id": 101,
                "animenewsnetwork_id": 11,
                "themoviedb_id": {"tv": 500},
                "season": {"tmdb": 2},
            },
            {"anilist_id": 102, "animenewsnetwork_id": 12},
        ]
        self.wikidata = {
            "Q1": entity(
                "Q1",
                {
                    "P8729": ["100"],
                    "P1985": ["10"],
                    "P11648": ["700"],
                    "P8600": ["800"],
                    "P272": [{"id": "Q90"}],
                },
                en="Same name",
                uk="Українська назва",
            ),
            "Q2": entity("Q2", {"P8729": ["102"], "P1985": ["99"]}, en="Conflict"),
            "Q3": entity("Q3", {"P8729": ["103"]}, en="Ambiguous"),
            "Q4": entity("Q4", {"P8729": ["103"]}, en="Ambiguous"),
            "Q90": entity("Q90", {}, en="Wikidata company"),
        }

    async def add(self, external_id, name="Same name"):
        async with self.factory() as session:
            title = Title(
                kind="anime",
                name_en=name,
                name_uk=name,
                external_id=None if external_id is None else str(external_id),
            )
            session.add(title)
            await session.commit()
            return title.id

    def client(self, provider, hosts, **kwargs):
        async def no_sleep(_seconds):
            return None

        return SourceHttpClient(
            provider,
            set(hosts),
            interval_seconds=0,
            transport=httpx.MockTransport(self.handle),
            sleep=no_sleep,
            **kwargs,
        )

    def runner(self, enabled=None):
        enabled = self.enabled if enabled is None else frozenset(enabled)
        sources = {"tvmaze"} | ({"tmdb"} if "tmdb" in enabled else set())
        self.posters = PosterLibrary(self.root, frozenset(sources))
        providers = [
            FribbProvider(self.client("fribb", {"raw.githubusercontent.com"})),
            WikidataProvider(self.client("wikidata", {"query.wikidata.org", "www.wikidata.org"})),
            AnnEncyclopediaProvider(self.client("ann", {"cdn.animenewsnetwork.com"})),
        ]
        if "animeschedule" in enabled:
            schedule = self.client(
                "animeschedule",
                {"animeschedule.net"},
                api_host="animeschedule.net",
                headers={"Authorization": "Bearer schedule-test-key"},
            )
            providers.extend(
                [AnimeScheduleProvider(schedule), AnimeScheduleEpisodesProvider(schedule)]
            )
        if "tmdb" in enabled:
            providers.append(
                TmdbPosterProvider(
                    self.client(
                        "tmdb",
                        {"api.themoviedb.org", "image.tmdb.org"},
                        api_host="api.themoviedb.org",
                        auth_params={"api_key": "tmdb-test-key"},
                    ),
                    self.posters,
                )
            )
        providers.extend(
            [
                ShoboiProvider(self.client("shoboi", {"cal.syoboi.jp"})),
                TVmazeProvider(
                    self.client("tvmaze", {"api.tvmaze.com", "static.tvmaze.com"}),
                    self.posters,
                ),
            ]
        )
        return SupplementalRunner(
            self.factory,
            providers,
            self.posters,
            enabled=enabled,
            clock=self.clock,
            jitter=False,
        )

    def handle(self, request):
        self.requests.append(request)
        host = request.url.host
        path = request.url.path
        if host in self.failures:
            status, headers = self.failures[host]
            return httpx.Response(status, headers=headers, json={"error": "unavailable"})
        now = self.clock.now()

        if host == "raw.githubusercontent.com":
            return httpx.Response(200, json=self.fribb)

        if host == "query.wikidata.org":
            query = parse_qs(request.content.decode())["query"][0]
            bindings = []
            for qid, item in self.wikidata.items():
                for statement in item["claims"].get("P8729", []):
                    value = statement["mainsnak"]["datavalue"]["value"]
                    if f'"{value}"' in query:
                        bindings.append(
                            {
                                "item": {"value": f"http://www.wikidata.org/entity/{qid}"},
                                "anilist": {"value": value},
                            }
                        )
            return httpx.Response(200, json={"results": {"bindings": bindings}})

        if host == "www.wikidata.org":
            ids = request.url.params["ids"].split("|")
            return httpx.Response(
                200,
                json={"entities": {qid: self.wikidata[qid] for qid in ids if qid in self.wikidata}},
            )

        if host == "cdn.animenewsnetwork.com":
            ids = request.url.params["anime"].split("/")
            if self.omit_ann_once and len(ids) > 1:
                self.omit_ann_once = False
                ids = ids[:1]
            start = (now + timedelta(days=2)).date().isoformat()
            body = []
            for identifier in ids:
                body.append(
                    f'<anime id="{identifier}" type="TV" name="ANN {identifier}">'
                    '<info type="Main title" lang="EN">ANN title</info>'
                    '<info type="Genres">adventure</info>'
                    f'<info type="Vintage">{start}</info>'
                    '<info type="Vintage">2005-05-09 (Foreign channel - Colombia)</info>'
                    '<info type="Number of episodes">12</info>'
                    "<credit><task>Animation Production</task>"
                    '<company id="1">ANN Studio</company></credit>'
                    "<credit><task>Production</task>"
                    '<company id="2">ANN Producer</company></credit>'
                    "</anime>"
                )
            return httpx.Response(200, content=("<ann>" + "".join(body) + "</ann>").encode())

        if host == "animeschedule.net":
            if path.endswith("/anime"):
                ids = request.url.params.get_list("anilist-ids")
                anime = [
                    {
                        "route": f"anime-{identifier}",
                        "title": "Scheduled anime",
                        "websites": {"aniList": f"https://anilist.co/anime/{identifier}"},
                        "stats": {"trackedCount": 42, "averageScore": 0, "ratingCount": 0},
                    }
                    for identifier in ids
                    if identifier == "100"
                ]
                if not anime:
                    return httpx.Response(404, text="Couldn't find anime with these parameters.")
                return httpx.Response(
                    200, json={"page": 1, "totalAmount": len(anime), "anime": anime}
                )
            if path.endswith("/timetables/raw"):
                when = now + timedelta(hours=3)
                iso = when.isocalendar()
                if (
                    int(request.url.params["year"]),
                    int(request.url.params["week"]),
                ) != (iso.year, iso.week):
                    return httpx.Response(200, json=[])
                return httpx.Response(
                    200,
                    json=[
                        {
                            "route": "anime-100",
                            "episodeDate": when.isoformat(),
                            "episodeNumber": 3,
                            "airType": "raw",
                            "airingStatus": "unaired",
                        },
                        {
                            "route": "anime-100",
                            "episodeDate": "0001-01-01T00:00:00Z",
                            "episodeNumber": 4,
                            "airType": "raw",
                        },
                        {
                            "route": "anime-100",
                            "episodeDate": when.isoformat(),
                            "episodeNumber": 5,
                            "airType": "raw",
                            "airingStatus": "delayed-air",
                        },
                    ],
                )

        if host == "api.themoviedb.org":
            if path == "/3/tv/500/season/1":
                return httpx.Response(200, json={"season_number": 1, "poster_path": "/one.jpg"})
            if path == "/3/tv/500/season/2":
                return httpx.Response(200, json={"season_number": 2, "poster_path": "/two.jpg"})

        if host in ("image.tmdb.org", "static.tvmaze.com"):
            return httpx.Response(200, content=JPEG_BYTES)

        if host == "cal.syoboi.jp":
            if request.url.params["Command"] == "ChLookup":
                return httpx.Response(
                    200,
                    content=(
                        b"<ChLookupResponse><ChItems><ChItem><ChID>1</ChID>"
                        b"<ChName>Tokyo MX</ChName></ChItem></ChItems>"
                        b"<Result><Code>200</Code></Result></ChLookupResponse>"
                    ),
                )
            when = (now + timedelta(hours=5)).astimezone(ZoneInfo("Asia/Tokyo"))
            stamp = when.strftime("%Y-%m-%d %H:%M:%S")
            return httpx.Response(
                200,
                content=(
                    "<ProgLookupResponse><ProgItems>"
                    f"<ProgItem><PID>1</PID><TID>700</TID><StTime>{stamp}</StTime>"
                    "<Count>6</Count><Flag>0</Flag><Deleted>0</Deleted><ChID>1</ChID></ProgItem>"
                    f"<ProgItem><PID>2</PID><TID>700</TID><StTime>{stamp}</StTime>"
                    "<Count>7</Count><Flag>8</Flag><Deleted>0</Deleted><ChID>1</ChID></ProgItem>"
                    "</ProgItems><Result><Code>200</Code></Result></ProgLookupResponse>"
                ).encode(),
            )

        if host == "api.tvmaze.com":
            when = now + timedelta(hours=6)
            return httpx.Response(
                200,
                json={
                    "id": 800,
                    "name": "TV show",
                    "image": {"medium": "https://static.tvmaze.com/uploads/show.jpg"},
                    "_embedded": {
                        "seasons": [{"number": 1}],
                        "episodes": [
                            {
                                "id": 1,
                                "season": 1,
                                "number": 8,
                                "airdate": when.date().isoformat(),
                                "airtime": when.strftime("%H:%M"),
                                "airstamp": when.isoformat(),
                            },
                            {
                                "id": 2,
                                "season": 1,
                                "number": 9,
                                "airdate": when.date().isoformat(),
                                "airtime": "",
                                "airstamp": when.isoformat(),
                            },
                        ],
                    },
                },
            )
        return httpx.Response(404)

    async def rows(self, model):
        async with self.factory() as session:
            return list((await session.execute(select(model))).scalars())


@pytest.fixture
async def h(api_client, tmp_path):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            await session.execute(delete(EpisodeAiring))
            await _reset_mentions(session)
            await session.execute(delete(SourceStatus))
            await session.commit()

    await reset()
    yield Harness(tmp_path)
    await reset()


async def read_title(settings, h, title_id, enabled=True):
    configured = settings.model_copy(
        update={
            "poster_dir": str(h.root),
            "animeschedule_api_key": "schedule-test-key" if enabled else "",
            "tmdb_api_key": "tmdb-test-key" if enabled else "",
        }
    )
    app = create_app(configured)
    before = len(h.requests)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/v1/titles/{title_id}")
        assert response.status_code == 200
        episodes = (await client.get("/api/v1/episodes")).json()
        calendar = (await client.get("/api/v1/calendar")).json()
    assert len(h.requests) == before
    return response.json(), episodes, calendar


async def test_collects_identifiers_and_fills_missing_fields(h, settings):
    first = await h.add(100)
    second = await h.add(101)
    conflict = await h.add(102, "Conflict")
    ambiguous = await h.add(103, "Ambiguous")
    manual = await h.add(None, "Same name")
    async with h.factory() as session:
        session.add(
            TitleDetails(
                title_id=second,
                anilist_id=101,
                genres=["Drama"],
                average_score=80,
                collected_at=h.clock.now(),
                next_refresh_at=h.clock.now() + timedelta(days=1),
            )
        )
        await session.commit()

    h.omit_ann_once = True
    outcomes = await h.runner().run()
    assert all(value != "failed" for value in outcomes.values()), outcomes

    payload, episodes, calendar = await read_title(settings, h, first)
    assert payload["id"] == first
    details = payload["details"]
    assert details["genres"] == ["Adventure"]
    assert details["studios"] == [{"name": "ANN Studio"}]
    assert details["provenance"]["genres"]["source"] == "ann"
    assert "anime.php?id=10" in details["provenance"]["genres"]["url"]
    assert "average_score" not in details
    assert "alternative_score" not in details
    assert payload["poster_url"].startswith("/posters/tmdb-")
    identifiers = {item["provider"]: item for item in payload["supplemental"]["identifiers"]}
    assert identifiers["ann"]["id"] == "10"
    assert identifiers["ann"]["mapping_sources"] == ["fribb", "wikidata"]
    assert identifiers["anilist"]["id"] == "100"

    assert payload["history"] == []
    assert payload["popularity"] is None
    assert payload["supplemental"]["popularity"][0]["source"] == "animeschedule"
    assert payload["supplemental"]["popularity"][0]["points"][0]["value"] == "42.0000"

    by_episode = {item["episode"]: item for item in episodes["items"]}
    assert set(by_episode) == {3, 6, 8}
    assert by_episode[3]["source"] == "animeschedule"
    assert by_episode[6]["source"] == "shoboi"
    assert by_episode[6]["channel"] == "Tokyo MX"
    assert by_episode[8]["source"] == "tvmaze"
    assert any(
        item["title_id"] == first and item.get("source") == "ann" for item in calendar["items"]
    )

    primary, _, _ = await read_title(settings, h, second)
    assert primary["details"]["genres"] == ["Drama"]
    assert primary["details"]["average_score"] == 80
    assert primary["details"]["provenance"]["genres"]["source"] == "anilist"
    assert primary["details"]["provenance"]["studios"]["source"] == "ann"

    unresolved, _, _ = await read_title(settings, h, conflict)
    conflict_ids = {item["provider"]: item for item in unresolved["supplemental"]["identifiers"]}
    assert conflict_ids["ann"]["status"] == "ambiguous"
    assert conflict_ids["ann"]["id"] is None

    ambiguous_payload, _, _ = await read_title(settings, h, ambiguous)
    ambiguous_ids = {
        item["provider"]: item for item in ambiguous_payload["supplemental"]["identifiers"]
    }
    assert ambiguous_ids["wikidata"]["status"] == "ambiguous"

    manual_payload, _, _ = await read_title(settings, h, manual)
    assert "details" not in manual_payload

    for request in h.requests:
        if request.url.host != "api.themoviedb.org":
            assert "tmdb-test-key" not in str(request.url)
        if request.url.host != "animeschedule.net":
            assert "authorization" not in request.headers

    count = len(h.requests)
    await h.runner().run()
    assert len(h.requests) == count

    new_title = await h.add(104, "New title")
    await h.runner().run()
    local = [
        row
        for row in await h.rows(TitleExternalId)
        if row.title_id == new_title and row.mapping_source == "local"
    ]
    assert local[0].external_id == "104"


async def test_provider_failure_preserves_data_and_isolates_other_providers(h, settings):
    title_id = await h.add(100)
    await h.runner().run()
    h.clock.value += timedelta(days=8)
    h.failures["cdn.animenewsnetwork.com"] = (429, {"Retry-After": "7200"})
    h.failures["query.wikidata.org"] = (500, {})

    outcomes = await h.runner().run()
    assert outcomes["ann"] == "failed"
    assert outcomes["wikidata"] == "failed"
    assert outcomes["fribb"].startswith("collected:")

    records = {row.source: row for row in await h.rows(TitleSourceRecord)}
    assert "ann" in records and "wikidata" in records
    statuses = {row.provider: row for row in await h.rows(SourceStatus)}
    assert statuses["ann"].cooldown_until >= h.clock.now() + timedelta(hours=2)
    assert statuses["fribb"].failures == 0

    before = len(h.requests)
    outcomes = await h.runner().run()
    assert outcomes["ann"] == "cooldown"
    assert not any(
        request.url.host == "cdn.animenewsnetwork.com" for request in h.requests[before:]
    )

    h.failures.clear()
    h.clock.value += timedelta(hours=3)
    outcomes = await h.runner().run()
    assert outcomes["ann"].startswith("collected:")
    payload, _, _ = await read_title(settings, h, title_id)
    assert payload["details"]["provenance"]["studios"]["source"] == "ann"


async def test_optional_sources_are_disabled_and_cached_data_expires(h, settings):
    title_id = await h.add(100)
    await h.runner(enabled=set()).run()
    assert not any(
        request.url.host in ("animeschedule.net", "api.themoviedb.org", "image.tmdb.org")
        for request in h.requests
    )
    payload, _, _ = await read_title(settings, h, title_id, enabled=False)
    assert payload["poster_url"].startswith("/posters/tvmaze-")

    await h.runner().run()
    payload, _, _ = await read_title(settings, h, title_id)
    tmdb_path = payload["poster_url"]
    assert tmdb_path.startswith("/posters/tmdb-")

    disabled, episodes, _ = await read_title(settings, h, title_id, enabled=False)
    assert disabled["poster_url"] is None
    assert all(item["source"] != "animeschedule" for item in episodes["items"])
    assert disabled["supplemental"]["popularity"] == []

    await h.runner(enabled=set()).run()
    assert not any(row.source == "animeschedule" for row in await h.rows(SourceEpisode))
    assert not await h.rows(SourcePopularity)
    assert not (h.root / tmdb_path.rsplit("/", 1)[1]).exists()

    await h.runner().run()
    posters = await h.rows(SourcePoster)
    assert len(posters) == 1

    # AniList remains the preferred poster when its own image becomes available.
    collector = PosterCollector(h.posters, None)
    assert collector.existing("100", posters[0].path) is None

    h.failures["api.themoviedb.org"] = (500, {})
    h.clock.value += timedelta(days=151)
    await h.runner().run()
    assert not any(
        row.source == "tmdb" and row.expires_at <= h.clock.now()
        for row in await h.rows(SourcePoster)
    )


async def test_anilist_episodes_and_calendar_take_priority(h, settings):
    title_id = await h.add(100)
    await h.runner().run()
    now = h.clock.now()
    async with h.factory() as session:
        session.add(
            EpisodeAiring(
                anilist_id=900,
                media_id=100,
                title_id=title_id,
                label_en="Same name",
                label_uk="Same name",
                episode=3,
                airing_at=now + timedelta(hours=4),
                collected_at=now,
            )
        )
        session.add(
            CalendarEvent(
                title_id=title_id,
                event_date=(now + timedelta(days=1)).date(),
                kind="premiere",
                label_en="Same name",
                label_uk="Same name",
                source="anilist",
                external_id="100:premiere",
            )
        )
        await session.commit()

    _, episodes, calendar = await read_title(settings, h, title_id)
    third = [item for item in episodes["items"] if item["episode"] == 3]
    assert len(third) == 1 and third[0]["source"] == "anilist"
    premieres = [
        item
        for item in calendar["items"]
        if item["title_id"] == title_id and item["kind"] == "premiere"
    ]
    assert len(premieres) == 1
    assert "source_url" not in premieres[0]


async def test_ukrainian_fallback_and_rejected_tvmaze_data(h, settings):
    title_id = await h.add(100)
    await h.runner(enabled=set()).run()
    payload, _, _ = await read_title(settings, h, title_id, enabled=False)
    assert payload["name_uk"] == "Українська назва"
    assert payload["supplemental"]["provenance"]["name_uk"]["source"] == "wikidata"
    poster = payload["poster_url"]
    assert poster.startswith("/posters/tvmaze-")

    original = h.handle

    def multi_season(request):
        response = original(request)
        if request.url.host == "api.tvmaze.com" and response.status_code == 200:
            body = response.json()
            body["_embedded"]["seasons"].append({"number": 2})
            return httpx.Response(200, json=body)
        return response

    h.handle = multi_season
    h.clock.value += timedelta(days=3)
    h.failures["api.tvmaze.com"] = (500, {})
    outcomes = await h.runner(enabled=set()).run()
    assert outcomes["tvmaze"] == "failed"
    assert any(row.source == "tvmaze" for row in await h.rows(TitleSourceRecord))

    h.failures.clear()
    h.clock.value += timedelta(hours=2)
    outcomes = await h.runner(enabled=set()).run()
    assert outcomes["tvmaze"].startswith("collected:")
    assert not any(row.source == "tvmaze" for row in await h.rows(TitleSourceRecord))
    assert not any(row.source == "tvmaze" for row in await h.rows(SourceEpisode))
    assert not await h.rows(SourcePoster)
    assert not (h.root / poster.rsplit("/", 1)[1]).exists()

    async with h.factory() as session:
        title = await session.get(Title, title_id)
        assert title.name_uk == "Same name"
        assert title.poster_path is None
        title.name_uk = "Назва адміністратора"
        await session.commit()

    payload, _, _ = await read_title(settings, h, title_id, enabled=False)
    assert payload["name_uk"] == "Назва адміністратора"
    assert payload["supplemental"]["provenance"]["name_uk"]["source"] == "local"
    assert payload["poster_url"] is None
