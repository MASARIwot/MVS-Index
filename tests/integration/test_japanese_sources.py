import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import delete, select
from tests.integration.test_anilist_schedule import MutableClock
from tests.integration.test_mentions import _reset_mentions

from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import Title, TitleDetails
from mvs_index.db.source_models import JapaneseSourceRecord, SourceStatus, TitleExternalId
from mvs_index.sources.http import USER_AGENT, SourceHttpClient
from mvs_index.sources.identifiers import IdentifierRepository
from mvs_index.sources.japanese_links import WikidataJapaneseLinks
from mvs_index.sources.japanese_storage import JapaneseSourceStorage
from mvs_index.sources.jawikipedia import JapaneseWikipediaProvider
from mvs_index.sources.madb import (
    BASE,
    FIELDS,
    MadbDatasetReader,
    MadbSparqlReader,
    MediaArtsDatabaseProvider,
)
from mvs_index.sources.runner import SupplementalRunner

pytestmark = pytest.mark.integration


def archive(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as output:
        output.writestr("metadata.json", json.dumps({"@graph": entries}, ensure_ascii=False))
    return buffer.getvalue()


def anime(identifier, name, **fields):
    return {
        "@id": f"{BASE}id/{identifier}",
        "@type": "class:AnimationTVRegularSeries",
        "rdfs:label": name,
        "schema:name": [name, {"@value": "ヨミ", "@language": "ja-hrkt"}],
        "schema:startDate": "2020-04-01",
        **fields,
    }


class JapaneseHarness:
    def __init__(self, tmp_path):
        self.factory = get_session_factory()
        self.clock = MutableClock(datetime.now(UTC).replace(microsecond=0))
        self.posters = PosterLibrary(tmp_path)
        self.requests = []
        self.fail = set()
        self.dataset = [
            anime(
                "C1",
                "テスト作品",
                **{
                    "schema:creator": "原作者　太郎",
                    "schema:publisher": "テスト出版社",
                    "schema:description": "作品の説明。",
                },
            ),
            anime("C2", "重複作品"),
            anime("C3", "重複作品"),
        ]
        self.wiki = {
            "テスト作品": self.page(11, "テスト作品", "Q1"),
            "重複作品": self.page(12, "重複作品", "Q2"),
            "重複作品 (アニメ)": self.page(13, "重複作品 (アニメ)", "Q3"),
        }

    @staticmethod
    def page(page_id, title, qid):
        return {
            "pageid": page_id,
            "ns": 0,
            "title": title,
            "lastrevid": 100 + page_id,
            "extract": f"『{title}』は、日本のテレビアニメ。\n次の段落。",
            "pageprops": {"wikibase_item": qid},
            "revisions": [
                {
                    "revid": 100 + page_id,
                    "slots": {
                        "main": {
                            "content": (
                                "{{Infobox animanga/TVAnime\n"
                                "| 原作 = [[山田太郎]]<ref>注</ref>\n"
                                "| 監督 = [[佐藤花子]]\n"
                                "| 出版社 = [[日本語出版社]]\n"
                                "}}"
                            )
                        }
                    },
                }
            ],
        }

    def client(self, name, hosts):
        async def no_sleep(_):
            return None

        return SourceHttpClient(
            name,
            set(hosts),
            interval_seconds=0,
            transport=httpx.MockTransport(self.handle),
            sleep=no_sleep,
        )

    def runner(self):
        links = WikidataJapaneseLinks(self.client("wikidata", {"www.wikidata.org"}))
        madb = self.client(
            "madb",
            {
                "mediaarts-db.artmuseums.go.jp",
                "api.github.com",
                "github.com",
                "release-assets.githubusercontent.com",
            },
        )
        return SupplementalRunner(
            self.factory,
            [
                MediaArtsDatabaseProvider(MadbSparqlReader(madb), MadbDatasetReader(madb), links),
                JapaneseWikipediaProvider(self.client("jawikipedia", {"ja.wikipedia.org"}), links),
            ],
            self.posters,
            clock=self.clock,
            jitter=False,
        )

    def handle(self, request):
        self.requests.append(request)
        assert request.headers["User-Agent"] == USER_AGENT
        host = request.url.host
        if host in self.fail:
            return httpx.Response(429, headers={"Retry-After": "7200"})
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        if host == "www.wikidata.org":
            return httpx.Response(
                200,
                json={
                    "entities": {
                        "Q1": {
                            "id": "Q1",
                            "labels": {"ja": {"value": "テスト作品"}},
                            "claims": {
                                prop: [
                                    {
                                        "rank": "normal",
                                        "mainsnak": {
                                            "snaktype": "value",
                                            "datavalue": {"value": value},
                                        },
                                    }
                                ]
                                for prop, value in (("P8729", "100"), ("P7886", "C1"))
                            },
                            "sitelinks": {"jawiki": {"title": "テスト作品"}},
                        }
                    }
                },
            )
        if host == "api.github.com":
            return httpx.Response(
                200,
                json={
                    "tag_name": "1.2.23",
                    "assets": [
                        {
                            "name": f"metadata{number}_json.zip",
                            "browser_download_url": (
                                "https://github.com/mediaarts-db/dataset/releases/download/"
                                f"1.2.23/metadata{number}_json.zip"
                            ),
                        }
                        for number in ("207", "208", "210", "205")
                    ],
                },
            )
        if host == "github.com":
            return httpx.Response(
                302,
                headers={
                    "Location": "https://release-assets.githubusercontent.com/"
                    + request.url.path.rsplit("/", 1)[-1]
                },
            )
        if host == "release-assets.githubusercontent.com":
            entries = self.dataset if request.url.path.endswith("207_json.zip") else []
            return httpx.Response(200, content=archive(entries))
        if host == "mediaarts-db.artmuseums.go.jp":
            query = form["query"]
            bindings = []
            if "class:AnimationTVRegularSeries" in query:
                reverse = {value: key for key, value in FIELDS.items()}
                for entry in self.dataset:
                    if entry["@id"] not in query and f'"{entry["rdfs:label"]}"' not in query:
                        continue
                    for key, value in entry.items():
                        if key == "@id":
                            continue
                        items = value if isinstance(value, list) else [value]
                        for item in items:
                            language = ""
                            kind = "literal"
                            if isinstance(item, dict):
                                language = item.get("@language", "")
                                item = item["@value"]
                            if key == "@type":
                                item = BASE + "data/class#" + item.split(":")[1]
                                kind = "uri"
                            bindings.append(
                                {
                                    "s": {"type": "uri", "value": entry["@id"]},
                                    "p": {"type": "uri", "value": reverse[key]},
                                    "o": {"type": kind, "value": item},
                                    "lang": {"type": "literal", "value": language},
                                }
                            )
            return httpx.Response(200, json={"results": {"bindings": bindings}})
        if host == "ja.wikipedia.org":
            if form.get("list") == "search":
                return httpx.Response(200, json={"query": {"search": []}})
            pages = [
                self.wiki.get(name, {"ns": 0, "title": name, "missing": True})
                for name in form["titles"].split("|")
            ]
            return httpx.Response(200, json={"query": {"pages": pages}})
        raise AssertionError(f"unexpected host {host}")

    async def add(self, external_id, name, mapped=False):
        async with self.factory() as session:
            title = Title(kind="anime", name_en=name, name_uk=name, external_id=str(external_id))
            session.add(title)
            await session.flush()
            session.add(
                TitleDetails(
                    title_id=title.id,
                    anilist_id=external_id,
                    description="Primary AniList description",
                    genres=[],
                    studios=[],
                    format="TV",
                    season_year=2020,
                    next_refresh_at=self.clock.now(),
                )
            )
            if mapped:
                session.add(
                    TitleExternalId(
                        title_id=title.id,
                        mapping_source="wikidata",
                        provider="wikidata",
                        anchor=str(external_id),
                        status="resolved",
                        external_id="Q1",
                        candidates=["Q1"],
                        extra={},
                        collected_at=self.clock.now(),
                    )
                )
            await session.commit()
            return title.id

    async def records(self):
        async with self.factory() as session:
            return list(
                (
                    await session.execute(
                        select(JapaneseSourceRecord).order_by(JapaneseSourceRecord.id)
                    )
                ).scalars()
            )


@pytest.fixture
async def h(api_client, tmp_path):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            await _reset_mentions(session)
            await session.execute(delete(SourceStatus))
            await session.commit()

    await reset()
    yield JapaneseHarness(tmp_path)
    await reset()


async def test_collects_maps_and_serves_japanese_records(h, api_client):
    matched = await h.add(100, "Test Anime", mapped=True)
    ambiguous = await h.add(101, "重複作品")
    missing = await h.add(102, "存在しない作品")

    outcomes = await h.runner().run()
    assert outcomes == {"madb": "collected:3", "jawikipedia": "collected:3"}

    response = await api_client.get(f"/api/v1/titles/{matched}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["details"]["description"] == "Primary AniList description"
    assert payload["name_en"] == "Test Anime"
    sources = {item["source"]: item for item in payload["supplemental"]["japanese"]}
    assert set(sources) == {"madb", "jawikipedia"}
    assert sources["madb"]["titles"] == ["テスト作品"]
    assert sources["madb"]["creators"] == ["原作者　太郎"]
    assert sources["madb"]["publishers"] == ["テスト出版社"]
    assert sources["madb"]["url"] == f"{BASE}id/C1"
    assert {item["channel"] for item in sources["madb"]["original"]["sources"]} == {
        "sparql",
        "dataset",
    }
    wiki = sources["jawikipedia"]
    assert wiki["creators"] == ["[原作] 山田太郎", "[監督] 佐藤花子"]
    assert wiki["publishers"] == ["日本語出版社"]
    assert wiki["description"] == "『テスト作品』は、日本のテレビアニメ。"
    assert wiki["license"] == "CC BY-SA 4.0"

    for title_id in (ambiguous, missing):
        other = (await api_client.get(f"/api/v1/titles/{title_id}")).json()
        assert other["supplemental"]["japanese"] == []

    async with h.factory() as session:
        titles = await IdentifierRepository().load(session, h.clock.now())
        review = await JapaneseSourceStorage().unresolved(session, titles)
    assert {item["status"] for item in review[ambiguous]} == {"ambiguous"}
    assert {item["status"] for item in review[missing]} == {"unmatched"}
    assert all(
        row.title_id is None
        for row in await h.records()
        if row.lookup_title_id in (ambiguous, missing)
    )

    count = len(h.requests)
    assert await h.runner().run() == {"madb": "skipped", "jawikipedia": "skipped"}
    assert len(h.requests) == count


async def test_shared_records_are_left_for_review(h, api_client):
    first = await h.add(100, "テスト作品")
    await h.runner().run()
    second = await h.add(103, "テスト作品")
    await h.runner().run()

    rows = await h.records()
    assert {row.lookup_title_id for row in rows} == {first, second}
    assert all(row.status == "ambiguous" and row.title_id is None for row in rows)
    for title_id in (first, second):
        payload = (await api_client.get(f"/api/v1/titles/{title_id}")).json()
        assert payload["supplemental"]["japanese"] == []


async def test_rate_limit_preserves_data_and_does_not_block_other_source(h, api_client):
    title_id = await h.add(100, "テスト作品")
    runner = h.runner()
    await runner.run()
    h.clock.value += timedelta(days=8)
    h.fail.add("mediaarts-db.artmuseums.go.jp")
    outcomes = await runner.run()
    assert outcomes["madb"] == "failed"
    assert outcomes["jawikipedia"] == "collected:1"

    payload = (await api_client.get(f"/api/v1/titles/{title_id}")).json()
    assert len(payload["supplemental"]["japanese"]) == 2
    async with h.factory() as session:
        status = await session.get(SourceStatus, "madb")
        assert status.cooldown_until >= h.clock.now() + timedelta(hours=2)

        title = await session.get(Title, title_id)
        title.external_id = "999"
        await session.commit()
    payload = (await api_client.get(f"/api/v1/titles/{title_id}")).json()
    assert payload["supplemental"]["japanese"] == []
