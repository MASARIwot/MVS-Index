"""Factual daily digest from stored prices, index, headlines, and mapped titles.

The composer does not call a model. Missing rows stay missing. Unmapped titles
are listed without a ticker. Prices, mappings, and events are never invented.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from mvs_index.analysis.telegram import (
    DIGEST_UNAVAILABLE_EN,
    DIGEST_UNAVAILABLE_UK,
    footer,
    format_ratio,
)

DIGEST_HEADLINE_LIMIT = 5
STATUS_READY = "ready"
STATUS_UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class DigestPriceFact:
    symbol: str
    name_en: str
    name_uk: str
    currency: str
    session_date: date
    close: Decimal
    stale: bool
    day_change: Decimal | None


@dataclass(frozen=True)
class DigestIndexFact:
    session_date: date
    value: Decimal
    currency: str
    stale: bool
    day_change: Decimal | None


@dataclass(frozen=True)
class DigestHeadlineFact:
    symbol: str
    headline: str
    source: str


@dataclass(frozen=True)
class DigestTitleFact:
    name_en: str
    name_uk: str
    symbol: str | None
    source: str
    mention_change: Decimal | None
    price_change: Decimal | None
    history_status: str


@dataclass(frozen=True)
class DigestFacts:
    session_date: date | None
    currency: str | None
    prices: tuple[DigestPriceFact, ...]
    index: DigestIndexFact | None
    headlines: tuple[DigestHeadlineFact, ...]
    titles: tuple[DigestTitleFact, ...]

    @property
    def has_market_data(self) -> bool:
        return bool(self.prices) or self.index is not None

    @property
    def stale(self) -> bool:
        if not self.has_market_data:
            return True
        if self.index is not None and self.index.stale:
            return True
        return any(price.stale for price in self.prices)


@dataclass(frozen=True)
class ComposedDigest:
    status: str
    session_date: date | None
    currency: str | None
    stale: bool
    body_en: str
    body_uk: str


class FactualDigestComposer:
    """Builds both digest languages from stored facts only."""

    def compose(self, facts: DigestFacts) -> ComposedDigest:
        if not facts.has_market_data:
            return ComposedDigest(
                status=STATUS_UNAVAILABLE,
                session_date=facts.session_date,
                currency=facts.currency,
                stale=True,
                body_en=f"{DIGEST_UNAVAILABLE_EN} {footer('en')}",
                body_uk=f"{DIGEST_UNAVAILABLE_UK} {footer('uk')}",
            )
        return ComposedDigest(
            status=STATUS_READY,
            session_date=facts.session_date,
            currency=facts.currency,
            stale=facts.stale,
            body_en=_compose_language("en", facts),
            body_uk=_compose_language("uk", facts),
        )


def _compose_language(language: str, facts: DigestFacts) -> str:
    parts: list[str] = []
    if language == "uk":
        parts.append("Щоденний дайджест зі збережених даних.")
    else:
        parts.append("Daily digest from stored data.")
    if facts.index is not None:
        parts.append(_index_sentence(language, facts.index))
    for price in facts.prices:
        parts.append(_price_sentence(language, price))
    for title in facts.titles:
        parts.append(_title_sentence(language, title))
    for headline in facts.headlines:
        parts.append(_headline_sentence(language, headline))
    parts.append(footer(language))
    return " ".join(parts)


def _index_sentence(language: str, index: DigestIndexFact) -> str:
    change = format_ratio(index.day_change)
    session = index.session_date.isoformat()
    if language == "uk":
        line = f"Індекс {index.value} {index.currency} у сесію {session}."
        if change is not None:
            line += f" Зміна за день {change}."
        if index.stale:
            line += " Індекс позначений як застарілий."
        return line
    line = f"Index {index.value} {index.currency} on session {session}."
    if change is not None:
        line += f" Day change {change}."
    if index.stale:
        line += " The index is marked stale."
    return line


def _price_sentence(language: str, price: DigestPriceFact) -> str:
    change = format_ratio(price.day_change)
    session = price.session_date.isoformat()
    name = price.name_uk if language == "uk" else price.name_en
    if language == "uk":
        line = f"{name} ({price.symbol}) закрився на {price.close} {price.currency} у сесію {session}."
        if change is not None:
            line += f" Зміна за день {change}."
        if price.stale:
            line += " Закриття позначене як застаріле."
        return line
    line = (
        f"{name} ({price.symbol}) closed at {price.close} {price.currency} on session {session}."
    )
    if change is not None:
        line += f" Day change {change}."
    if price.stale:
        line += " The close is marked stale."
    return line


def _title_sentence(language: str, title: DigestTitleFact) -> str:
    name = title.name_uk if language == "uk" else title.name_en
    mention = format_ratio(title.mention_change)
    price = format_ratio(title.price_change)
    if language == "uk":
        if title.history_status != "ok" or mention is None:
            line = f"Тайтл {name}: історії згадок ще мало."
        else:
            line = f"Тайтл {name}: зміна згадок {mention} ({title.source})."
        if title.symbol is None:
            line += " Прив’язки до тікера немає."
        elif price is not None:
            line += f" Акція {title.symbol} змінилася на {price}."
        else:
            line += f" Для {title.symbol} зміни ціни на ці дати немає."
        return line
    if title.history_status != "ok" or mention is None:
        line = f"Title {name}: mention history is still short."
    else:
        line = f"Title {name}: mention change {mention} ({title.source})."
    if title.symbol is None:
        line += " No ticker mapping is stored."
    elif price is not None:
        line += f" {title.symbol} moved {price} on those dates."
    else:
        line += f" No stored price change for {title.symbol} on those dates."
    return line


def _headline_sentence(language: str, headline: DigestHeadlineFact) -> str:
    if language == "uk":
        return f"Заголовок {headline.symbol} ({headline.source}): {headline.headline}."
    return f"Headline {headline.symbol} ({headline.source}): {headline.headline}."
