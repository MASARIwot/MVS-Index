"""Admin-confirmed mappings between AniList studio IDs and tracked tickers."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.companies.anilist_studios import (
    AniListStudioCatalog,
    StudioTitle,
    details_match_title,
    title_studios,
)
from mvs_index.companies.draft import CompanyError, CompanyNotFound
from mvs_index.companies.suggestions import MappingSuggester
from mvs_index.db.models import AniListStudioTicker, Ticker, Title, TitleDetails


@dataclass(frozen=True)
class ConfirmedStudioMapping:
    id: int
    anilist_studio_id: int
    studio_name: str
    ticker_id: int
    symbol: str
    company_name: str
    company_name_uk: str

    @classmethod
    def from_rows(
        cls, mapping: AniListStudioTicker, ticker: Ticker
    ) -> ConfirmedStudioMapping:
        return cls(
            id=mapping.id,
            anilist_studio_id=mapping.anilist_studio_id,
            studio_name=mapping.studio_name,
            ticker_id=ticker.id,
            symbol=ticker.symbol,
            company_name=ticker.name_en,
            company_name_uk=ticker.name_uk,
        )



class AniListMappingStore:
    def __init__(
        self,
        catalog: AniListStudioCatalog | None = None,
        suggester: MappingSuggester | None = None,
    ) -> None:
        self._catalog = catalog or AniListStudioCatalog()
        self._suggester = suggester or MappingSuggester()

    async def list_confirmed(
        self, session: AsyncSession, ticker_id: int | None = None
    ) -> list[ConfirmedStudioMapping]:
        query = (
            select(AniListStudioTicker, Ticker)
            .join(Ticker, Ticker.id == AniListStudioTicker.ticker_id)
            .order_by(Ticker.symbol, AniListStudioTicker.studio_name, AniListStudioTicker.id)
        )
        if ticker_id is not None:
            query = query.where(AniListStudioTicker.ticker_id == ticker_id)
        return [
            ConfirmedStudioMapping.from_rows(mapping, ticker)
            for mapping, ticker in (await session.execute(query)).all()
        ]

    async def titles_by_ticker(
        self, session: AsyncSession, ticker_id: int | None = None
    ) -> dict[int, list[StudioTitle]]:
        mappings = await self.list_confirmed(session, ticker_id)
        if not mappings:
            return {}
        catalog = await self._catalog.list_studios(session)
        grouped: dict[int, dict[int, StudioTitle]] = {}
        for mapping in mappings:
            studio = catalog.get(mapping.anilist_studio_id)
            if studio is not None:
                titles = grouped.setdefault(mapping.ticker_id, {})
                for title in studio.titles:
                    titles.setdefault(title.id, title)
        return {ticker: list(titles.values()) for ticker, titles in grouped.items()}

    async def companies_for_title(
        self, session: AsyncSession, title: Title
    ) -> list[ConfirmedStudioMapping]:
        if title.kind != "anime":
            return []
        details = await session.get(TitleDetails, title.id)
        if details is None or not details_match_title(title, details):
            return []
        studio_ids = title_studios(details.studios, details.other_studios)
        if not studio_ids:
            return []
        rows = (
            await session.execute(
                select(AniListStudioTicker, Ticker)
                .join(Ticker, Ticker.id == AniListStudioTicker.ticker_id)
                .where(AniListStudioTicker.anilist_studio_id.in_(studio_ids))
                .order_by(Ticker.symbol, AniListStudioTicker.id)
            )
        ).all()
        result: dict[int, ConfirmedStudioMapping] = {}
        for mapping, ticker in rows:
            result.setdefault(ticker.id, ConfirmedStudioMapping.from_rows(mapping, ticker))
        return list(result.values())

    async def admin_overview(self, session: AsyncSession) -> dict[str, object]:
        catalog = await self._catalog.list_studios(session)
        tickers = list((await session.execute(select(Ticker).order_by(Ticker.symbol))).scalars())
        confirmed = await self.list_confirmed(session)
        suggestions = self._suggester.suggest(
            catalog.values(),
            tickers,
            {(mapping.anilist_studio_id, mapping.symbol) for mapping in confirmed},
        )
        studios = sorted(
            catalog.values(), key=lambda studio: (studio.name.casefold(), studio.anilist_id)
        )
        confirmed_items = []
        for mapping in confirmed:
            studio = catalog.get(mapping.anilist_studio_id)
            confirmed_items.append(
                {
                    "id": mapping.id,
                    "anilist_studio_id": mapping.anilist_studio_id,
                    "studio_name": studio.name if studio else mapping.studio_name,
                    "symbol": mapping.symbol,
                    "company_name": mapping.company_name,
                    "title_count": len(studio.titles) if studio else 0,
                }
            )
        return {
            "suggestions": [asdict(suggestion) for suggestion in suggestions],
            "confirmed": confirmed_items,
            "studios": [
                {
                    "anilist_id": studio.anilist_id,
                    "name": studio.name,
                    "title_count": len(studio.titles),
                }
                for studio in studios
            ],
            "tickers": [
                {"symbol": ticker.symbol, "name_en": ticker.name_en, "name_uk": ticker.name_uk}
                for ticker in tickers
            ],
        }

    async def confirm(
        self, session: AsyncSession, studio_id: int, symbol: str
    ) -> ConfirmedStudioMapping:
        ticker = await session.scalar(select(Ticker).where(Ticker.symbol == symbol.strip()))
        if ticker is None:
            raise CompanyError("Related ticker was not found")
        studio = await self._catalog.get_studio(session, studio_id)
        if studio is None:
            raise CompanyNotFound("AniList studio was not found")
        statement = (
            insert(AniListStudioTicker)
            .values(
                anilist_studio_id=studio.anilist_id,
                studio_name=studio.name,
                ticker_id=ticker.id,
            )
            .on_conflict_do_nothing(index_elements=["anilist_studio_id", "ticker_id"])
            .returning(AniListStudioTicker.id)
        )
        mapping_id = await session.scalar(statement)
        if mapping_id is None:
            raise CompanyError("AniList studio is already linked to this ticker")
        return ConfirmedStudioMapping(
            id=mapping_id,
            anilist_studio_id=studio.anilist_id,
            studio_name=studio.name,
            ticker_id=ticker.id,
            symbol=ticker.symbol,
            company_name=ticker.name_en,
            company_name_uk=ticker.name_uk,
        )

    async def remove(self, session: AsyncSession, mapping_id: int) -> ConfirmedStudioMapping:
        row = (
            await session.execute(
                delete(AniListStudioTicker)
                .where(AniListStudioTicker.id == mapping_id)
                .returning(
                    AniListStudioTicker.id,
                    AniListStudioTicker.anilist_studio_id,
                    AniListStudioTicker.studio_name,
                    AniListStudioTicker.ticker_id,
                )
            )
        ).one_or_none()
        if row is None:
            raise CompanyNotFound("AniList studio mapping was not found")
        ticker = await session.get(Ticker, row.ticker_id)
        if ticker is None:
            raise CompanyNotFound("Ticker was not found")
        return ConfirmedStudioMapping(
            id=row.id,
            anilist_studio_id=row.anilist_studio_id,
            studio_name=row.studio_name,
            ticker_id=ticker.id,
            symbol=ticker.symbol,
            company_name=ticker.name_en,
            company_name_uk=ticker.name_uk,
        )
