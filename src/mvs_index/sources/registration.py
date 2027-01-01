"""Introduce MVS-Index to providers that ask for it, once per client name."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mvs_index.db.source_models import SourceClientRegistration
from mvs_index.sources.base import SourceProvider


class ClientRegistry:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._checked: set[str] = set()

    async def ensure(self, provider: SourceProvider, now: datetime) -> None:
        name = provider.client_name
        if name is None or provider.name in self._checked:
            return
        self._checked.add(provider.name)
        async with self._sessions() as session:
            stored = await session.get(SourceClientRegistration, provider.name)
            if stored is not None and stored.client_name == name:
                return
        if not await provider.announce():
            return
        statement = insert(SourceClientRegistration).values(
            provider=provider.name, client_name=name, registered_at=now
        )
        async with self._sessions() as session:
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=["provider"],
                    set_={"client_name": name, "registered_at": now},
                )
            )
            await session.commit()
