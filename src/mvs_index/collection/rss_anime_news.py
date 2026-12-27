"""Additional public anime news feeds. Text is retained only from permitted sources."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from mvs_index.collection.anime_news_sources import (
    ANIME_NEWSWIRE,
    COSMONAUTA_GEEK,
    YOMIMONO,
    AnimeNewsSource,
)
from mvs_index.collection.ann_news import parse_rss_datetime
from mvs_index.collection.errors import NewsLicenseError, ProviderError
from mvs_index.collection.news_summary_text import summary_text
from mvs_index.collection.ports import AnimeNewsHeadline, AnimeNewsProvider, TextFetcher

YOMIMONO_FEED = "https://yomimono.id/feed.xml"
YOMIMONO_HUBS = ("https://yomimono.id/anime", "https://yomimono.id/manga")
ANIME_NEWSWIRE_FEED = "https://animenewswire.com/feed/"
COSMONAUTA_GEEK_FEED = "https://cosmonautageek.com/api/v1/?r=noticias"
DEFAULT_ITEM_LIMIT = 30

RssFilter = Callable[[ElementTree.Element], bool]
FeedParser = Callable[[str], list[AnimeNewsHeadline]]


def _headline(
    source: AnimeNewsSource,
    title: object,
    link: object,
    published: datetime | None,
) -> AnimeNewsHeadline | None:
    if not isinstance(title, str) or not isinstance(link, str) or published is None:
        return None
    title = title.strip()
    link = link.strip()
    if not title or not link or "\x00" in title or "\x00" in link:
        return None
    try:
        parsed = urlsplit(link)
        host = (parsed.hostname or "").lower()
        if (
            parsed.scheme not in {"http", "https"}
            or host not in source.hosts
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
    except ValueError:
        return None
    return AnimeNewsHeadline(
        url=link,
        headline=title,
        source=source.name,
        published_at=published.astimezone(UTC),
    )


def _latest(items: list[AnimeNewsHeadline], limit: int) -> list[AnimeNewsHeadline]:
    unique: dict[str, AnimeNewsHeadline] = {}
    for item in items:
        unique.setdefault(item.url, item)
    return sorted(unique.values(), key=lambda item: item.published_at, reverse=True)[:limit]


def parse_rss(
    body: str,
    source: AnimeNewsSource,
    include: RssFilter | None = None,
    limit: int = DEFAULT_ITEM_LIMIT,
) -> list[AnimeNewsHeadline]:
    if re.search(r"<!(?:DOCTYPE|ENTITY)", body, re.IGNORECASE):
        raise ProviderError(f"{source.key} feed contains unsupported XML declarations")
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise ProviderError(f"{source.key} feed is not valid XML") from exc
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ProviderError(f"{source.key} feed is not RSS")
    items: list[AnimeNewsHeadline] = []
    for entry in channel.findall("item"):
        if include is not None and not include(entry):
            continue
        item = _headline(
            source,
            entry.findtext("title"),
            entry.findtext("link"),
            parse_rss_datetime(entry.findtext("pubDate")),
        )
        if item is not None:
            if source == YOMIMONO:
                text = summary_text(
                    entry.findtext("description"),
                    entry.findtext("{http://purl.org/rss/1.0/modules/content/}encoded"),
                )
                if text:
                    item = replace(item, summary_text=text, summary_license=YOMIMONO.license_name)
            items.append(item)
    return _latest(items, limit)


def parse_cosmonauta_geek(body: str, limit: int = DEFAULT_ITEM_LIMIT) -> list[AnimeNewsHeadline]:
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise ProviderError("cosmonautageek feed is not valid JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("itens"), list):
        raise ProviderError("cosmonautageek feed has an unexpected format")
    license_text = data.get("licenca")
    if not isinstance(license_text, str) or not license_text.startswith("CC BY 4.0"):
        raise NewsLicenseError("cosmonautageek feed does not declare the expected license")
    zone = ZoneInfo("America/Sao_Paulo")
    items: list[AnimeNewsHeadline] = []
    for entry in data["itens"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("data"), str):
            continue
        try:
            published = datetime.fromisoformat(entry["data"])
        except ValueError:
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=zone)
        item = _headline(COSMONAUTA_GEEK, entry.get("titulo"), entry.get("url"), published)
        if item is not None:
            entry_license = entry.get("licenca", license_text)
            if isinstance(entry_license, str) and entry_license.startswith("CC BY 4.0"):
                text = summary_text(entry.get("resumo"))
                if text:
                    item = replace(
                        item,
                        summary_text=text,
                        summary_license=COSMONAUTA_GEEK.license_name,
                    )
            items.append(item)
    return _latest(items, limit)


def anime_newswire_item(entry: ElementTree.Element) -> bool:
    categories = {
        (category.text or "").strip().casefold() for category in entry.findall("category")
    }
    if categories & {"vtubers", "top 10"}:
        return False
    return bool(
        categories & {"anime announcements", "new anime announced", "anime production news"}
    )


class FeedAnimeNewsProvider:
    """Fetch one public feed and parse it with the publisher's parser."""

    def __init__(
        self,
        source: AnimeNewsSource,
        feed_url: str,
        fetcher: TextFetcher,
        parser: FeedParser,
    ) -> None:
        self.name = source.key
        self._feed_url = feed_url
        self._fetcher = fetcher
        self._parser = parser

    async def headlines(self) -> list[AnimeNewsHeadline]:
        try:
            body = await self._fetcher.get_text(self._feed_url)
            return await asyncio.to_thread(self._parser, body)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(f"{self.name} news feed failed") from exc


class _Links(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__()
        self._base = base
        self.links: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if href:
            try:
                self.links.add(urljoin(self._base, href).rstrip("/"))
            except ValueError:
                return


class YomimonoAnimeNewsProvider:
    """Keep Yomimono RSS headlines that its anime and manga sections list."""

    name = YOMIMONO.key

    def __init__(self, fetcher: TextFetcher) -> None:
        self._fetcher = fetcher
        self._rss: AnimeNewsProvider = FeedAnimeNewsProvider(
            YOMIMONO,
            YOMIMONO_FEED,
            fetcher,
            lambda body: parse_rss(body, YOMIMONO, limit=100),
        )

    async def headlines(self) -> list[AnimeNewsHeadline]:
        try:
            headlines = await self._rss.headlines()
            pages = await asyncio.gather(
                *(self._fetcher.get_text(hub) for hub in YOMIMONO_HUBS),
                return_exceptions=True,
            )
            links: set[str] = set()
            failures = 0
            for hub, page in zip(YOMIMONO_HUBS, pages, strict=True):
                if isinstance(page, BaseException):
                    if isinstance(page, asyncio.CancelledError):
                        raise page
                    failures += 1
                    continue
                parser = _Links(hub)
                parser.feed(page)
                parser.close()
                links.update(parser.links)
            if failures == len(YOMIMONO_HUBS):
                raise ProviderError("yomimono topic pages failed")
            return [item for item in headlines if item.url.rstrip("/") in links][
                :DEFAULT_ITEM_LIMIT
            ]
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("yomimono news feed failed") from exc


def additional_anime_news_providers(fetcher: TextFetcher) -> list[AnimeNewsProvider]:
    return [
        YomimonoAnimeNewsProvider(fetcher),
        FeedAnimeNewsProvider(
            ANIME_NEWSWIRE,
            ANIME_NEWSWIRE_FEED,
            fetcher,
            lambda body: parse_rss(body, ANIME_NEWSWIRE, anime_newswire_item),
        ),
        FeedAnimeNewsProvider(
            COSMONAUTA_GEEK,
            COSMONAUTA_GEEK_FEED,
            fetcher,
            parse_cosmonauta_geek,
        ),
    ]
