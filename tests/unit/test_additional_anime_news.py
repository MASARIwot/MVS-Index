import json
from datetime import UTC, datetime, timedelta

import pytest

from mvs_index.collection.anime_news_dedup import NewsDeduplicator, canonical_news_url
from mvs_index.collection.anime_news_sources import (
    ANIME_NEWSWIRE,
    YOMIMONO,
    SummaryPermission,
    summary_permission,
)
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.rss_anime_news import (
    ANIME_NEWSWIRE_FEED,
    COSMONAUTA_GEEK_FEED,
    YOMIMONO_FEED,
    YOMIMONO_HUBS,
    additional_anime_news_providers,
    parse_cosmonauta_geek,
    parse_rss,
)
from tests.unit.fakes import FakeFetcher, anime_headline


def rss(*items: str) -> str:
    return "<rss><channel>" + "".join(f"<item>{item}</item>" for item in items) + "</channel></rss>"


def entry(title: str, link: str, category: str = "") -> str:
    return (
        f"<title>{title}</title><link>{link}</link>"
        f"<pubDate>Sun, 27 Dec 2026 13:18:12 GMT</pubDate>"
        f"<category>{category}</category>"
    )


@pytest.mark.asyncio
async def test_additional_providers_keep_original_headlines_and_links() -> None:
    yomi_url = "https://yomimono.id/blue-box?utm_source=rss"
    wire_url = "https://animenewswire.com/news/frieren/"
    cosmo_url = "https://cosmonautageek.com/noticias/frieren"
    fetcher = FakeFetcher(
        {
            YOMIMONO_FEED: rss(
                entry("Blue Box &amp; More", yomi_url),
                entry("A new video game", "https://yomimono.id/game"),
            ),
            YOMIMONO_HUBS[0]: '<a href="/blue-box?utm_source=rss">Blue Box</a>',
            YOMIMONO_HUBS[1]: "<html></html>",
            ANIME_NEWSWIRE_FEED: rss(
                entry("Frieren Returns", wire_url, "Anime Announcements"),
                entry("VTuber stream", "https://animenewswire.com/news/vtuber/", "VTubers"),
            ),
            COSMONAUTA_GEEK_FEED: json.dumps(
                {
                    "licenca": 'CC BY 4.0 (cite "Cosmonauta Geek" com link)',
                    "itens": [
                        {
                            "titulo": "Frieren ganha nova temporada",
                            "url": cosmo_url,
                            "data": "2026-12-27 16:02:29.000000",
                            "imagem": "https://cosmonautageek.com/image.png",
                        }
                    ],
                }
            ),
        }
    )
    results = [await provider.headlines() for provider in additional_anime_news_providers(fetcher)]
    assert [[(item.headline, item.url, item.source) for item in result] for result in results] == [
        [("Blue Box & More", yomi_url, "Yomimono")],
        [("Frieren Returns", wire_url, "Anime Newswire")],
        [("Frieren ganha nova temporada", cosmo_url, "Cosmonauta Geek")],
    ]
    assert results[2][0].published_at == datetime(2026, 12, 27, 19, 2, 29, tzinfo=UTC)
    assert all(item.image_url is None for result in results for item in result)


@pytest.mark.parametrize(
    "body", ["<rss>", "<html><body>Unavailable</body></html>", "<!DOCTYPE rss><rss/>"]
)
def test_invalid_additional_rss_fails(body: str) -> None:
    with pytest.raises(ProviderError):
        parse_rss(body, YOMIMONO)


def test_rss_skips_foreign_and_unsafe_links() -> None:
    body = rss(
        entry("Foreign", "https://example.com/article"),
        entry("Unsafe", "javascript:alert(1)"),
        entry("Malformed", "https://[invalid"),
        entry("Valid", "https://animenewswire.com/news/valid/"),
    )
    assert [item.headline for item in parse_rss(body, ANIME_NEWSWIRE)] == ["Valid"]


@pytest.mark.parametrize(
    "body",
    ["invalid", "[]", '{"itens": []}', '{"licenca": "All rights reserved", "itens": []}'],
)
def test_cosmonauta_requires_valid_licensed_feed(body: str) -> None:
    with pytest.raises(ProviderError):
        parse_cosmonauta_geek(body)


def test_deduplication_matches_equivalent_links_and_recent_headlines() -> None:
    original = anime_headline("https://www.animenewsnetwork.com/news/one", "Blue Box Gets Season 3")
    dedup = NewsDeduplicator([original])
    assert dedup.contains(
        anime_headline(
            "http://animenewsnetwork.com/news/one/?utm_source=rss#top",
            "Different headline",
        )
    )
    assert dedup.contains(
        anime_headline("https://yomimono.id/blue-box", "BLUE BOX gets season 3!", "Yomimono")
    )
    assert not dedup.contains(
        anime_headline("https://yomimono.id/blue-box-4", "Blue Box Gets Season 4", "Yomimono")
    )
    assert not dedup.contains(
        anime_headline(
            "https://yomimono.id/later",
            "Blue Box Gets Season 3",
            "Yomimono",
            published_at=original.published_at + timedelta(days=10),
        )
    )
    assert canonical_news_url("https://example.com/a?id=1") != canonical_news_url(
        "https://example.com/a?id=2"
    )


def test_summary_permissions_depend_on_source_and_article() -> None:
    assert (
        summary_permission("Anime News Network", "https://www.animenewsnetwork.com/news/2026/a")
        == SummaryPermission.CONDITIONAL
    )
    assert (
        summary_permission("Anime News Network", "https://www.animenewsnetwork.com/review/a")
        == SummaryPermission.NOT_PERMITTED
    )
    assert summary_permission("Yomimono", "https://yomimono.id/a") == SummaryPermission.ALLOWED
    assert (
        summary_permission("Cosmonauta Geek", "https://cosmonautageek.com/a")
        == SummaryPermission.CONDITIONAL
    )
    assert (
        summary_permission("Anime Newswire", "https://animenewswire.com/a")
        == SummaryPermission.NOT_PERMITTED
    )
    assert summary_permission("Unknown", "https://example.com/a") == SummaryPermission.NOT_PERMITTED


@pytest.mark.parametrize(
    ("first", "second", "duplicate"),
    [
        (
            "Blue Box Anime Gets 3rd Season, Confirms 2 New Cast Members",
            "Blue Box Gets Third Season After Season 2 Finale",
            True,
        ),
        (
            "Charisma TV Anime Streams Main Promotional Video",
            "Charisma — Main Trailer Drops, Streaming Dates Locked",
            True,
        ),
        (
            "Blue Box Anime Gets 3rd Season",
            "Blue Box Anime Gets 4th Season",
            False,
        ),
        (
            "Firefly Wedding Anime Gets 2nd Season in 2027",
            "Ghost Meets Gal! — Season 2 Confirmed for 2027 at the Finale",
            False,
        ),
        (
            "Merry Christmas 2026 From Around the Anime World, Part IX",
            "Merry Christmas 2026 From Around the Anime World, Part X",
            False,
        ),
        (
            "Top 10 Anime of 2026 — The Year That Refused to Calm Down",
            "Top 10 Shonen Anime of 2026 — Jump Ruled the Year Again",
            False,
        ),
        (
            "Blue Box Anime Reveals Trailer",
            "Blue Box Anime Opens Exhibition",
            False,
        ),
        (
            "Blue Box Gets TV Anime",
            "Blue Box Anime Announced",
            True,
        ),
        (
            "Blue Box Gets Anime",
            "Blue Box Gets Film",
            False,
        ),
        (
            "Blue Box Season 3 Anime Trailer",
            "Blue Box Season 3 Anime Opens Exhibition",
            False,
        ),
    ],
)
def test_similar_headlines_preserve_distinct_stories(
    first: str, second: str, duplicate: bool
) -> None:
    dedup = NewsDeduplicator([anime_headline("https://www.animenewsnetwork.com/news/a", first)])
    assert dedup.contains(anime_headline("https://yomimono.id/b", second, "Yomimono")) is duplicate
