import json

import pytest

from mvs_index.analysis.news_summarizer import (
    KNOWN_PRICES,
    MAX_OUTPUT_TOKENS,
    OpenAiNewsSummarizer,
    SummaryInput,
    parse_summary_response,
)
from mvs_index.analysis.news_summary_factory import live_news_summary_job
from mvs_index.collection.anime_news_sources import ANIME_NEWSWIRE, YOMIMONO
from mvs_index.collection.ann_news import headlines_from_rss
from mvs_index.collection.errors import NewsLicenseError
from mvs_index.collection.news_summary_policy import ann_section_allowed, summary_source_allowed
from mvs_index.collection.rss_anime_news import parse_cosmonauta_geek, parse_rss
from mvs_index.settings import Settings

ARTICLE = SummaryInput(
    headline="Studio announces new series",
    text="The studio will release a new animated series next spring with twelve episodes.",
    source="Yomimono",
)


def response(
    uk: str = "Навесні вийде новий аніме-серіал із дванадцяти епізодів.",
    en: str = "A twelve-episode anime will debut in the coming spring.",
    *,
    usage: bool = True,
) -> str:
    body: dict[str, object] = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"content": json.dumps({"uk": uk, "en": en}, ensure_ascii=False)},
            }
        ]
    }
    if usage:
        body["usage"] = {"prompt_tokens": 200, "completion_tokens": 80}
    return json.dumps(body)


def rss(link: str) -> str:
    return f"""<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
    <channel><item><title>Original headline</title><link>{link}</link>
    <pubDate>Sun, 27 Dec 2026 21:03:13 GMT</pubDate>
    <description>Publisher story text.</description>
    <content:encoded><![CDATA[<p>More story text.</p><blockquote>Third-party quote.</blockquote>
    <figure><img src="x"><figcaption>Image caption</figcaption></figure>]]></content:encoded>
    </item></channel></rss>"""


def test_only_permitted_feed_text_is_collected() -> None:
    yomi = parse_rss(rss("https://yomimono.id/story"), YOMIMONO)[0]
    assert yomi.summary_text == "Publisher story text. More story text."
    assert yomi.summary_license == "CC BY 4.0"
    wire = parse_rss(rss("https://animenewswire.com/story"), ANIME_NEWSWIRE)[0]
    assert wire.summary_text is None

    ann = rss("https://www.animenewsnetwork.com/news/2026/story")
    assert headlines_from_rss(ann)[0].summary_text is None
    assert headlines_from_rss(ann, include_summary_text=True)[0].summary_text
    review = rss("https://www.animenewsnetwork.com/review/story")
    assert headlines_from_rss(review, include_summary_text=True)[0].summary_text is None


def test_cosmonauta_requires_licensed_feed() -> None:
    data = {
        "licenca": "CC BY 4.0 (cite Cosmonauta Geek)",
        "itens": [
            {
                "data": "2026-12-27 16:02:29",
                "titulo": "Notícia",
                "resumo": "Texto licenciado.",
                "url": "https://cosmonautageek.com/noticias/1",
            }
        ],
    }
    item = parse_cosmonauta_geek(json.dumps(data))[0]
    assert item.summary_text == "Texto licenciado."
    assert item.summary_license == "CC BY 4.0"
    data["licenca"] = "All rights reserved"
    with pytest.raises(NewsLicenseError):
        parse_cosmonauta_geek(json.dumps(data))


@pytest.mark.parametrize(
    ("source", "url", "license_name", "allowed"),
    [
        ("Yomimono", "https://yomimono.id/a", "CC BY 4.0", True),
        ("Yomimono", "https://yomimono.id/a", None, False),
        ("Cosmonauta Geek", "https://cosmonautageek.com/a", "CC BY 4.0", True),
        ("Cosmonauta Geek", "https://cosmonautageek.com/a", None, False),
        ("Anime Newswire", "https://animenewswire.com/a", "CC BY 4.0", False),
        ("Yahoo", "https://finance.yahoo.com/a", "CC BY 4.0", False),
        ("Yomimono", "https://finance.yahoo.com/a", "CC BY 4.0", False),
        ("Anime News Network", "https://www.animenewsnetwork.com/news/a", None, False),
        ("Unknown", "https://example.com/a", "CC BY 4.0", False),
    ],
)
def test_summary_permissions(
    source: str, url: str, license_name: str | None, allowed: bool
) -> None:
    assert summary_source_allowed(source, url, license_name) is allowed


def test_ann_requires_original_content_and_minority() -> None:
    editorial = " ".join(["Редакційний"] * 100)
    url = "https://www.animenewsnetwork.com/news/a"
    assert summary_source_allowed("Anime News Network", url, None, ann_original_content=editorial)
    assert not summary_source_allowed(
        "Anime News Network",
        "https://www.animenewsnetwork.com/news/../review/a",
        None,
        ann_original_content=editorial,
    )
    mixed = [
        ("Anime News Network", "ANN news"),
        ("Yomimono", "First story"),
        ("Cosmonauta Geek", "Second story"),
    ]
    assert ann_section_allowed(mixed, editorial)
    assert not ann_section_allowed(mixed, "")
    assert not ann_section_allowed(mixed[:2], editorial)


async def test_one_request_generates_both_languages() -> None:
    calls: list[dict[str, object]] = []

    class Poster:
        async def post_json(self, url: str, payload: dict[str, object]) -> str:
            calls.append(payload)
            return response()

    model = OpenAiNewsSummarizer(Poster(), "gpt-6-luna", KNOWN_PRICES["gpt-6-luna"])
    request = model.prepare(ARTICLE)
    result = await model.generate(request)
    assert len(calls) == 1
    assert calls[0]["max_completion_tokens"] == MAX_OUTPUT_TOKENS
    assert result.summary is not None
    assert result.summary.uk.startswith("Навесні")
    assert result.summary.en.startswith("A twelve")
    assert result.usage is not None
    assert request.max_cost_nano >= model.prices.cost(200, 80)


def test_invalid_output_keeps_token_usage() -> None:
    result = parse_summary_response(response(uk=""), ARTICLE)
    assert result.summary is None
    assert result.usage is not None
    assert result.usage.input_tokens == 200
    copied = parse_summary_response(response(en=ARTICLE.text), ARTICLE)
    assert copied.summary is None
    assert copied.error == "copied_summary"


async def test_missing_key_or_unknown_model_disables_generation(settings: Settings) -> None:
    missing = settings.model_copy(update={"openai_api_key": ""})
    assert live_news_summary_job(missing)._summarizer is None
    unknown = settings.model_copy(
        update={"openai_api_key": "test-key", "news_summary_model": "unknown-model"}
    )
    assert live_news_summary_job(unknown)._summarizer is None
    enabled = settings.model_copy(update={"openai_api_key": "test-key"})
    assert live_news_summary_job(enabled)._summarizer is not None
