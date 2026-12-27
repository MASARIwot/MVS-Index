"""Read and write admin-owned company mappings. Does not invent links."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.companies.anilist_mappings import AniListMappingStore
from mvs_index.companies.draft import (
    CompanyError,
    CompanyNotFound,
    StudioDraft,
    StudioLinkDraft,
    TitleDraft,
    TitleLinkDraft,
)
from mvs_index.db.models import Studio, StudioTicker, Ticker, Title, TitleTicker


@dataclass(frozen=True)
class LinkedTitle:
    id: int
    kind: str
    name_en: str
    name_uk: str


@dataclass(frozen=True)
class LinkedStudio:
    id: int
    name_en: str
    name_uk: str


@dataclass(frozen=True)
class CompanyCard:
    symbol: str
    name_en: str
    name_uk: str
    titles: tuple[LinkedTitle, ...] = field(default_factory=tuple)
    studios: tuple[LinkedStudio, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class StoredTitleLink:
    id: int
    title_id: int
    kind: str
    name_en: str
    name_uk: str
    symbol: str


@dataclass(frozen=True)
class StoredStudioLink:
    id: int
    studio_id: int
    name_en: str
    name_uk: str
    symbol: str


class CompanyStore:
    """Stores titles, studios, and ticker links. Reads only stored mappings."""

    def __init__(self, anilist_mappings: AniListMappingStore | None = None) -> None:
        self._anilist_mappings = anilist_mappings or AniListMappingStore()

    async def list_cards(self, session: AsyncSession) -> list[CompanyCard]:
        tickers = await self.list_tickers(session)
        titles_by_ticker = await self._titles_by_ticker(session)
        studios_by_ticker = await self._studios_by_ticker(session)
        return [
            CompanyCard(
                symbol=ticker.symbol,
                name_en=ticker.name_en,
                name_uk=ticker.name_uk,
                titles=tuple(titles_by_ticker.get(ticker.id, ())),
                studios=tuple(studios_by_ticker.get(ticker.id, ())),
            )
            for ticker in tickers
        ]

    async def get_card(self, session: AsyncSession, symbol: str) -> CompanyCard:
        ticker = await self._ticker_by_symbol(session, symbol)
        if ticker is None:
            raise CompanyNotFound("Ticker was not found")
        titles = (await self._titles_by_ticker(session, ticker.id)).get(ticker.id, [])
        studios = (await self._studios_by_ticker(session, ticker.id)).get(ticker.id, [])
        return CompanyCard(
            symbol=ticker.symbol,
            name_en=ticker.name_en,
            name_uk=ticker.name_uk,
            titles=tuple(titles),
            studios=tuple(studios),
        )

    async def list_tickers(self, session: AsyncSession) -> list[Ticker]:
        result = await session.execute(select(Ticker).order_by(Ticker.symbol))
        return list(result.scalars().all())

    async def list_titles(self, session: AsyncSession) -> list[Title]:
        result = await session.execute(select(Title).order_by(Title.name_en, Title.id))
        return list(result.scalars().all())

    async def list_studios(self, session: AsyncSession) -> list[Studio]:
        result = await session.execute(select(Studio).order_by(Studio.name_en, Studio.id))
        return list(result.scalars().all())

    async def list_title_links(self, session: AsyncSession) -> list[StoredTitleLink]:
        rows = (
            await session.execute(
                select(TitleTicker, Title, Ticker.symbol)
                .join(Title, Title.id == TitleTicker.title_id)
                .join(Ticker, Ticker.id == TitleTicker.ticker_id)
                .order_by(Ticker.symbol, Title.name_en, TitleTicker.id)
            )
        ).all()
        return [
            StoredTitleLink(
                id=link.id,
                title_id=title.id,
                kind=title.kind,
                name_en=title.name_en,
                name_uk=title.name_uk,
                symbol=symbol,
            )
            for link, title, symbol in rows
        ]

    async def list_studio_links(self, session: AsyncSession) -> list[StoredStudioLink]:
        rows = (
            await session.execute(
                select(StudioTicker, Studio, Ticker.symbol)
                .join(Studio, Studio.id == StudioTicker.studio_id)
                .join(Ticker, Ticker.id == StudioTicker.ticker_id)
                .order_by(Ticker.symbol, Studio.name_en, StudioTicker.id)
            )
        ).all()
        return [
            StoredStudioLink(
                id=link.id,
                studio_id=studio.id,
                name_en=studio.name_en,
                name_uk=studio.name_uk,
                symbol=symbol,
            )
            for link, studio, symbol in rows
        ]

    async def create_title(self, session: AsyncSession, draft: TitleDraft) -> Title:
        title = Title(
            kind=draft.kind,
            name_en=draft.name_en,
            name_uk=draft.name_uk,
            external_id=draft.external_id,
        )
        session.add(title)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise CompanyError("Title with this kind and external id already exists") from exc
        return title

    async def create_studio(self, session: AsyncSession, draft: StudioDraft) -> Studio:
        studio = Studio(name_en=draft.name_en, name_uk=draft.name_uk)
        session.add(studio)
        await session.flush()
        return studio

    async def map_title(self, session: AsyncSession, draft: TitleLinkDraft) -> StoredTitleLink:
        ticker = await self._require_ticker(session, draft.symbol)
        title = await session.get(Title, draft.title_id)
        if title is None:
            raise CompanyError("Title was not found")
        existing = await session.scalar(
            select(TitleTicker).where(
                TitleTicker.title_id == title.id,
                TitleTicker.ticker_id == ticker.id,
            )
        )
        if existing is not None:
            raise CompanyError("Title is already linked to this ticker")
        link = TitleTicker(title_id=title.id, ticker_id=ticker.id)
        session.add(link)
        await session.flush()
        return StoredTitleLink(
            id=link.id,
            title_id=title.id,
            kind=title.kind,
            name_en=title.name_en,
            name_uk=title.name_uk,
            symbol=ticker.symbol,
        )

    async def map_studio(self, session: AsyncSession, draft: StudioLinkDraft) -> StoredStudioLink:
        ticker = await self._require_ticker(session, draft.symbol)
        studio = await session.get(Studio, draft.studio_id)
        if studio is None:
            raise CompanyError("Studio was not found")
        existing = await session.scalar(
            select(StudioTicker).where(
                StudioTicker.studio_id == studio.id,
                StudioTicker.ticker_id == ticker.id,
            )
        )
        if existing is not None:
            raise CompanyError("Studio is already linked to this ticker")
        link = StudioTicker(studio_id=studio.id, ticker_id=ticker.id)
        session.add(link)
        await session.flush()
        return StoredStudioLink(
            id=link.id,
            studio_id=studio.id,
            name_en=studio.name_en,
            name_uk=studio.name_uk,
            symbol=ticker.symbol,
        )

    async def unmap_title(self, session: AsyncSession, link_id: int) -> StoredTitleLink:
        row = (
            await session.execute(
                select(TitleTicker, Title, Ticker.symbol)
                .join(Title, Title.id == TitleTicker.title_id)
                .join(Ticker, Ticker.id == TitleTicker.ticker_id)
                .where(TitleTicker.id == link_id)
            )
        ).one_or_none()
        if row is None:
            raise CompanyNotFound("Title mapping was not found")
        link, title, symbol = row
        stored = StoredTitleLink(
            id=link.id,
            title_id=title.id,
            kind=title.kind,
            name_en=title.name_en,
            name_uk=title.name_uk,
            symbol=symbol,
        )
        await session.delete(link)
        await session.flush()
        return stored

    async def unmap_studio(self, session: AsyncSession, link_id: int) -> StoredStudioLink:
        row = (
            await session.execute(
                select(StudioTicker, Studio, Ticker.symbol)
                .join(Studio, Studio.id == StudioTicker.studio_id)
                .join(Ticker, Ticker.id == StudioTicker.ticker_id)
                .where(StudioTicker.id == link_id)
            )
        ).one_or_none()
        if row is None:
            raise CompanyNotFound("Studio mapping was not found")
        link, studio, symbol = row
        stored = StoredStudioLink(
            id=link.id,
            studio_id=studio.id,
            name_en=studio.name_en,
            name_uk=studio.name_uk,
            symbol=symbol,
        )
        await session.delete(link)
        await session.flush()
        return stored

    async def _require_ticker(self, session: AsyncSession, symbol: str) -> Ticker:
        ticker = await self._ticker_by_symbol(session, symbol)
        if ticker is None:
            raise CompanyError("Related ticker was not found")
        return ticker

    async def _ticker_by_symbol(self, session: AsyncSession, symbol: str) -> Ticker | None:
        cleaned = symbol.strip()
        if not cleaned:
            return None
        return await session.scalar(select(Ticker).where(Ticker.symbol == cleaned))

    async def _titles_by_ticker(
        self,
        session: AsyncSession,
        ticker_id: int | None = None,
    ) -> dict[int, list[LinkedTitle]]:
        query = (
            select(TitleTicker.ticker_id, Title)
            .join(Title, Title.id == TitleTicker.title_id)
            .order_by(Title.name_en, Title.id)
        )
        if ticker_id is not None:
            query = query.where(TitleTicker.ticker_id == ticker_id)
        grouped: dict[int, list[LinkedTitle]] = {}
        for mapped_ticker_id, title in (await session.execute(query)).all():
            grouped.setdefault(mapped_ticker_id, []).append(
                LinkedTitle(
                    id=title.id,
                    kind=title.kind,
                    name_en=title.name_en,
                    name_uk=title.name_uk,
                )
            )
        derived = await self._anilist_mappings.titles_by_ticker(session, ticker_id)
        for mapped_ticker_id, studio_titles in derived.items():
            linked = grouped.setdefault(mapped_ticker_id, [])
            seen = {title.id for title in linked}
            for studio_title in studio_titles:
                if studio_title.id not in seen:
                    linked.append(
                        LinkedTitle(
                            id=studio_title.id,
                            kind=studio_title.kind,
                            name_en=studio_title.name_en,
                            name_uk=studio_title.name_uk,
                        )
                    )
                    seen.add(studio_title.id)
            linked.sort(key=lambda item: (item.name_en, item.id))
        return grouped

    async def _studios_by_ticker(
        self,
        session: AsyncSession,
        ticker_id: int | None = None,
    ) -> dict[int, list[LinkedStudio]]:
        query = (
            select(StudioTicker.ticker_id, Studio)
            .join(Studio, Studio.id == StudioTicker.studio_id)
            .order_by(Studio.name_en, Studio.id)
        )
        if ticker_id is not None:
            query = query.where(StudioTicker.ticker_id == ticker_id)
        grouped: dict[int, list[LinkedStudio]] = {}
        for mapped_ticker_id, studio in (await session.execute(query)).all():
            grouped.setdefault(mapped_ticker_id, []).append(
                LinkedStudio(id=studio.id, name_en=studio.name_en, name_uk=studio.name_uk)
            )
        return grouped
