from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from mvs_index.calendar.store import StoredCalendarEvent
from mvs_index.feed.day import headline_day, headline_matches_event_day, price_matches_event_day
from mvs_index.feed.mapping import MappedCompany, mapped_companies
from mvs_index.feed.payloads import feed_item_payload
from mvs_index.feed.store import FeedCompany, FeedHeadline, FeedItem, FeedPrice

ROOT = Path(__file__).resolve().parents[2]

NINTENDO = MappedCompany(
    ticker_id=1,
    symbol="7974.T",
    name_en="Nintendo",
    name_uk="Nintendo",
    currency="JPY",
    exchange="XTKS",
)
SONY = MappedCompany(
    ticker_id=2,
    symbol="6758.T",
    name_en="Sony Group",
    name_uk="Sony Group",
    currency="JPY",
    exchange="XTKS",
)
TICKERS = {1: NINTENDO, 2: SONY}


def test_mapping_uses_event_ticker_and_stored_title_links_only() -> None:
    companies = mapped_companies(
        event_ticker_id=1,
        event_title_id=9,
        tickers=TICKERS,
        title_ticker_ids={9: (2,)},
    )
    assert [company.symbol for company in companies] == ["6758.T", "7974.T"]


def test_mapping_stays_empty_without_stored_ticker_or_title_link() -> None:
    assert (
        mapped_companies(
            event_ticker_id=None,
            event_title_id=9,
            tickers=TICKERS,
            title_ticker_ids={},
        )
        == ()
    )
    assert (
        mapped_companies(
            event_ticker_id=None,
            event_title_id=None,
            tickers=TICKERS,
            title_ticker_ids={9: (1,)},
        )
        == ()
    )


def test_mapping_does_not_duplicate_the_same_stored_ticker() -> None:
    companies = mapped_companies(
        event_ticker_id=1,
        event_title_id=9,
        tickers=TICKERS,
        title_ticker_ids={9: (1,)},
    )
    assert [company.symbol for company in companies] == ["7974.T"]


def test_price_join_requires_the_event_session_date() -> None:
    assert price_matches_event_day(date(2026, 4, 5), date(2026, 4, 5))
    assert not price_matches_event_day(date(2026, 4, 4), date(2026, 4, 5))


def test_headline_day_uses_the_mapped_exchange_timezone() -> None:
    published = datetime(2026, 4, 5, 16, 30, tzinfo=UTC)
    assert headline_day(published, "XTKS") == date(2026, 4, 6)
    assert headline_day(published, "XNAS") == date(2026, 4, 5)
    tokyo_morning = datetime(2026, 4, 5, 1, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
    assert headline_matches_event_day(tokyo_morning, date(2026, 4, 5), "XTKS")
    assert not headline_matches_event_day(published, date(2026, 4, 5), "XTKS")


def test_empty_feed_payload_invents_no_companies_or_prices() -> None:
    payload = feed_item_payload(
        FeedItem(
            event=StoredCalendarEvent(
                id=4,
                event_date=date(2026, 4, 5),
                kind="premiere",
                title_en="Season premiere",
                title_uk="Season premiere",
                title_id=9,
                related_title="Example Anime",
                related_title_uk="Example Anime",
                ticker_id=None,
                symbol=None,
            )
        )
    )
    assert payload["title_en"] == "Season premiere"
    assert payload["symbol"] is None
    assert payload["companies"] == []


def test_joined_feed_payload_keeps_stored_price_and_headline() -> None:
    payload = feed_item_payload(
        FeedItem(
            event=StoredCalendarEvent(
                id=4,
                event_date=date(2026, 4, 5),
                kind="premiere",
                title_en="Season premiere",
                title_uk="Season premiere",
                title_id=None,
                related_title=None,
                related_title_uk=None,
                ticker_id=1,
                symbol="7974.T",
            ),
            companies=(
                FeedCompany(
                    symbol="7974.T",
                    name_en="Nintendo",
                    name_uk="Nintendo",
                    currency="JPY",
                    price=FeedPrice(
                        session_date=date(2026, 4, 5),
                        close=Decimal("8500.5"),
                        volume=Decimal("1200"),
                        stale=False,
                    ),
                    headlines=(
                        FeedHeadline(
                            headline="Nintendo announces a new season",
                            url="https://finance.yahoo.com/news/nintendo-season.html",
                            source="Reuters",
                            published_at=datetime(2026, 4, 5, 3, 0, tzinfo=UTC),
                            sentiment_score=Decimal("0.2000"),
                        ),
                    ),
                ),
            ),
        )
    )
    company = payload["companies"][0]
    assert company["price"]["close"] == "8500.5"
    assert company["price"]["session_date"] == "2026-04-05"
    assert company["headlines"][0]["headline"] == "Nintendo announces a new season"


def test_public_page_lists_the_feed_without_invented_events() -> None:
    html = (ROOT / "src/mvs_index/site/public/index.html").read_text()
    script = (ROOT / "src/mvs_index/site/public/app.js").read_text()
    css = (ROOT / "src/mvs_index/site/public/styles.css").read_text()
    assert 'id="feed"' in html
    assert "What came out" in html
    assert 'id="calendar"' in html
    assert 'id="companies"' in html
    assert 'id="favorite-studios"' in html
    assert 'id="facts"' in html
    assert 'id="trends"' in html
    assert 'id="demo"' in html
    assert 'id="news"' in html
    assert 'id="tickers"' in html
    assert 'fetch("/api/v1/feed")' in script
    assert 'fetch("/api/v1/calendar")' in script
    assert 'fetch("/api/v1/prices")' in script
    assert 'fetch("/api/v1/fx")' in script
    assert "No calendar events yet." in script
    assert "price not stored for this date" in script
    assert "ignasi_pattern_s.png" in css
    assert "#222262" in css
    assert "Marck Script" in css
    assert "Scada" in css
    nginx = (ROOT / "nginx/nginx.conf").read_text()
    assert "location ^~ /admin" in nginx
    assert "return 404;" in nginx
