from datetime import date
from decimal import Decimal

from mvs_index.analysis.digest import (
    STATUS_READY,
    STATUS_UNAVAILABLE,
    DigestFacts,
    DigestHeadlineFact,
    DigestIndexFact,
    DigestPriceFact,
    DigestTitleFact,
    FactualDigestComposer,
)
from mvs_index.analysis.journal import DISCLAIMER
from mvs_index.analysis.telegram import DISCLAIMER_UK, NOT_ADVICE_EN, NOT_ADVICE_UK


def _facts(**overrides: object) -> DigestFacts:
    values: dict[str, object] = {
        "session_date": date(2026, 12, 18),
        "currency": "USD",
        "prices": (
            DigestPriceFact(
                symbol="NFLX",
                name_en="Netflix",
                name_uk="Netflix",
                currency="USD",
                session_date=date(2026, 12, 18),
                close=Decimal("110"),
                stale=False,
                day_change=Decimal("0.01851852"),
            ),
        ),
        "index": DigestIndexFact(
            session_date=date(2026, 12, 18),
            value=Decimal("101.5"),
            currency="USD",
            stale=False,
            day_change=Decimal("0.015"),
        ),
        "headlines": (
            DigestHeadlineFact(symbol="NFLX", headline="Netflix before the close", source="Yahoo"),
        ),
        "titles": (
            DigestTitleFact(
                name_en="Demo Title",
                name_uk="Демо тайтл",
                symbol="NFLX",
                source="anilist_trending",
                mention_change=Decimal("0.25"),
                price_change=Decimal("0.02"),
                history_status="ok",
            ),
        ),
    }
    values.update(overrides)
    return DigestFacts(**values)  # type: ignore[arg-type]


def test_factual_digest_uses_stored_prices_index_headlines_and_titles() -> None:
    composed = FactualDigestComposer().compose(_facts())
    assert composed.status == STATUS_READY
    assert composed.stale is False
    assert "110" in composed.body_en
    assert "101.5" in composed.body_en
    assert "Netflix before the close" in composed.body_en
    assert "Demo Title" in composed.body_en
    assert "NFLX" in composed.body_en
    assert DISCLAIMER in composed.body_en
    assert NOT_ADVICE_EN in composed.body_en
    assert "110" in composed.body_uk
    assert "Демо тайтл" in composed.body_uk
    assert DISCLAIMER_UK in composed.body_uk
    assert NOT_ADVICE_UK in composed.body_uk


def test_unmapped_title_is_listed_without_a_ticker() -> None:
    composed = FactualDigestComposer().compose(
        _facts(
            titles=(
                DigestTitleFact(
                    name_en="Unmapped Title",
                    name_uk="Без тікера",
                    symbol=None,
                    source="steam",
                    mention_change=None,
                    price_change=None,
                    history_status="short",
                ),
            )
        )
    )
    assert "Unmapped Title" in composed.body_en
    assert "No ticker mapping is stored." in composed.body_en
    assert "Прив’язки до тікера немає." in composed.body_uk
    assert "invented" not in composed.body_en.lower()


def test_missing_market_data_stores_unavailable_digest() -> None:
    composed = FactualDigestComposer().compose(
        DigestFacts(
            session_date=None,
            currency=None,
            prices=(),
            index=None,
            headlines=(),
            titles=(),
        )
    )
    assert composed.status == STATUS_UNAVAILABLE
    assert composed.stale is True
    assert "unavailable" in composed.body_en
    assert "недоступний" in composed.body_uk
    assert DISCLAIMER in composed.body_en


def test_digest_does_not_invent_a_close_for_a_missing_ticker() -> None:
    composed = FactualDigestComposer().compose(_facts(prices=(), headlines=(), titles=()))
    assert "NFLX" not in composed.body_en
    assert "101.5" in composed.body_en
