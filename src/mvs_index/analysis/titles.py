"""Public read of one stored title. Does not collect or invent facts."""

from __future__ import annotations

from html import unescape

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mentions import visible_poster_url
from mvs_index.analysis.news_summary_read import attach_news_summaries
from mvs_index.analysis.title_details import TitleDetailsReader
from mvs_index.calendar.payloads import calendar_event_payload
from mvs_index.calendar.store import CalendarStore
from mvs_index.collection.anime_news_sources import anime_news_metadata
from mvs_index.collection.posters import PosterLibrary
from mvs_index.companies.anilist_mappings import AniListMappingStore
from mvs_index.db.models import AnimeNewsItem, MentionSnapshot, Ticker, Title, TitleTicker
from mvs_index.sources.reader import SupplementalReader

HEADLINE_TITLE_MIN = 8
ANILIST_POPULARITY = "anilist_popularity"
ANILIST_TRENDING = "anilist_trending"


def headline_contains_title(headline: str, title_name: str) -> bool:
    """True when a stored headline already contains the stored title name."""
    name = title_name.strip()
    if len(name) < HEADLINE_TITLE_MIN:
        return False
    text = unescape(headline or "")
    return name.casefold() in text.casefold()


def title_names_for_headline(name_en: str, name_uk: str) -> list[str]:
    names = [name_en.strip()]
    ukrainian = name_uk.strip()
    if ukrainian and ukrainian != names[0]:
        names.append(ukrainian)
    return [name for name in names if name]


async def title_page_payload(
    session: AsyncSession,
    title_id: int,
    posters: PosterLibrary | None = None,
    enabled_sources: frozenset[str] = frozenset(),
) -> dict[str, object] | None:
    title = await session.get(Title, title_id)
    if title is None:
        return None

    snapshots = (
        (
            await session.execute(
                select(MentionSnapshot)
                .where(MentionSnapshot.title_id == title.id)
                .order_by(MentionSnapshot.snapshot_date, MentionSnapshot.source)
            )
        )
        .scalars()
        .all()
    )
    latest_date = max((row.snapshot_date for row in snapshots), default=None)
    popularity = None
    trending = None
    if latest_date is not None:
        for row in snapshots:
            if row.snapshot_date != latest_date:
                continue
            if row.source == ANILIST_POPULARITY:
                popularity = str(row.value)
            elif row.source == ANILIST_TRENDING:
                trending = str(row.value)

    events = [
        event for event in await CalendarStore().list_events(session) if event.title_id == title.id
    ]
    supplemental = SupplementalReader(enabled_sources)
    if title.kind == "anime":
        events = await supplemental.calendar_events(session, events, title_id=title.id)
    names = title_names_for_headline(title.name_en, title.name_uk)
    headlines = [
        {
            "headline": item.headline,
            "url": item.url,
            "source": item.source,
            "published_at": item.published_at.isoformat(),
            "image_url": item.image_url,
            **anime_news_metadata(item.source, item.url),
        }
        for item in (
            await session.execute(
                select(AnimeNewsItem).order_by(
                    AnimeNewsItem.published_at.desc(),
                    AnimeNewsItem.id.desc(),
                )
            )
        )
        .scalars()
        .all()
        if any(headline_contains_title(item.headline, name) for name in names)
    ]
    await attach_news_summaries(session, headlines)
    companies = (
        await session.execute(
            select(Ticker.symbol, Ticker.name_en, Ticker.name_uk)
            .join(TitleTicker, TitleTicker.ticker_id == Ticker.id)
            .where(TitleTicker.title_id == title.id)
            .order_by(Ticker.symbol)
        )
    ).all()

    company_items = [
        {"symbol": symbol, "name_en": name_en, "name_uk": name_uk}
        for symbol, name_en, name_uk in companies
    ]
    known_symbols = {symbol for symbol, _, _ in companies}
    for mapping in await AniListMappingStore().companies_for_title(session, title):
        if mapping.symbol not in known_symbols:
            company_items.append(
                {
                    "symbol": mapping.symbol,
                    "name_en": mapping.company_name,
                    "name_uk": mapping.company_name_uk,
                }
            )
            known_symbols.add(mapping.symbol)
    company_items.sort(key=lambda item: item["symbol"])

    payload: dict[str, object] = {
        "id": title.id,
        "kind": title.kind,
        "name_en": title.name_en,
        "name_uk": title.name_uk,
        "poster_url": visible_poster_url(title.poster_path, posters),
        "popularity": popularity,
        "trending": trending,
        "snapshot_date": None if latest_date is None else latest_date.isoformat(),
        "history": [
            {
                "snapshot_date": row.snapshot_date.isoformat(),
                "source": row.source,
                "value": str(row.value),
            }
            for row in snapshots
        ],
        "calendar": [
            calendar_event_payload(
                event,
                poster_url=visible_poster_url(event.poster_path, posters),
            )
            for event in events
        ],
        "headlines": headlines,
        "companies": company_items,
    }
    details = await TitleDetailsReader().read(session, title)
    if details:
        payload["details"] = details
    await supplemental.enrich_title(session, title, payload, posters)
    return payload
