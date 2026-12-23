"""Bilingual Telegram text for stored prices, the index, and the digest.

Wording stays factual. Demo calls keep the label "Demo, not a buy signal".
This is not financial advice.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from mvs_index.analysis.journal import DISCLAIMER

DISCLAIMER_UK = "Демо, не сигнал купувати."
NOT_ADVICE_EN = "This is not financial advice."
NOT_ADVICE_UK = "Це не фінансова порада."
DIGEST_UNAVAILABLE_EN = (
    "Daily digest is unavailable. No stored prices or index values are available."
)
DIGEST_UNAVAILABLE_UK = (
    "Щоденний дайджест недоступний. Немає збережених цін або значень індексу."
)
INDEX_UNAVAILABLE_EN = "The index is unavailable. No stored index value is available."
INDEX_UNAVAILABLE_UK = "Індекс недоступний. Немає збереженого значення індексу."
PRICES_UNAVAILABLE_EN = "Stored prices are unavailable."
PRICES_UNAVAILABLE_UK = "Збережені ціни недоступні."


def footer(language: str) -> str:
    if language == "uk":
        return f"{DISCLAIMER_UK} {NOT_ADVICE_UK}"
    return f"{DISCLAIMER} {NOT_ADVICE_EN}"


def format_ratio(value: Decimal | str | None) -> str | None:
    if value is None:
        return None
    number = Decimal(str(value))
    percent = (number * Decimal(100)).quantize(Decimal("0.01"))
    sign = "+" if percent > 0 else ""
    return f"{sign}{percent}%"


def price_item_text(
    *,
    language: str,
    symbol: str,
    name_en: str,
    name_uk: str,
    currency: str,
    close: str | None,
    session_date: str | None,
    stale: bool,
    day_change: str | None = None,
) -> str:
    name = name_uk if language == "uk" else name_en
    if close is None or session_date is None:
        if language == "uk":
            return f"{name} ({symbol}): збереженої ціни немає."
        return f"{name} ({symbol}): no stored close."
    change = format_ratio(day_change)
    if language == "uk":
        line = f"{name} ({symbol}) закрився на {close} {currency} у сесію {session_date}."
        if change is not None:
            line += f" Зміна за день {change}."
        if stale:
            line += " Збережене закриття позначене як застаріле."
        return line
    line = f"{name} ({symbol}) closed at {close} {currency} on session {session_date}."
    if change is not None:
        line += f" Day change {change}."
    if stale:
        line += " The stored close is marked stale."
    return line


def prices_text(language: str, item_lines: list[str], *, any_close: bool) -> str:
    if not any_close:
        body = PRICES_UNAVAILABLE_UK if language == "uk" else PRICES_UNAVAILABLE_EN
        return f"{body} {footer(language)}"
    joined = " ".join(item_lines)
    return f"{joined} {footer(language)}"


def index_text(
    *,
    language: str,
    value: str | None,
    session_date: str | None,
    currency: str | None,
    stale: bool,
    day_change: str | None = None,
) -> str:
    if value is None or session_date is None or currency is None:
        body = INDEX_UNAVAILABLE_UK if language == "uk" else INDEX_UNAVAILABLE_EN
        return f"{body} {footer(language)}"
    change = format_ratio(day_change)
    if language == "uk":
        line = f"Індекс {value} {currency} у сесію {session_date}."
        if change is not None:
            line += f" Зміна за день {change}."
        if stale:
            line += " Останнє закриття біржі взято з попередньої сесії або курс застарів."
        return f"{line} {footer(language)}"
    line = f"Index {value} {currency} on session {session_date}."
    if change is not None:
        line += f" Day change {change}."
    if stale:
        line += " A last close was carried forward or a dated FX rate is stale."
    return f"{line} {footer(language)}"


def envelope(
    *,
    as_of: str,
    session_date: str | None,
    currency: str | None,
    stale: bool,
    text_uk: str,
    text_en: str,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "as_of": as_of,
        "session_date": session_date,
        "currency": currency,
        "stale": stale,
        "text": {"uk": text_uk, "en": text_en},
        "disclaimer": DISCLAIMER,
    }
    if extra:
        payload.update(extra)
    return payload


def digest_session_or_today(session_date: date | None, today: date) -> date:
    return session_date if session_date is not None else today
