from decimal import Decimal

from mvs_index.analysis.journal import DISCLAIMER
from mvs_index.analysis.telegram import (
    envelope,
    format_ratio,
    index_text,
    price_item_text,
    prices_text,
)


def test_format_ratio_keeps_the_stored_sign() -> None:
    assert format_ratio(Decimal("0.0185")) == "+1.85%"
    assert format_ratio(Decimal("-0.02")) == "-2.00%"
    assert format_ratio(None) is None


def test_price_text_uses_the_stored_close_and_marks_missing_data() -> None:
    english = price_item_text(
        language="en",
        symbol="NFLX",
        name_en="Netflix",
        name_uk="Netflix",
        currency="USD",
        close="110",
        session_date="2026-12-18",
        stale=False,
        day_change="0.02",
    )
    ukrainian = price_item_text(
        language="uk",
        symbol="NFLX",
        name_en="Netflix",
        name_uk="Netflix",
        currency="USD",
        close="110",
        session_date="2026-12-18",
        stale=True,
        day_change="0.02",
    )
    missing = price_item_text(
        language="en",
        symbol="NFLX",
        name_en="Netflix",
        name_uk="Netflix",
        currency="USD",
        close=None,
        session_date=None,
        stale=True,
    )
    assert "110 USD" in english
    assert "2026-12-18" in english
    assert "+2.00%" in english
    assert "застаріле" in ukrainian
    assert "no stored close" in missing


def test_index_and_price_envelopes_include_telegram_fields() -> None:
    payload = envelope(
        as_of="2026-12-23T10:00:00+00:00",
        session_date="2026-12-18",
        currency="USD",
        stale=False,
        text_uk=index_text(
            language="uk",
            value="101.5",
            session_date="2026-12-18",
            currency="USD",
            stale=False,
            day_change="0.015",
        ),
        text_en=index_text(
            language="en",
            value="101.5",
            session_date="2026-12-18",
            currency="USD",
            stale=False,
            day_change="0.015",
        ),
    )
    unavailable = prices_text("en", [], any_close=False)
    assert payload["as_of"] == "2026-12-23T10:00:00+00:00"
    assert payload["session_date"] == "2026-12-18"
    assert payload["currency"] == "USD"
    assert payload["stale"] is False
    assert "101.5" in str(payload["text"]["en"])
    assert "Індекс" in str(payload["text"]["uk"])
    assert payload["disclaimer"] == DISCLAIMER
    assert "unavailable" in unavailable
