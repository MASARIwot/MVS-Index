"""Resolve a calendar event to companies already stored on the event or in title links."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MappedCompany:
    ticker_id: int
    symbol: str
    name_en: str
    name_uk: str
    currency: str
    exchange: str


def mapped_companies(
    *,
    event_ticker_id: int | None,
    event_title_id: int | None,
    tickers: dict[int, MappedCompany],
    title_ticker_ids: dict[int, tuple[int, ...]],
) -> tuple[MappedCompany, ...]:
    """Return stored companies for one event. Does not infer a company from a title name."""
    ordered_ids: list[int] = []
    seen: set[int] = set()

    def add(ticker_id: int | None) -> None:
        if ticker_id is None or ticker_id in seen:
            return
        if ticker_id not in tickers:
            return
        seen.add(ticker_id)
        ordered_ids.append(ticker_id)

    add(event_ticker_id)
    if event_title_id is not None:
        for ticker_id in title_ticker_ids.get(event_title_id, ()):
            add(ticker_id)

    companies = [tickers[ticker_id] for ticker_id in ordered_ids]
    companies.sort(key=lambda company: company.symbol)
    return tuple(companies)
