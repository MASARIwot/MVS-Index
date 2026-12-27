"""Group stored titles by AniList studio ID. Reads only local data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist_details import anilist_id, positive_int
from mvs_index.db.models import Title, TitleDetails


@dataclass(frozen=True)
class StudioTitle:
    id: int
    kind: str
    name_en: str
    name_uk: str
    poster_path: str | None = None
    is_main: bool = False


@dataclass(frozen=True)
class StoredAniListStudio:
    anilist_id: int
    name: str
    titles: tuple[StudioTitle, ...]


def title_studios(
    studios: list[dict[str, Any]], other_studios: list[dict[str, Any]]
) -> dict[int, tuple[str, bool]]:
    """Return unique studios for one title, giving main animation studios priority."""
    result: dict[int, tuple[str, bool]] = {}
    for entries, is_main in ((studios, True), (other_studios, False)):
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            studio_id = positive_int(entry.get("anilist_id"))
            name = entry.get("name")
            if studio_id is not None and isinstance(name, str) and name.strip():
                result.setdefault(studio_id, (name.strip(), is_main))
    return result


def details_match_title(title: Title, details: TitleDetails | None) -> bool:
    return (
        details is not None
        and title.kind == "anime"
        and details.anilist_id == anilist_id(title.external_id)
    )


class AniListStudioCatalog:
    async def list_studios(self, session: AsyncSession) -> dict[int, StoredAniListStudio]:
        rows = (
            await session.execute(
                select(
                    Title.id,
                    Title.kind,
                    Title.name_en,
                    Title.name_uk,
                    Title.poster_path,
                    Title.external_id,
                    TitleDetails.anilist_id,
                    TitleDetails.studios,
                    TitleDetails.other_studios,
                    TitleDetails.collected_at,
                )
                .join(TitleDetails, TitleDetails.title_id == Title.id)
                .where(Title.kind == "anime")
                .order_by(Title.name_en, Title.id)
            )
        ).all()
        grouped: dict[int, list[StudioTitle]] = {}
        names: dict[int, tuple[datetime, str]] = {}
        oldest = datetime.min.replace(tzinfo=UTC)
        for row in rows:
            if row.anilist_id != anilist_id(row.external_id):
                continue
            collected = row.collected_at or oldest
            if collected.tzinfo is None:
                collected = collected.replace(tzinfo=UTC)
            for studio_id, (name, is_main) in title_studios(row.studios, row.other_studios).items():
                grouped.setdefault(studio_id, []).append(
                    StudioTitle(
                        id=row.id,
                        kind=row.kind,
                        name_en=row.name_en,
                        name_uk=row.name_uk,
                        poster_path=row.poster_path,
                        is_main=is_main,
                    )
                )
                if studio_id not in names or collected > names[studio_id][0]:
                    names[studio_id] = (collected, name)
        return {
            studio_id: StoredAniListStudio(studio_id, names[studio_id][1], tuple(titles))
            for studio_id, titles in grouped.items()
        }

    async def get_studio(self, session: AsyncSession, studio_id: int) -> StoredAniListStudio | None:
        return (await self.list_studios(session)).get(studio_id)
