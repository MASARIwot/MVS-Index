"""Admin read-only view of supplemental collection and unresolved identifiers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.source_models import SourceStatus
from mvs_index.sources.domain import SOURCE_NAMES, utc
from mvs_index.sources.identifiers import IdentifierRepository
from mvs_index.sources.japanese_storage import JapaneseSourceStorage
from mvs_index.timeseries.store import recent_runs


def register_source_routes(
    app: FastAPI,
    *,
    db_session: Callable[..., Any],
    require_admin_gateway: Callable[..., Any],
    require_session: Callable[[Request], None],
    enabled_sources: frozenset[str],
) -> None:
    @app.get("/api/v1/admin/sources")
    async def list_sources(
        request: Request,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, object]:
        require_session(request)
        statuses = {
            row.provider: row for row in (await session.execute(select(SourceStatus))).scalars()
        }
        providers = []
        for name in (
            "fribb",
            "wikidata",
            "ann",
            "animeschedule",
            "animeschedule_episodes",
            "tmdb",
            "shoboi",
            "tvmaze",
            "madb",
            "jawikipedia",
            "mikai",
        ):
            base = "animeschedule" if name == "animeschedule_episodes" else name
            enabled = base not in ("animeschedule", "tmdb") or base in enabled_sources
            status = statuses.get(name)
            providers.append(
                {
                    "provider": name,
                    "name": SOURCE_NAMES.get(base, base),
                    "enabled": enabled,
                    "last_success_at": (
                        utc(status.last_success_at).isoformat()
                        if status and status.last_success_at
                        else None
                    ),
                    "failures": status.failures if status else 0,
                    "cooldown_until": (
                        utc(status.cooldown_until).isoformat()
                        if status and status.cooldown_until
                        else None
                    ),
                }
            )
        titles = await IdentifierRepository().load(session, datetime.now(UTC), enabled_sources)
        unresolved = []
        japanese = await JapaneseSourceStorage().unresolved(session, titles)
        for title in titles:
            missing: list[dict[str, Any]] = []
            tmdb = {
                provider: title.identifiers.get(provider) for provider in ("tmdb_tv", "tmdb_movie")
            }
            tmdb_resolved = any(
                item is not None and item.status == "resolved" for item in tmdb.values()
            )
            for provider in ("ann", "wikidata", "tmdb_tv", "tmdb_movie", "shoboi", "tvmaze"):
                identifier = title.identifiers.get(provider)
                if provider in tmdb and (identifier is None or identifier.status == "missing"):
                    if tmdb_resolved:
                        continue
                    if provider == "tmdb_movie":
                        continue
                    missing.append({"provider": "tmdb", "status": "missing", "candidates": []})
                    continue
                if identifier is None or identifier.status != "resolved":
                    missing.append(
                        {
                            "provider": provider,
                            "status": identifier.status if identifier else "missing",
                            "candidates": list(identifier.candidates) if identifier else [],
                        }
                    )
            missing.extend(japanese.get(title.id, []))
            if missing:
                unresolved.append(
                    {
                        "title_id": title.id,
                        "name": title.name_uk.strip() or title.name_en,
                        "identifiers": missing,
                    }
                )
        return {
            "providers": providers,
            "unresolved": unresolved,
            "runs": await recent_runs(session),
        }
