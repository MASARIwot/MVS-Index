"""Read stored supplemental data and merge it behind primary AniList values."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.calendar.store import StoredCalendarEvent
from mvs_index.calendar.week import site_today
from mvs_index.collection.posters import PosterLibrary, fallback_poster
from mvs_index.db.models import CalendarEvent, EpisodeAiring, Title, TitleDetails
from mvs_index.db.source_models import SourceEpisode, SourcePopularity, TitleSourceRecord
from mvs_index.sources.domain import (
    SOURCE_NAMES,
    TrackedTitle,
    as_dict,
    as_list,
    present,
    source_url,
    utc,
)
from mvs_index.sources.identifiers import IdentifierRepository, canonical_anilist
from mvs_index.sources.japanese_storage import JapaneseSourceStorage
from mvs_index.sources.localization import load_localization
from mvs_index.sources.mikai_storage import MikaiStorage

METADATA_PRIORITY = ("ann", "wikidata", "animeschedule", "tvmaze")
EPISODE_PRIORITY = ("animeschedule", "shoboi", "tvmaze")
OPTIONAL_SOURCES = frozenset({"animeschedule", "tmdb"})


def attribution(
    source: str, url: str | None, collected_at: datetime | str | None = None
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "source": source,
        "name": SOURCE_NAMES.get(source, source),
        "url": url,
    }
    if collected_at is not None:
        result["collected_at"] = (
            utc(collected_at).isoformat() if isinstance(collected_at, datetime) else collected_at
        )
    return result


class SupplementalReader:
    def __init__(self, enabled: frozenset[str] = frozenset()) -> None:
        self._enabled = enabled

    def _available(self, source: str, expires_at: datetime | None, now: datetime) -> bool:
        if source in OPTIONAL_SOURCES and source not in self._enabled:
            return False
        return expires_at is None or utc(expires_at) > now

    async def titles(self, session: AsyncSession, now: datetime) -> dict[int, TrackedTitle]:
        return {
            title.id: title
            for title in await IdentifierRepository().load(session, now, self._enabled)
        }

    async def records(
        self,
        session: AsyncSession,
        titles: dict[int, TrackedTitle],
        now: datetime,
        title_id: int | None = None,
    ) -> dict[int, list[TitleSourceRecord]]:
        statement = select(TitleSourceRecord)
        if title_id is not None:
            statement = statement.where(TitleSourceRecord.title_id == title_id)
        result: dict[int, list[TitleSourceRecord]] = {}
        for row in (await session.execute(statement)).scalars():
            title = titles.get(row.title_id)
            if (
                title is not None
                and row.anchor == title.anchor
                and self._available(row.source, row.expires_at, now)
                and title.identifier(row.source) == row.external_id
            ):
                result.setdefault(row.title_id, []).append(row)
        for rows in result.values():
            rows.sort(
                key=lambda row: (
                    METADATA_PRIORITY.index(row.source)
                    if row.source in METADATA_PRIORITY
                    else len(METADATA_PRIORITY)
                )
            )
        return result

    async def enrich_title(
        self,
        session: AsyncSession,
        title: Title,
        payload: dict[str, Any],
        posters: PosterLibrary | None,
        now: datetime | None = None,
    ) -> None:
        if title.kind != "anime":
            return
        now = now or datetime.now(UTC)
        titles = await self.titles(session, now)
        tracked = titles.get(title.id)
        if tracked is None:
            return
        records = (await self.records(session, titles, now, title.id)).get(title.id, [])
        details = dict(as_dict(payload.get("details")))
        primary = await session.get(TitleDetails, title.id)
        anilist = canonical_anilist(title.external_id)
        primary_url = source_url("anilist", anilist) if anilist else None
        primary_time = (
            primary.collected_at
            if primary is not None and anilist and str(primary.anilist_id) == anilist
            else None
        )
        provenance: dict[str, Any] = {
            field: attribution("anilist", primary_url, primary_time) for field in details
        }

        def first(field: str) -> tuple[Any, TitleSourceRecord] | None:
            for record in records:
                stored = as_dict(as_dict(record.fields).get(field))
                value = stored.get("value")
                if present(value):
                    return value, record
            return None

        for field in (
            "description",
            "genres",
            "studios",
            "format",
            "status",
            "episodes",
            "start_date",
            "end_date",
        ):
            if present(details.get(field)):
                continue
            found = first(field)
            if found is not None:
                value, record = found
                details[field] = value
                provenance[field] = attribution(record.source, record.url, record.collected_at)

        if not present(details.get("other_studios")):
            found = first("companies")
            if found is not None:
                value, record = found
                studio_names = {
                    str(studio.get("name", "")).casefold()
                    for studio in as_list(details.get("studios"))
                    if isinstance(studio, dict)
                }
                others = [
                    {"name": company["name"], "role": company.get("role")}
                    for company in as_list(value)
                    if isinstance(company, dict)
                    and company.get("name")
                    and not (
                        str(company["name"]).casefold() in studio_names
                        and str(company.get("role", "")).casefold()
                        in ("animation production", "animation studio")
                    )
                ]
                if others:
                    details["other_studios"] = others
                    provenance["other_studios"] = attribution(
                        record.source, record.url, record.collected_at
                    )

        if not present(details.get("average_score")):
            found = first("score")
            if found is not None:
                value, record = found
                details["alternative_score"] = value
                provenance["alternative_score"] = attribution(
                    record.source, record.url, record.collected_at
                )

        for field, stored_name in (("name_en", title.name_en), ("name_uk", title.name_uk)):
            fallback_field = "title" if field == "name_en" else "title_uk"
            # AniList collectors copy the English name into name_uk.
            # A distinct Ukrainian name was entered locally.
            copied_english = (
                field == "name_uk"
                and anilist is not None
                and (stored_name or "").strip() == (title.name_en or "").strip()
            )
            ukrainian = first("title_uk") if copied_english else None
            if ukrainian is not None and ukrainian[0] != stored_name:
                value, record = ukrainian
                payload[field] = value
                provenance[field] = attribution(record.source, record.url, record.collected_at)
            elif stored_name and stored_name.strip():
                translated = (
                    field == "name_uk" and stored_name.strip() != (title.name_en or "").strip()
                )
                source = "anilist" if anilist and not translated else "local"
                provenance[field] = attribution(
                    source, primary_url if source == "anilist" else None
                )
            else:
                found = first(fallback_field)
                if found is not None:
                    value, record = found
                    payload[field] = value
                    provenance[field] = attribution(record.source, record.url, record.collected_at)

        mikai = await MikaiStorage().for_title(session, title)
        localized = await load_localization(
            session, title, mikai, anilist_backed=anilist is not None
        )
        if localized.title is not None:
            chosen = localized.title
            payload["name_uk"] = chosen.value
            provenance["name_uk"] = attribution(chosen.source, chosen.url, chosen.collected_at)
        if localized.description is not None:
            chosen = localized.description
            if mikai is not None and present(details.get("description")):
                mikai["replaced_description"] = {
                    **provenance.get("description", {}),
                    "text": details["description"],
                }
            details["description"] = chosen.value
            details["description_lang"] = "uk"
            provenance["description"] = attribution(chosen.source, chosen.url, chosen.collected_at)

        poster = posters.visible_url(title.poster_path) if posters is not None else None
        if poster:
            fallback = fallback_poster(poster)
            if fallback is not None:
                provenance["poster"] = attribution(fallback.source, fallback.url)
            else:
                provenance["poster"] = attribution("anilist", primary_url)

        if details:
            details["provenance"] = provenance
            payload["details"] = details

        sources: list[dict[str, Any]] = []
        for record in records:
            fields = {
                name: as_dict(stored).get("value")
                for name, stored in as_dict(record.fields).items()
                if present(as_dict(stored).get("value"))
            }
            if fields:
                sources.append(
                    {
                        **attribution(record.source, record.url, record.collected_at),
                        "external_id": record.external_id,
                        "fields": fields,
                    }
                )

        identifiers = []
        for provider, identifier in tracked.identifiers.items():
            identifiers.append(
                {
                    "provider": provider,
                    "status": identifier.status,
                    "id": identifier.value,
                    "url": (
                        source_url(provider, identifier.value)
                        if identifier.status == "resolved" and identifier.value
                        else None
                    ),
                    "candidates": list(identifier.candidates),
                    "mapping_sources": list(identifier.sources),
                    **(
                        {"season": identifier.extra["season"]}
                        if identifier.status == "resolved" and "season" in identifier.extra
                        else {}
                    ),
                }
            )

        popularity: dict[str, dict[str, Any]] = {}
        for row in (
            await session.execute(
                select(SourcePopularity)
                .where(SourcePopularity.title_id == title.id)
                .order_by(SourcePopularity.snapshot_date)
            )
        ).scalars():
            if (
                row.anchor != tracked.anchor
                or not self._available(row.source, row.expires_at, now)
                or tracked.identifier(row.source) != row.external_id
            ):
                continue
            series = popularity.setdefault(
                row.source,
                {
                    **attribution(row.source, source_url(row.source, row.external_id)),
                    "points": [],
                },
            )
            series["points"].append(
                {"snapshot_date": row.snapshot_date.isoformat(), "value": str(row.value)}
            )

        episodes = [
            item
            for item in await self.episodes(session, now, now + timedelta(days=9), titles)
            if item["title_id"] == title.id
        ]
        payload["supplemental"] = {
            "japanese": await JapaneseSourceStorage().for_title(session, title),
            "mikai": mikai,
            "identifiers": identifiers,
            "sources": sources,
            "popularity": list(popularity.values()),
            "episodes": episodes,
            "provenance": provenance,
        }

    async def episodes(
        self,
        session: AsyncSession,
        start: datetime,
        end: datetime,
        titles: dict[int, TrackedTitle] | None = None,
    ) -> list[dict[str, Any]]:
        """Return supplemental episodes that AniList has not already published."""
        now = start
        if titles is None:
            titles = await self.titles(session, now)
        rows = list(
            (
                await session.execute(
                    select(SourceEpisode)
                    .where(SourceEpisode.airing_at > start, SourceEpisode.airing_at < end)
                    .order_by(SourceEpisode.airing_at, SourceEpisode.id)
                )
            ).scalars()
        )
        if not rows:
            return []
        primary = (
            await session.execute(
                select(EpisodeAiring.title_id, EpisodeAiring.episode).where(
                    EpisodeAiring.title_id.is_not(None),
                    EpisodeAiring.airing_at > start - timedelta(days=2),
                )
            )
        ).all()
        seen: set[tuple[int, int]] = {
            (title_id, episode) for title_id, episode in primary if title_id is not None
        }
        rows.sort(
            key=lambda row: (
                EPISODE_PRIORITY.index(row.source)
                if row.source in EPISODE_PRIORITY
                else len(EPISODE_PRIORITY),
                utc(row.airing_at),
                row.id,
            )
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            title = titles.get(row.title_id)
            if (
                title is None
                or row.anchor != title.anchor
                or not self._available(row.source, row.expires_at, now)
                or title.identifier(row.source) != row.mapping_id
            ):
                continue
            key = (row.title_id, row.episode)
            if key in seen:
                continue
            seen.add(key)
            result.append(
                {
                    "id": f"source-{row.id}",
                    "anilist_id": None,
                    "media_id": int(title.anilist_id) if title.anilist_id else None,
                    "title_id": title.id,
                    "title_en": title.name_en,
                    "title_uk": title.name_uk,
                    "episode": row.episode,
                    "airing_at": utc(row.airing_at).isoformat(),
                    "collected_at": utc(row.collected_at).isoformat(),
                    "channel": row.channel,
                    "source": row.source,
                    "source_name": SOURCE_NAMES.get(row.source, row.source),
                    "source_url": row.url,
                }
            )
        result.sort(key=lambda item: (item["airing_at"], item["title_id"], item["episode"]))
        return result

    async def calendar(
        self,
        session: AsyncSession,
        *,
        start: date | None = None,
        end: date | None = None,
        title_id: int | None = None,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Derive missing premiere and finale dates from stored supplemental metadata."""
        now = now or datetime.now(UTC)
        today = site_today(now)
        lower = start or today - timedelta(days=90)
        upper = end or today + timedelta(days=90)
        titles = await self.titles(session, now)
        records = await self.records(session, titles, now, title_id)
        if not records:
            return []
        existing = {
            (row.title_id, row.kind)
            for row in (
                await session.execute(
                    select(CalendarEvent.title_id, CalendarEvent.kind).where(
                        CalendarEvent.title_id.in_(list(records)),
                        CalendarEvent.kind.in_(["premiere", "season_finale"]),
                    )
                )
            ).all()
        }
        result: list[dict[str, Any]] = []
        for local_id, rows in records.items():
            title = titles[local_id]
            for field, kind in (("start_date", "premiere"), ("end_date", "season_finale")):
                if (local_id, kind) in existing:
                    continue
                for record in rows:
                    value = as_dict(as_dict(record.fields).get(field)).get("value")
                    if not isinstance(value, str) or len(value) != 10:
                        continue
                    try:
                        day = date.fromisoformat(value)
                    except ValueError:
                        continue
                    if lower <= day <= upper:
                        result.append(
                            {
                                "id": f"source-{local_id}-{kind}",
                                "event_date": day,
                                "kind": kind,
                                "title": title,
                                "source": record.source,
                                "source_name": SOURCE_NAMES.get(record.source, record.source),
                                "source_url": record.url,
                            }
                        )
                    break
        result.sort(key=lambda item: (item["event_date"], item["title"].id))
        return result

    async def calendar_events(
        self,
        session: AsyncSession,
        existing: list[StoredCalendarEvent],
        *,
        start: date | None = None,
        end: date | None = None,
        title_id: int | None = None,
    ) -> list[StoredCalendarEvent]:
        fallback = await self.calendar(session, start=start, end=end, title_id=title_id)
        if not fallback:
            return existing
        events = list(existing)
        for item in fallback:
            title: TrackedTitle = item["title"]
            kind = item["kind"]
            events.append(
                StoredCalendarEvent(
                    id=-(title.id * 2 + (1 if kind == "season_finale" else 0)),
                    event_date=item["event_date"],
                    kind=kind,
                    title_en=title.name_en,
                    title_uk=title.name_uk,
                    title_id=title.id,
                    related_title=title.name_en,
                    related_title_uk=title.name_uk,
                    ticker_id=None,
                    symbol=None,
                    poster_path=title.poster_path,
                    source=item["source"],
                    source_name=item["source_name"],
                    source_url=item["source_url"],
                )
            )
        events.sort(key=lambda event: (event.event_date, event.id))
        return events
