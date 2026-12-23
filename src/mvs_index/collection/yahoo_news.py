from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import NewsHeadline

NewsLoader = Callable[[str], Sequence[dict[str, Any]]]

SOURCE_MAX_LENGTH = 120
DEFAULT_SOURCE = "Yahoo"
# Yahoo's current list is a snapshot. Do not page older items.
CURRENT_HEADLINE_COUNT = 20


def _nested(value: Any, *keys: str) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _http_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return text


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def parse_published_at(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return moment.astimezone(UTC)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def _source_name(item: dict[str, Any]) -> str:
    content = item.get("content") if isinstance(item.get("content"), dict) else {}
    for candidate in (
        item.get("publisher"),
        _nested(content, "provider", "displayName"),
        item.get("source"),
    ):
        name = _text(candidate)
        if name:
            return name[:SOURCE_MAX_LENGTH]
    return DEFAULT_SOURCE


def _headline_url(item: dict[str, Any]) -> str | None:
    content = item.get("content") if isinstance(item.get("content"), dict) else {}
    for candidate in (
        item.get("link"),
        _nested(content, "canonicalUrl", "url"),
        _nested(content, "clickThroughUrl", "url"),
        content.get("previewUrl"),
    ):
        url = _http_url(candidate)
        if url:
            return url
    return None


def _headline_title(item: dict[str, Any]) -> str | None:
    content = item.get("content") if isinstance(item.get("content"), dict) else {}
    return _text(item.get("title")) or _text(content.get("title"))


def _headline_time(item: dict[str, Any]) -> datetime | None:
    content = item.get("content") if isinstance(item.get("content"), dict) else {}
    for candidate in (
        item.get("providerPublishTime"),
        content.get("pubDate"),
        content.get("displayTime"),
    ):
        published = parse_published_at(candidate)
        if published is not None:
            return published
    return None


def headlines_from_payload(rows: Sequence[dict[str, Any]]) -> list[NewsHeadline]:
    """Keep complete current headlines. Skip items that lack a field we store."""
    headlines: list[NewsHeadline] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = _headline_url(row)
        title = _headline_title(row)
        published = _headline_time(row)
        if url is None or title is None or published is None:
            continue
        if url in seen:
            continue
        seen.add(url)
        headlines.append(
            NewsHeadline(
                url=url,
                headline=title,
                source=_source_name(row),
                published_at=published,
            )
        )
    return headlines


def load_yahoo_news(symbol: str) -> list[dict[str, Any]]:
    """Download the current Yahoo headline list. Does not request older pages."""
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    getter = getattr(ticker, "get_news", None)
    if callable(getter):
        rows = getter(count=CURRENT_HEADLINE_COUNT)
    else:
        rows = ticker.news
    if not rows:
        return []
    return [row for row in rows if isinstance(row, dict)]


class YahooNewsProvider:
    """Ticker news source: Yahoo Finance through yfinance. Current list only."""

    name = "yahoo"

    def __init__(self, loader: NewsLoader | None = None) -> None:
        self._loader = loader or load_yahoo_news

    async def headlines(self, symbol: str) -> list[NewsHeadline]:
        try:
            rows = await asyncio.to_thread(self._loader, symbol)
        except Exception as exc:
            raise ProviderError(f"yahoo news failed for {symbol}") from exc
        return headlines_from_payload(rows)
