"""Daily Annict snapshots for catalog titles."""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from sqlalchemy import select

from mvs_index.collection.errors import ProviderError
from mvs_index.db.models import TitleDetails
from mvs_index.sources.annict import PROVIDERS, AnnictClient, nearby_seasons, search_term, work_url
from mvs_index.sources.community import (
    CommunityWork,
    has_ids,
    match_works,
    still_matches,
    unique_matches,
)
from mvs_index.sources.domain import Identifier, TrackedTitle, retry_after
from mvs_index.timeseries.anilist_ids import AniListIds
from mvs_index.timeseries.community import (
    LOOKUP_VERSION,
    CommunityStore,
    FetchSchedule,
    Sessions,
    StoredMatch,
    missing_counts,
)
from mvs_index.timeseries.store import get_run

logger = logging.getLogger(__name__)
COLLECT_AT = time(1)
RETRY_AFTER = timedelta(hours=2)
REJECTED_WAIT = timedelta(days=1)
REMAP_AFTER = timedelta(days=7)
ENDPOINT = "works"
REMAP = f"remap-{LOOKUP_VERSION}"


class AnnictCollector:
    source = "annict"

    def __init__(
        self, sessions: Sessions, client: AnnictClient, anilist: AniListIds | None = None
    ) -> None:
        self._anilist = anilist
        self._sessions = sessions
        self._client = client
        self._store = CommunityStore(self.source, work_url)
        self._schedule = FetchSchedule(sessions, self.source)

    async def run(self, now: datetime) -> None:
        async with self._sessions() as session:
            titles, stored = await self._store.load(session, now)
        if not any(has_ids(t, PROVIDERS) or (self._anilist and t.anilist_id) for t in titles):
            return
        if await self._schedule.claim(REMAP, now, timedelta(days=3650)):
            # Run the one-time retry right after deploying.
            await self._schedule.postpone(ENDPOINT, now)
        if not await self._schedule.claim(ENDPOINT, now, RETRY_AFTER):
            return
        ready = self._anilist is None or await self._anilist.refresh(now)
        async with self._sessions() as session:
            titles, stored = await self._store.load(session, now)
        eligible = [title for title in titles if has_ids(title, PROVIDERS)]
        try:
            if not ready and not any(m.match.value for m in stored.values()):
                raise ProviderError("annict: anilist ids unavailable")
            if eligible:
                await self._collect(titles, eligible, stored, now, ready)
        except ProviderError as exc:
            wait = max(retry_after(exc.retry_after, now) or RETRY_AFTER, RETRY_AFTER)
            if exc.status_code in (401, 403):
                wait = REJECTED_WAIT
            await self._schedule.postpone(ENDPOINT, now + wait)
            async with self._sessions() as session:
                await self._store.record(session, "collect", now, len(eligible), 0, error=str(exc))
                await session.commit()
            raise
        tomorrow = datetime.combine(now.date() + timedelta(days=1), COLLECT_AT, now.tzinfo)
        await self._schedule.postpone(ENDPOINT, tomorrow)

    async def _collect(
        self,
        titles: list[TrackedTitle],
        eligible: list[TrackedTitle],
        stored: dict[int, StoredMatch],
        now: datetime,
        ready: bool = True,
    ) -> None:
        known = {t.id: m.match.value for t in eligible if (m := stored.get(t.id)) and m.match.value}
        works = {w.external_id: w for w in await self._client.by_ids(known.values())}
        matches: dict[int, Identifier] = {}
        search: list[TrackedTitle] = []
        for title in eligible:
            work = works.get(known.get(title.id, ""))
            previous = stored.get(title.id)
            if work is not None and still_matches(title, work, PROVIDERS):
                matches[title.id] = previous.match
            elif (
                previous is None
                or previous.outdated
                or title.id in known
                or now - previous.checked_at >= REMAP_AFTER
            ):
                search.append(title)

        found: dict[int, Identifier] = {}
        unsearched: list[TrackedTitle] = []
        if search:
            try:
                if not ready:
                    raise ProviderError("annict: anilist ids unavailable")
                found, candidates = await self._lookup(search, now)
            except ProviderError as exc:
                if not matches:
                    raise
                # Keep today's snapshots; the lookup is retried with tomorrow's run.
                logger.warning("annict lookup failed: %s", exc)
                unsearched = search
            else:
                works.update({w.external_id: w for w in candidates})
        settled = unique_matches({**matches, **found})
        changed = {t: m for t, m in settled.items() if t in found or m != matches[t]}
        dropped = {t.id: Identifier("missing") for t in titles if t.id in stored}
        for title in eligible:
            dropped.pop(title.id, None)

        chosen: list[CommunityWork] = [works[m.value] for m in settled.values() if m.value]
        current = {t: m.match for t, m in stored.items()} | dropped | settled
        waiting = {t.id for t in unsearched}
        missing = missing_counts(current.get(t.id) for t in titles if t.id not in waiting)
        missing["error"] = len(waiting)
        async with self._sessions() as session:
            await self._store.save_matches(session, titles, dropped | changed, now)
            run = await get_run(session, self.source, "collect", now.date(), now)
            await self._store.save_values(session, run.id, chosen, now)
            await self._store.record(session, "collect", now, len(titles), len(chosen), missing)
            await session.commit()

    async def _lookup(
        self, search: list[TrackedTitle], now: datetime
    ) -> tuple[dict[int, Identifier], list[CommunityWork]]:
        candidates = await self._client.by_seasons(await self._seasons(search, now))
        found = match_works(search, candidates, PROVIDERS)
        if any(m.status == "missing" for m in found.values()):
            candidates += await self._client.newest()
            found = match_works(search, candidates, PROVIDERS)
        terms = [
            term
            for t in reversed(search)  # Newest catalog titles first if the cap applies.
            if found[t.id].status == "missing" and t.aliases
            if (term := search_term(t.aliases[0]))
        ]
        if terms:
            candidates += await self._client.by_titles(terms)
            found = match_works(search, candidates, PROVIDERS)
        return found, candidates

    async def _seasons(self, titles: list[TrackedTitle], now: datetime) -> set[str]:
        async with self._sessions() as session:
            rows = await session.execute(
                select(TitleDetails.title_id, TitleDetails.season, TitleDetails.season_year).where(
                    TitleDetails.title_id.in_([t.id for t in titles])
                )
            )
            known = {title_id: (season, year) for title_id, season, year in rows}
        return set().union(
            *(nearby_seasons(*known.get(t.id, (None, None)), now.date()) for t in titles)
        )
