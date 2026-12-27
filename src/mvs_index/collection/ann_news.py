from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlparse
from xml.etree import ElementTree

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.news_summary_text import summary_text
from mvs_index.collection.ports import AnimeNewsHeadline, TextFetcher

FEED_URL = "https://www.animenewsnetwork.com/all/rss.xml?ann-edition=us"
SOURCE_NAME = "Anime News Network"
SOURCE_MAX_LENGTH = 120
ANN_IMAGE_HOSTS = {
    "animenewsnetwork.com",
    "www.animenewsnetwork.com",
    "cdn.animenewsnetwork.com",
}


def _http_url(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return text


def safe_ann_image_url(value: str | None) -> str | None:
    """Keep an article image only when ANN itself published that https URL."""
    url = _http_url(value)
    if url is None:
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ANN_IMAGE_HOSTS:
        return None
    return url


class _OgImageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.image_url: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta" or self.image_url is not None:
            return
        data = {key.lower(): value for key, value in attrs if value is not None}
        if data.get("property") == "og:image" or data.get("name") == "twitter:image":
            self.image_url = safe_ann_image_url(data.get("content"))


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


def headlines_from_rss(
    xml_text: str, *, include_summary_text: bool = False
) -> list[AnimeNewsHeadline]:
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
        text = None
        if include_summary_text and urlparse(url).path.startswith("/news/"):
            text = summary_text(_child_text(item, "description"))
        headlines.append(
            AnimeNewsHeadline(
                url=url,
                headline=title,
                source=SOURCE_NAME[:SOURCE_MAX_LENGTH],
                published_at=published,
                summary_text=text,
            )
        )
    return headlines


def image_url_from_article_html(html_text: str) -> str | None:
    """Read the article's published preview image. Skip a missing or unsafe URL."""
    parser = _OgImageParser()
    parser.feed(html_text)
    parser.close()
    return parser.image_url


async def article_image_url(fetcher: TextFetcher, article_url: str) -> str | None:
    parsed = urlparse(article_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in {
        "animenewsnetwork.com",
        "www.animenewsnetwork.com",
    }:
        return None
    try:
        html_text = await fetcher.get_text(article_url)
    except ProviderError:
        return None
    return image_url_from_article_html(html_text)


class AnimeNewsNetworkProvider:
    """Public Anime News Network RSS. Current feed only. No API key."""

    name = "ann"

    def __init__(
        self,
        fetcher: TextFetcher,
        feed_url: str = FEED_URL,
        *,
        include_summary_text: bool = False,
    ) -> None:
        self._fetcher = fetcher
        self._feed_url = feed_url
        self._include_summary_text = include_summary_text

    async def headlines(self) -> list[AnimeNewsHeadline]:
        try:
            body = await self._fetcher.get_text(self._feed_url)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("anime news network rss failed") from exc
        return headlines_from_rss(body, include_summary_text=self._include_summary_text)
