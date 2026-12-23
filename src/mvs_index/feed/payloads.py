"""JSON payloads for the public what-came-out feed."""

from __future__ import annotations

from mvs_index.calendar.payloads import calendar_event_payload
from mvs_index.feed.store import FeedCompany, FeedHeadline, FeedItem, FeedPrice


def feed_price_payload(price: FeedPrice | None) -> dict[str, object] | None:
    if price is None:
        return None
    return {
        "session_date": price.session_date.isoformat(),
        "close": str(price.close),
        "volume": None if price.volume is None else str(price.volume),
        "stale": price.stale,
    }


def feed_headline_payload(item: FeedHeadline) -> dict[str, object]:
    return {
        "headline": item.headline,
        "url": item.url,
        "source": item.source,
        "published_at": item.published_at.isoformat(),
        "sentiment_score": None if item.sentiment_score is None else str(item.sentiment_score),
    }


def feed_company_payload(company: FeedCompany) -> dict[str, object]:
    return {
        "symbol": company.symbol,
        "name_en": company.name_en,
        "name_uk": company.name_uk,
        "currency": company.currency,
        "price": feed_price_payload(company.price),
        "headlines": [feed_headline_payload(item) for item in company.headlines],
    }


def feed_item_payload(item: FeedItem, poster_url: str | None = None) -> dict[str, object]:
    payload = calendar_event_payload(item.event, poster_url=poster_url)
    payload["companies"] = [feed_company_payload(company) for company in item.companies]
    return payload
