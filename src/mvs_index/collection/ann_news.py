from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from xml.etree import ElementTree

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import AnimeNewsHeadline, TextFetcher

FEED_URL = "https://www.animenewsnetwork.com/all/rss.xml?ann-edition=us"
SOURCE_NAME = "Anime News Network"
SOURCE_MAX_LENGTH = 120


def _http_url(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return text


def _text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def parse_rss_datetime(value: str | None) -> datetime | None:
    text = _text(value)
    if text is None:
        return None
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def _child_text(item: ElementTree.Element, tag: str) -> str | None:
    child = item.find(tag)
    if child is None:
        return None
    return child.text


def headlines_from_rss(xml_text: str) -> list[AnimeNewsHeadline]:
    """Keep complete current RSS items. Skip items that lack a field we store."""
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError as exc:
        raise ProviderError("anime news rss is not valid xml") from exc

    headlines: list[AnimeNewsHeadline] = []
    seen: set[str] = set()
    for item in root.findall("./channel/item"):
        url = _http_url(_child_text(item, "link"))
        title = _text(_child_text(item, "title"))
        published = parse_rss_datetime(_child_text(item, "pubDate"))
        if url is None or title is None or published is None:
            continue
        if url in seen:
            continue
        seen.add(url)
        headlines.append(
            AnimeNewsHeadline(
                url=url,
                headline=title,
                source=SOURCE_NAME[:SOURCE_MAX_LENGTH],
                published_at=published,
            )
        )
    return headlines


class AnimeNewsNetworkProvider:
    """Public Anime News Network RSS. Current feed only. No API key."""

    name = "ann"

    def __init__(self, fetcher: TextFetcher, feed_url: str = FEED_URL) -> None:
        self._fetcher = fetcher
        self._feed_url = feed_url

    async def headlines(self) -> list[AnimeNewsHeadline]:
        try:
            body = await self._fetcher.get_text(self._feed_url)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("anime news network rss failed") from exc
        return headlines_from_rss(body)
