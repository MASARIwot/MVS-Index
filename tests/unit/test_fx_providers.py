from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from mvs_index.analysis.fx import rate_on_or_before
from mvs_index.collection.frankfurter import FrankfurterUsdJpyProvider, parse_frankfurter_payload
from mvs_index.collection.nbu import NbuUsdUahProvider, parse_nbu_payload
from tests.unit.fakes import FakeFetcher

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_frankfurter_range_keeps_published_ecb_dates() -> None:
    rows = parse_frankfurter_payload((FIXTURES / "frankfurter_usdjpy.json").read_text(encoding="utf-8"))
    assert [row.rate_date for row in rows] == [
        date(2026, 12, 18),
        date(2026, 12, 21),
        date(2026, 12, 22),
    ]
    assert rows[-1].rate == Decimal("161.68")
    assert rows[-1].source == "ecb"


def test_frankfurter_weekend_keeps_the_published_date() -> None:
    rows = parse_frankfurter_payload((FIXTURES / "frankfurter_weekend.json").read_text(encoding="utf-8"))
    assert rows[0].rate_date == date(2026, 12, 18)
    assert rows[0].rate == Decimal("161.5")


def test_nbu_fixture_parses_official_usd_rate() -> None:
    rows = parse_nbu_payload((FIXTURES / "nbu_usd.json").read_text(encoding="utf-8"))
    assert rows[0].rate_date == date(2026, 12, 18)
    assert rows[1].rate == Decimal("45.2247")
    assert rows[1].quote == "UAH"
    assert rows[1].source == "nbu"


def test_missing_nbu_rate_does_not_invent_a_number() -> None:
    rows = parse_nbu_payload((FIXTURES / "nbu_missing.json").read_text(encoding="utf-8"))
    assert rows == []
    series = {date(2026, 12, 21): Decimal("45.2247")}
    quote = rate_on_or_before(series, date(2026, 12, 22))
    assert quote.rate == Decimal("45.2247")
    assert quote.rate_date == date(2026, 12, 21)
    assert quote.stale is True


@pytest.mark.asyncio
async def test_providers_read_fixture_http_bodies() -> None:
    fetcher = FakeFetcher(
        {
            "frankfurter.app": (FIXTURES / "frankfurter_usdjpy.json").read_text(encoding="utf-8"),
            "bank.gov.ua": (FIXTURES / "nbu_usd.json").read_text(encoding="utf-8"),
        }
    )
    jpy = await FrankfurterUsdJpyProvider(fetcher).rates(date(2026, 12, 18), date(2026, 12, 22))
    uah = await NbuUsdUahProvider(fetcher).rates(date(2026, 12, 18), date(2026, 12, 22))
    assert jpy[-1].rate == Decimal("161.68")
    assert uah[-1].rate_date == date(2026, 12, 21)
