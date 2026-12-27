from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from mvs_index.collection.errors import HttpRateLimitError, ProviderError
from mvs_index.sources.base import FetchContext
from mvs_index.sources.domain import TrackedTitle
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_domain import (
    JapaneseLinks,
    JapaneseRecord,
    TitleMatcher,
    media_wiki_error,
)
from mvs_index.sources.jawikipedia import (
    JapaneseWikipediaProvider,
    article_for_title,
    parse_article,
)
from mvs_index.sources.madb import (
    BASE,
    FIELDS,
    MadbDatasetReader,
    MadbSparqlReader,
    MediaArtsDatabaseProvider,
    literal,
)


async def test_dataset_redirect_cannot_leave_allowed_hosts():
    requests = []

    def handle(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://example.org/data.zip"})

    client = SourceHttpClient(
        "madb", {"github.com"}, interval_seconds=0, transport=httpx.MockTransport(handle)
    )
    with pytest.raises(ProviderError, match="not allowed"):
        await client.get("https://github.com/data.zip", follow_redirects=True)
    assert requests == ["https://github.com/data.zip"]


def test_title_matching_requires_compatible_format_and_year():
    title = TrackedTitle(1, "1", "1", "作品", "作品", format="TV", year=2020)
    movie = JapaneseRecord("C1", "https://example.org/1", ["作品"], formats=("MOVIE",))
    later = JapaneseRecord("C2", "https://example.org/2", ["作品"], formats=("TV",), year=2021)
    matcher = TitleMatcher()
    assert matcher.match(title, [movie, later], JapaneseLinks(), ()).status == "unmatched"
    exact = JapaneseRecord("C3", "https://example.org/3", ["作品"], formats=("TV",), year=2020)
    assert matcher.match(title, [movie, exact], JapaneseLinks(), ()).status == "matched"
    assert matcher.match(title, [exact], JapaneseLinks(ambiguous=True), ()).status == "ambiguous"


def test_wikipedia_original_work_publisher_and_disambiguation():
    page = {
        "pageid": 5,
        "title": "作品",
        "extract": "『作品』は日本の漫画とアニメ。",
        "revisions": [
            {
                "revid": 6,
                "slots": {
                    "main": {
                        "content": (
                            "{{Infobox animanga/Manga\n| 作者 = [[作者名]]\n"
                            "| 出版社 = [[出版社名]]\n}}"
                        )
                    }
                },
            }
        ],
    }
    article = parse_article(page)
    assert article is not None
    record = article_for_title(article, TrackedTitle(1, "1", "1", "作品", "作品"))
    assert record.creators == ["[作者] 作者名"]
    assert record.publishers == ["[原作] 出版社名"]
    assert record.original["infoboxes"][0]["fields"]["出版社"] == "[[出版社名]]"

    page["pageprops"] = {"disambiguation": ""}
    assert parse_article(page).disambiguation


def test_invalid_dataset_and_mediawiki_rate_limit():
    with pytest.raises(ProviderError):
        MadbDatasetReader.parse(b"not a zip")
    with pytest.raises(HttpRateLimitError):
        media_wiki_error("jawikipedia", {"error": {"code": "maxlag"}})
    assert literal('a"b\\c\n') == '"a\\"b\\\\c\\n"'


class Links:
    def __init__(self, links=None):
        self.links = links or {}

    async def load(self, titles, now):
        return self.links


def madb_client(handler):
    return SourceHttpClient(
        "madb",
        {"api.github.com", "github.com", "mediaarts-db.artmuseums.go.jp"},
        interval_seconds=0,
        transport=httpx.MockTransport(handler),
    )


def sparql_response(records):
    reverse = {value: key for key, value in FIELDS.items()}
    bindings = []
    for record in records:
        for key, value in record.items():
            if key == "@id":
                continue
            if key == "@type":
                value = BASE + "data/class#" + value.split(":")[1]
            bindings.append(
                {
                    "s": {"value": record["@id"]},
                    "p": {"value": reverse[key]},
                    "o": {"value": value},
                }
            )
    return httpx.Response(200, json={"results": {"bindings": bindings}})


async def test_video_query_failure_keeps_primary_sparql_results():
    def handle(request):
        query = parse_qs(request.content.decode())["query"][0]
        if "class:AnimationVideoPackageSeries" in query:
            return httpx.Response(500)
        return sparql_response(
            [
                {
                    "@id": BASE + "id/C1",
                    "@type": "class:AnimationTVRegularSeries",
                    "rdfs:label": "テレビ作品",
                }
            ]
        )

    class Datasets:
        version = None

        async def load(self, now):
            return {}

    provider = MediaArtsDatabaseProvider(
        MadbSparqlReader(madb_client(handle)),
        Datasets(),
        Links(),
    )
    titles = [
        TrackedTitle(1, "1", "1", "テレビ作品", "テレビ作品", format="TV"),
        TrackedTitle(2, "2", "2", "ビデオ作品", "ビデオ作品", format="OVA"),
    ]
    result = await provider.fetch(titles, FetchContext(datetime.now(UTC)))
    assert result[1].japanese.status == "matched"
    assert result[1].japanese.records[0].external_id == "C1"
    assert not result[1].partial
    assert result[2].partial


@pytest.mark.parametrize("status", [403, 429])
async def test_github_limit_uses_sparql_and_pauses_dataset_requests(status):
    now = datetime.now(UTC).replace(microsecond=0)
    calls = []

    def handle(request):
        calls.append(request.url.host)
        if request.url.host == "api.github.com":
            return httpx.Response(
                status,
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int((now + timedelta(hours=2)).timestamp())),
                },
            )
        return sparql_response(
            [
                {
                    "@id": BASE + "id/C1",
                    "@type": "class:AnimationTVRegularSeries",
                    "rdfs:label": "作品",
                }
            ]
        )

    clock = SimpleNamespace(value=now)
    clock.now = lambda: clock.value
    client = madb_client(handle)
    provider = MediaArtsDatabaseProvider(
        MadbSparqlReader(client),
        MadbDatasetReader(client, clock=clock, monotonic=lambda: clock.now().timestamp()),
        Links({1: JapaneseLinks(madb_ids=("C1",))}),
    )
    title = TrackedTitle(1, "1", "1", "作品", "作品", format="TV")
    for moment in (now, now + timedelta(hours=1)):
        clock.value = moment
        result = await provider.fetch([title], FetchContext(moment))
        assert result[1].japanese.status == "matched"
        assert result[1].partial
    assert calls.count("api.github.com") == 1
    assert calls.count("mediaarts-db.artmuseums.go.jp") == 2

    clock.value = now + timedelta(hours=2, seconds=1)
    await provider.fetch([title], FetchContext(clock.value))
    assert calls.count("api.github.com") == 2


async def test_dataset_cooldown_starts_when_rate_limit_is_received():
    started = datetime(2026, 1, 1, tzinfo=UTC)
    elapsed = [0.0]
    calls = []

    class Clock:
        def now(self):
            return started + timedelta(seconds=elapsed[0])

    def handle(request):
        calls.append(request.url.host)
        elapsed[0] += 90
        return httpx.Response(429, headers={"Retry-After": "120"})

    reader = MadbDatasetReader(madb_client(handle), clock=Clock(), monotonic=lambda: elapsed[0])
    with pytest.raises(HttpRateLimitError):
        await reader.load(started)

    elapsed[0] = 209
    with pytest.raises(HttpRateLimitError):
        await reader.load(Clock().now())
    assert len(calls) == 1

    elapsed[0] = 210
    with pytest.raises(HttpRateLimitError):
        await reader.load(Clock().now())
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("template", "linked", "expected"),
    [
        ("Movie", False, "unmatched"),
        ("TVAnime", False, "matched"),
        ("Movie", True, "matched"),
    ],
)
async def test_wikipedia_rechecks_format_after_full_article_fetch(template, linked, expected):
    def handle(request):
        form = parse_qs(request.content.decode())
        content = ""
        if "rvsection" not in form:
            content = f"{{{{Infobox animanga/{template}\n| 監督 = 監督名\n}}}}"
        return httpx.Response(
            200,
            json={
                "query": {
                    "pages": [
                        {
                            "pageid": 5,
                            "ns": 0,
                            "title": "作品",
                            "extract": "『作品』は日本のアニメ。",
                            "pageprops": {"wikibase_item": "Q1"},
                            "revisions": [{"revid": 6, "slots": {"main": {"content": content}}}],
                        }
                    ]
                }
            },
        )

    client = SourceHttpClient(
        "jawikipedia",
        {"ja.wikipedia.org"},
        interval_seconds=0,
        transport=httpx.MockTransport(handle),
    )
    links = {1: JapaneseLinks(wikidata_id="Q1", wikipedia_title="作品")} if linked else {}
    provider = JapaneseWikipediaProvider(client, Links(links))
    title = TrackedTitle(1, "1", "1", "作品", "作品", format="TV")
    result = await provider.fetch([title], FetchContext(datetime.now(UTC)))
    match = result[1].japanese
    assert match.status == expected
    if expected == "unmatched":
        assert match.reason == "different_format_or_year"
