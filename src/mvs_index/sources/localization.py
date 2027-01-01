"""Choose the Ukrainian text shown for a title. Admin edits outrank imported text."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import Title
from mvs_index.db.source_models import TitleLocalizationOverride


@dataclass(frozen=True)
class LocalizedText:
    value: str
    source: str
    url: str | None = None
    collected_at: datetime | str | None = None


@dataclass(frozen=True)
class Localization:
    title: LocalizedText | None = None
    description: LocalizedText | None = None


def _clean(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def resolve_localization(
    override: TitleLocalizationOverride | None,
    imported: dict[str, Any] | None,
    *,
    has_local_title: bool,
) -> Localization:
    """Pick each field: override, then a locally entered title, then the import."""

    def pick(local_field: str, imported_field: str, keep_local: bool) -> LocalizedText | None:
        if override is not None and (edited := _clean(getattr(override, local_field))):
            return LocalizedText(edited, "local", None, override.updated_at)
        if keep_local or imported is None:
            return None
        value = _clean(imported.get(imported_field))
        if value is None:
            return None
        return LocalizedText(value, imported["source"], imported["url"], imported["collected_at"])

    return Localization(
        title=pick("title_uk", "title_uk", has_local_title),
        description=pick("description", "short_description", False),
    )


async def load_localization(
    session: AsyncSession,
    title: Title,
    imported: dict[str, Any] | None,
    *,
    anilist_backed: bool,
) -> Localization:
    stored = _clean(title.name_uk)
    # AniList collectors copy the English name into name_uk.
    has_local_title = stored is not None and not (
        anilist_backed and stored == (title.name_en or "").strip()
    )
    override = await session.get(TitleLocalizationOverride, title.id)
    return resolve_localization(override, imported, has_local_title=has_local_title)
