"""Read stored studios, games, and admin mappings for the favorites catalog."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.companies.kinds import GAME
from mvs_index.db.models import Studio, StudioTicker, Ticker, Title, TitleTicker
from mvs_index.favorites.lookup import FavoriteCatalog, FavoriteItem, LinkedCompany


class FavoriteCatalogStore:
    """Loads markable studios and games. Does not invent catalog rows or ticker links."""

    async def load(self, session: AsyncSession) -> FavoriteCatalog:
        studios = await self._studios(session)
        games = await self._games(session)
        studio_companies = await self._studio_companies(session)
        game_companies = await self._game_companies(session)
        return FavoriteCatalog(
            studios=tuple(
                FavoriteItem(
                    id=studio.id,
                    name_en=studio.name_en,
                    name_uk=studio.name_uk,
                    companies=tuple(studio_companies.get(studio.id, ())),
                )
                for studio in studios
            ),
            games=tuple(
                FavoriteItem(
                    id=game.id,
                    name_en=game.name_en,
                    name_uk=game.name_uk,
                    companies=tuple(game_companies.get(game.id, ())),
                )
                for game in games
            ),
        )

    async def _studios(self, session: AsyncSession) -> list[Studio]:
        result = await session.execute(select(Studio).order_by(Studio.name_en, Studio.id))
        return list(result.scalars().all())

    async def _games(self, session: AsyncSession) -> list[Title]:
        result = await session.execute(
            select(Title).where(Title.kind == GAME).order_by(Title.name_en, Title.id)
        )
        return list(result.scalars().all())

    async def _studio_companies(self, session: AsyncSession) -> dict[int, list[LinkedCompany]]:
        rows = (
            await session.execute(
                select(StudioTicker.studio_id, Ticker)
                .join(Ticker, Ticker.id == StudioTicker.ticker_id)
                .order_by(Ticker.symbol, StudioTicker.id)
            )
        ).all()
        grouped: dict[int, list[LinkedCompany]] = {}
        for studio_id, ticker in rows:
            grouped.setdefault(studio_id, []).append(self._company(ticker))
        return grouped

    async def _game_companies(self, session: AsyncSession) -> dict[int, list[LinkedCompany]]:
        rows = (
            await session.execute(
                select(TitleTicker.title_id, Ticker)
                .join(Title, Title.id == TitleTicker.title_id)
                .join(Ticker, Ticker.id == TitleTicker.ticker_id)
                .where(Title.kind == GAME)
                .order_by(Ticker.symbol, TitleTicker.id)
            )
        ).all()
        grouped: dict[int, list[LinkedCompany]] = {}
        for title_id, ticker in rows:
            grouped.setdefault(title_id, []).append(self._company(ticker))
        return grouped

    def _company(self, ticker: Ticker) -> LinkedCompany:
        return LinkedCompany(symbol=ticker.symbol, name_en=ticker.name_en, name_uk=ticker.name_uk)
