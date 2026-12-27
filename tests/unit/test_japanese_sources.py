import httpx
import pytest

from mvs_index.collection.errors import HttpRateLimitError, ProviderError
from mvs_index.sources.domain import TrackedTitle
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_domain import (
    JapaneseLinks,
    JapaneseRecord,
    TitleMatcher,
    media_wiki_error,
)
from mvs_index.sources.jawikipedia import article_for_title, parse_article
from mvs_index.sources.madb import MadbDatasetReader, literal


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
