"""Persist each supplemental provider's data independently."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.posters import PosterLibrary, fallback_poster
from mvs_index.db.models import Title
from mvs_index.db.source_models import (
    SourceCollection,
    SourceEpisode,
    SourcePopularity,
    SourcePoster,
    TitleExternalId,
    TitleSourceRecord,
)
from mvs_index.sources.base import SourceProvider, SourceResult
from mvs_index.sources.domain import Identifier, TrackedTitle, utc
from mvs_index.sources.identifiers import IdentifierRepository, canonical_anilist
from mvs_index.sources.japanese_storage import PARTIAL_RETRY, JapaneseSourceStorage
from mvs_index.sources.mikai_storage import MikaiStorage
from mvs_index.sources.tmdb import tmdb_target


async def upsert(
    session: AsyncSession,
    model: Any,
    values: dict[str, Any],
    keys: list[str],
) -> None:
    statement = insert(model).values(**values)
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=keys,
            set_={key: statement.excluded[key] for key in values if key not in keys},
        )
    )


def poster_matches(title: TrackedTitle, source: str, external_id: str) -> bool:
    if source == "tmdb":
        target = tmdb_target(title)
        return target is not None and target.key == external_id
    if source == "tvmaze":
        return external_id == f"show:{title.identifier('tvmaze')}"
    return False


class SourceStorage:
    def __init__(self, posters: PosterLibrary) -> None:
        self._posters = posters

    async def save(
        self,
        session: AsyncSession,
        provider: SourceProvider,
        titles: list[TrackedTitle],
        results: dict[int, SourceResult],
        now: datetime,
        next_refresh: datetime,
    ) -> list[str]:
        """Save one successful batch. Return obsolete poster files to delete after commit."""
        current = {
            title.id: title
            for title in (
                await session.execute(
                    select(Title)
                    .where(Title.id.in_([title.id for title in titles]))
                    .order_by(Title.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        }
        obsolete: list[str] = []
        expires = now + provider.cache_lifetime if provider.cache_lifetime else None
        for tracked in titles:
            title = current.get(tracked.id)
            if title is None or title.kind != "anime" or title.external_id != tracked.anchor:
                continue
            result = results.get(tracked.id, SourceResult())
            if result.clear_previous:
                obsolete.extend(await self._clear_provider_data(session, provider.name, title))
            if provider.stores_mappings and result.mappings is not None:
                await session.execute(
                    delete(TitleExternalId).where(
                        TitleExternalId.title_id == title.id,
                        TitleExternalId.mapping_source == provider.name,
                    )
                )
                for name, identifier in result.mappings.items():
                    await self._save_identifier(
                        session, title, provider.name, name, identifier, now
                    )

            if result.metadata is not None:
                metadata = result.metadata
                fields = {
                    name: {
                        "value": value,
                        "source": provider.name,
                        "collected_at": now.isoformat(),
                    }
                    for name, value in metadata.fields.items()
                }
                await upsert(
                    session,
                    TitleSourceRecord,
                    {
                        "title_id": title.id,
                        "source": provider.name,
                        "anchor": title.external_id,
                        "external_id": metadata.external_id,
                        "url": metadata.url,
                        "fields": fields,
                        "collected_at": now,
                        "expires_at": expires,
                    },
                    ["title_id", "source"],
                )
                if metadata.popularity is not None:
                    await upsert(
                        session,
                        SourcePopularity,
                        {
                            "title_id": title.id,
                            "source": provider.name,
                            "snapshot_date": now.date(),
                            "anchor": title.external_id,
                            "external_id": metadata.external_id,
                            "value": Decimal(str(metadata.popularity)),
                            "collected_at": now,
                            "expires_at": expires,
                        },
                        ["title_id", "source", "snapshot_date"],
                    )

            if provider.stores_episodes and result.episodes is not None:
                source = provider.identifier if provider.name == "animeschedule_episodes" else None
                source = source or provider.name
                await session.execute(
                    delete(SourceEpisode).where(
                        SourceEpisode.title_id == title.id,
                        SourceEpisode.source == source,
                    )
                )
                seen: set[str] = set()
                for episode in result.episodes:
                    if episode.external_id in seen or result.episode_mapping is None:
                        continue
                    seen.add(episode.external_id)
                    session.add(
                        SourceEpisode(
                            title_id=title.id,
                            source=source,
                            anchor=title.external_id,
                            mapping_id=result.episode_mapping,
                            external_id=episode.external_id,
                            episode=episode.episode,
                            airing_at=episode.airing_at,
                            channel=episode.channel,
                            url=episode.url,
                            collected_at=now,
                            expires_at=expires,
                        )
                    )

            if provider.stores_posters and result.poster is not None:
                obsolete.extend(await self._save_poster(session, provider, title, result, now))

            japanese_found = False
            if provider.stores_japanese:
                japanese_found = await JapaneseSourceStorage().save(
                    session, provider.name, title, result, now
                )

            mikai_found = False
            if provider.stores_mikai:
                mikai_found = await MikaiStorage().save(session, title, result.mikai, now)

            found = bool(
                japanese_found
                or mikai_found
                or result.metadata is not None
                or result.poster is not None
                or result.episodes
                or (
                    result.mappings
                    and any(item.status != "missing" for item in result.mappings.values())
                )
            )
            refresh = min(next_refresh, now + PARTIAL_RETRY) if result.partial else next_refresh
            await self.schedule(
                session,
                provider,
                tracked,
                refresh,
                "stored" if found else "missing",
            )
        await session.flush()
        return obsolete

    async def _clear_provider_data(
        self, session: AsyncSession, source: str, title: Title
    ) -> list[str]:
        for model in (TitleSourceRecord, SourcePopularity):
            await session.execute(
                delete(model).where(model.title_id == title.id, model.source == source)
            )
        poster = await session.get(SourcePoster, title.id)
        if poster is None or poster.source != source:
            return []
        path = poster.path
        if title.poster_path == path:
            anilist = canonical_anilist(title.external_id)
            title.poster_path = self._posters.existing_public_path(anilist) if anilist else None
        await session.delete(poster)
        await session.flush()
        # Allow TMDB to fill the missing poster on a later cycle.
        await session.execute(
            delete(SourceCollection).where(
                SourceCollection.title_id == title.id,
                SourceCollection.collector == "tmdb",
            )
        )
        return [path]

    async def schedule(
        self,
        session: AsyncSession,
        provider: SourceProvider,
        title: TrackedTitle,
        next_refresh: datetime,
        status: str,
    ) -> None:
        await upsert(
            session,
            SourceCollection,
            {
                "title_id": title.id,
                "collector": provider.name,
                "mapping_key": provider.mapping_key(title),
                "status": status,
                "next_refresh_at": next_refresh,
            },
            ["title_id", "collector"],
        )

    async def _save_identifier(
        self,
        session: AsyncSession,
        title: Title,
        mapping_source: str,
        provider: str,
        identifier: Identifier,
        now: datetime,
    ) -> None:
        await upsert(
            session,
            TitleExternalId,
            {
                "title_id": title.id,
                "mapping_source": mapping_source,
                "provider": provider,
                "anchor": title.external_id,
                "status": identifier.status,
                "external_id": identifier.value,
                "candidates": list(identifier.candidates),
                "extra": identifier.extra,
                "collected_at": now,
            },
            ["title_id", "mapping_source", "provider"],
        )

    async def sync_local(
        self, session: AsyncSession, titles: list[TrackedTitle], now: datetime
    ) -> None:
        existing = {
            row.title_id: row
            for row in (
                await session.execute(
                    select(TitleExternalId).where(
                        TitleExternalId.mapping_source == "local",
                        TitleExternalId.provider == "anilist",
                    )
                )
            ).scalars()
        }
        for tracked in titles:
            row = existing.get(tracked.id)
            if (
                row is not None
                and row.anchor == tracked.anchor
                and row.external_id == tracked.anilist_id
            ):
                continue
            title = await session.scalar(
                select(Title)
                .where(Title.id == tracked.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if title is None or title.external_id != tracked.anchor:
                continue
            identifier = Identifier.of([tracked.anilist_id] if tracked.anilist_id else [])
            await self._save_identifier(session, title, "local", "anilist", identifier, now)

    async def _save_poster(
        self,
        session: AsyncSession,
        provider: SourceProvider,
        title: Title,
        result: SourceResult,
        now: datetime,
    ) -> list[str]:
        poster = result.poster
        if poster is None:
            return []
        current = self._posters.visible_url(title.poster_path)
        current_fallback = fallback_poster(current)
        if current is not None and current_fallback is None:
            return []
        if (
            current_fallback is not None
            and provider.name == "tvmaze"
            and current_fallback.source != "tvmaze"
        ):
            return []
        anilist = canonical_anilist(title.external_id)
        if anilist:
            primary = self._posters.existing_public_path(anilist)
            if primary:
                title.poster_path = primary
                return []

        kind, _, external_id = poster.external_id.partition(":")
        lifetime = provider.cache_lifetime or timedelta(days=150)
        expires = now + lifetime
        path = self._posters.save_fallback(
            source=provider.name,
            title_id=title.id,
            kind=kind,
            external_id=external_id,
            expires_at=expires,
            data=poster.data,
        )
        if path is None:
            return []
        previous = await session.get(SourcePoster, title.id)
        obsolete = []
        if previous is not None and previous.path != path:
            obsolete.append(previous.path)
        if (
            title.poster_path
            and fallback_poster(title.poster_path)
            and title.poster_path != path
            and title.poster_path not in obsolete
        ):
            obsolete.append(title.poster_path)
        url = (
            f"https://www.themoviedb.org/{kind}/{external_id}"
            if provider.name == "tmdb"
            else f"https://www.tvmaze.com/shows/{external_id}"
        )
        await upsert(
            session,
            SourcePoster,
            {
                "title_id": title.id,
                "source": provider.name,
                "anchor": title.external_id,
                "external_id": poster.external_id,
                "path": path,
                "url": url,
                "collected_at": now,
                "expires_at": expires,
            },
            ["title_id"],
        )
        title.poster_path = path
        return obsolete

    async def cleanup(
        self,
        session: AsyncSession,
        now: datetime,
        enabled: frozenset[str],
    ) -> list[str]:
        """Remove expired, disabled, or remapped data without touching other providers."""
        disabled = {"tmdb", "animeschedule"} - set(enabled)

        for model, column in (
            (TitleSourceRecord, TitleSourceRecord.source),
            (SourceEpisode, SourceEpisode.source),
            (SourcePopularity, SourcePopularity.source),
        ):
            await session.execute(
                delete(model).where(
                    (model.expires_at.is_not(None) & (model.expires_at <= now))
                    | column.in_(disabled)
                )
            )

        if "animeschedule" in disabled:
            await session.execute(
                delete(TitleExternalId).where(TitleExternalId.mapping_source == "animeschedule")
            )
        if disabled:
            collectors = set(disabled)
            if "animeschedule" in disabled:
                collectors.add("animeschedule_episodes")
            await session.execute(
                delete(SourceCollection).where(SourceCollection.collector.in_(collectors))
            )

        titles = {
            title.id: title for title in await IdentifierRepository().load(session, now, enabled)
        }
        posters = list((await session.execute(select(SourcePoster))).scalars())
        obsolete: list[str] = []
        for poster in posters:
            tracked = titles.get(poster.title_id)
            title = await session.scalar(
                select(Title)
                .where(Title.id == poster.title_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            invalid = (
                title is None
                or tracked is None
                or poster.source in disabled
                or (poster.expires_at is not None and utc(poster.expires_at) <= now)
                or poster.anchor != tracked.anchor
                or not poster_matches(tracked, poster.source, poster.external_id)
            )
            replaced = title is not None and title.poster_path != poster.path
            if not invalid and not replaced:
                continue
            if title is not None and title.poster_path == poster.path:
                primary = (
                    self._posters.existing_public_path(tracked.anilist_id)
                    if tracked is not None and tracked.anilist_id
                    else None
                )
                title.poster_path = primary
            obsolete.append(poster.path)
            await session.delete(poster)
            if invalid and title is not None:
                # Allow another poster provider to fill the gap on the next cycle.
                await session.execute(
                    delete(SourceCollection).where(
                        SourceCollection.title_id == title.id,
                        SourceCollection.collector.in_(["tmdb", "tvmaze"]),
                    )
                )
        await session.flush()
        return obsolete
