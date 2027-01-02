"""Storage and scheduling shared by daily community popularity collectors."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mvs_index.db.source_models import SourceFetchSchedule, TitleExternalId
from mvs_index.db.timeseries_models import TsEntity, TsMetric
from mvs_index.sources.community import ALTERNATE_MAL, CommunityWork
from mvs_index.sources.domain import Identifier, TrackedTitle
from mvs_index.sources.identifiers import IdentifierRepository
from mvs_index.timeseries.store import (
    Observation,
    ensure_entity,
    ensure_series,
    finish_run,
    get_run,
    link_entity,
    write_observations,
)

Sessions = async_sessionmaker[AsyncSession]
WHOLE_SOURCE = "*"
ANILIST_SOURCE = "anilist_lookup"
# Unmatched titles checked by an older lookup are retried once.
LOOKUP_VERSION = 2


class DailyCollector(Protocol):
    source: str

    async def run(self, now: datetime) -> None: ...


@dataclass(frozen=True)
class StoredMatch:
    match: Identifier
    checked_at: datetime
    outdated: bool = False


def missing_counts(matches: Iterable[Identifier | None]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for match in matches:
        if match is None or match.status == "missing":
            counts["no_mapping"] += 1
        elif match.status == "ambiguous":
            counts["ambiguous"] += 1
    return counts


class FetchSchedule:
    """Claims each request in the database before it is sent."""

    def __init__(self, sessions: Sessions, source: str, credential: str = "") -> None:
        self._sessions = sessions
        self._source = source
        self._credential = credential

    async def blocked(self, now: datetime) -> bool:
        async with self._sessions() as session:
            gate = await session.get(SourceFetchSchedule, (self._source, WHOLE_SOURCE))
        if gate is None:
            return False
        stopped = gate.disabled_reason is not None and gate.credential == self._credential
        return stopped or now < gate.next_allowed_at

    async def claim(self, endpoint: str, now: datetime, wait: timedelta) -> bool:
        values = {"next_allowed_at": now + wait, "last_attempt_at": now}
        async with self._sessions() as session:
            claimed = await session.scalar(
                insert(SourceFetchSchedule)
                .values(source=self._source, endpoint=endpoint, **values)
                .on_conflict_do_update(
                    index_elements=["source", "endpoint"],
                    set_=values,
                    where=SourceFetchSchedule.next_allowed_at <= now,
                )
                .returning(SourceFetchSchedule.endpoint)
            )
            await session.commit()
        return claimed is not None

    async def get(self, endpoint: str) -> SourceFetchSchedule | None:
        async with self._sessions() as session:
            return await session.get(SourceFetchSchedule, (self._source, endpoint))

    async def postpone(self, endpoint: str, until: datetime) -> None:
        await self._set(endpoint, next_allowed_at=until)

    async def pause(self, until: datetime) -> None:
        await self._set(WHOLE_SOURCE, next_allowed_at=until, disabled_reason=None)

    async def disable(self, until: datetime, reason: str) -> None:
        await self._set(
            WHOLE_SOURCE,
            next_allowed_at=until,
            disabled_reason=reason[:64],
            credential=self._credential,
        )

    async def _set(self, endpoint: str, **values) -> None:
        async with self._sessions() as session:
            await session.execute(
                insert(SourceFetchSchedule)
                .values(source=self._source, endpoint=endpoint, **values)
                .on_conflict_do_update(index_elements=["source", "endpoint"], set_=values)
            )
            await session.commit()


async def anilist_rows(session: AsyncSession) -> dict[int, TitleExternalId]:
    rows = await session.execute(
        select(TitleExternalId).filter_by(mapping_source=ANILIST_SOURCE, provider="mal")
    )
    return {row.title_id: row for row in rows.scalars()}


async def with_anilist(session: AsyncSession, titles: list[TrackedTitle]) -> list[TrackedTitle]:
    """Add AniList's MAL ID and native title for community matching only."""
    rows = await anilist_rows(session)
    result = []
    for title in titles:
        row = rows.get(title.id)
        if row is not None and row.anchor == title.anchor:
            native = (row.extra or {}).get("native")
            title = replace(
                title,
                identifiers=title.identifiers
                | {ALTERNATE_MAL: Identifier(row.status, row.external_id)},
                aliases=(native,) if native else (),
            )
        result.append(title)
    return result


class CommunityStore:
    """Matches, links and daily values of one source. Matches stay out of public reads."""

    def __init__(self, source: str, url: Callable[[str], str]) -> None:
        self.source = source
        self._url = url

    async def load(
        self, session: AsyncSession, now: datetime
    ) -> tuple[list[TrackedTitle], dict[int, StoredMatch]]:
        titles = await IdentifierRepository().load(session, now)
        titles = await with_anilist(session, titles)
        anchors = {title.id: title.anchor for title in titles}
        rows = await session.execute(
            select(TitleExternalId).filter_by(mapping_source=self.source, provider=self.source)
        )
        return titles, {
            row.title_id: StoredMatch(
                Identifier(row.status, row.external_id, tuple(row.candidates)),
                row.collected_at,
                not row.external_id and (row.extra or {}).get("lookup") != LOOKUP_VERSION,
            )
            for row in rows.scalars()
            if row.title_id in anchors and row.anchor == anchors[row.title_id]
        }

    async def save_matches(
        self,
        session: AsyncSession,
        titles: Iterable[TrackedTitle],
        matches: dict[int, Identifier],
        now: datetime,
    ) -> None:
        for title in titles:
            match = matches.get(title.id)
            if match is None:
                continue
            values = {
                "anchor": title.anchor,
                "status": match.status,
                "external_id": match.value,
                "candidates": list(match.candidates),
                "extra": {"lookup": LOOKUP_VERSION},
                "collected_at": now,
            }
            await session.execute(
                insert(TitleExternalId)
                .values(
                    title_id=title.id, mapping_source=self.source, provider=self.source, **values
                )
                .on_conflict_do_update(
                    index_elements=["title_id", "mapping_source", "provider"], set_=values
                )
            )
            entity = (
                await ensure_entity(session, self.source, match.value, self._url(match.value))
                if match.value
                else None
            )
            await link_entity(session, self.source, title.id, entity, now.date(), self.source)

    async def save_values(
        self, session: AsyncSession, run_id: int, works: Iterable[CommunityWork], now: datetime
    ) -> None:
        metrics = dict(
            (
                await session.execute(
                    select(TsMetric.code, TsMetric.id).filter_by(source=self.source, version=1)
                )
            ).all()
        )
        rows: list[Observation] = []
        for work in works:
            entity = await ensure_entity(
                session, self.source, work.external_id, self._url(work.external_id)
            )
            series = await ensure_series(
                session,
                entity,
                [metrics[code] for code in work.values],
                f"community:{self.source}",
                "community",
            )
            rows += [
                Observation(
                    series[metrics[code]], now.date(), value, now, work.sample_sizes.get(code)
                )
                for code, value in work.values.items()
            ]
            await session.execute(
                update(TsEntity).where(TsEntity.id == entity).values(collected_through=now.date())
            )
        await write_observations(session, run_id, rows)

    async def record(
        self,
        session: AsyncSession,
        kind: str,
        now: datetime,
        expected: int,
        received: int,
        missing: Counter[str] | None = None,
        error: str | None = None,
    ) -> None:
        run = await get_run(session, self.source, kind, now.date(), now)
        if error:
            status = "failed"
        else:
            status = "ok" if received == expected else "partial"
        finish_run(run, now, status, expected, received, dict(missing or {}), error)
