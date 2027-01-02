"""Weekly franchise mapping and daily Wikipedia page views."""

from __future__ import annotations

import logging
import time as clock_time
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from urllib.parse import quote

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mvs_index.collection.errors import HttpRateLimitError, ProviderError
from mvs_index.db.source_models import JapaneseSourceRecord
from mvs_index.db.timeseries_models import (
    TsEntity,
    TsEntityLink,
    TsMetric,
    TsObservation,
    TsRun,
    WikiMapping,
)
from mvs_index.sources.domain import as_dict
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.identifiers import IdentifierRepository
from mvs_index.sources.japanese_domain import media_wiki_error
from mvs_index.timeseries.fallback import FallbackMapper
from mvs_index.timeseries.franchises import LANGUAGES, Franchise, FranchiseMapper
from mvs_index.timeseries.store import (
    BACKFILLED,
    INFERRED_ZERO,
    Observation,
    ensure_entity,
    ensure_series,
    finish_run,
    get_run,
    write_observations,
)

logger = logging.getLogger(__name__)
SOURCE = "wikipedia"
METRIC = "wikipedia.pageviews"
METHOD = "wikidata_franchise"
API = "https://wikimedia.org/api/rest_v1/metrics/pageviews"
COLLECT_AT = time(6, 0)
BACKFILL_DAYS = 365
RECHECK_DAYS = 7
REMAP_AFTER = timedelta(days=7)
RETRY_AFTER = timedelta(hours=1)
MAX_ERRORS = 5
COLLAPSE_DAYS = 7
COLLAPSE_MINIMUM = 20


def _at(day: date, now: datetime) -> datetime:
    return datetime.combine(day, COLLECT_AT, now.tzinfo)


def _span(start: date, end: date) -> str:
    return f"{start:%Y%m%d}/{end:%Y%m%d}"


def _views(payload: object) -> dict[date, int]:
    if payload is None:
        return {}
    items = as_dict(payload).get("items")
    if not isinstance(items, list):
        raise ProviderError("wikipedia: unusable pageviews response")
    result = {}
    for item in items:
        stamp, views = as_dict(item).get("timestamp"), as_dict(item).get("views")
        if not isinstance(stamp, str) or not isinstance(views, int) or views < 0:
            raise ProviderError("wikipedia: unusable pageviews item")
        try:
            result[datetime.strptime(stamp[:8], "%Y%m%d").date()] = views
        except ValueError:
            raise ProviderError("wikipedia: unusable pageviews date") from None
    return result


class PageviewsClient:
    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def _get(self, path: str) -> dict[date, int]:
        return _views(
            await self._http.json(f"{API}/{path}", accept="application/json", allow_404=True)
        )

    async def loaded_days(self, language: str, start: date, end: date) -> set[date]:
        path = f"aggregate/{language}.wikipedia/all-access/user/daily/{_span(start, end)}"
        return set(await self._get(path))

    async def article(self, language: str, title: str, start: date, end: date) -> dict[date, int]:
        name = quote(title.replace(" ", "_"), safe="")
        return await self._get(
            f"per-article/{language}.wikipedia/all-access/user/{name}/daily/{_span(start, end)}"
        )

    async def exists(self, language: str, title: str) -> bool:
        """A missing or redirected article also yields 404 from the pageviews API."""
        payload = media_wiki_error(
            SOURCE,
            await self._http.json(
                f"https://{language}.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "prop": "info",
                    "titles": title.replace("_", " "),
                    "format": "json",
                    "formatversion": 2,
                },
                accept="application/json",
            ),
        )
        pages = as_dict(payload.get("query")).get("pages")
        if not isinstance(pages, list) or not pages:
            raise ProviderError("wikipedia: unusable page response")
        return not any(flag in as_dict(pages[0]) for flag in ("missing", "invalid", "redirect"))


def observations(
    series_id: int,
    views: dict[date, int],
    loaded: set[date],
    start: date,
    end: date,
    first_seen: date | None,
    stored: set[date],
    now: datetime,
    backfill_before: date | None,
) -> list[Observation]:
    """Wikimedia omits zero days. Infer them only on loaded days after the first view."""
    seen = [day for day in (*views, first_seen) if day is not None]
    if not seen:
        return []
    first = min(seen)
    rows = []
    day = max(start, first)
    while day <= end:
        flags = BACKFILLED if backfill_before and day < backfill_before else 0
        if day in views:
            rows.append(Observation(series_id, day, float(views[day]), now, flags=flags))
        elif day in loaded and day not in stored:
            rows.append(Observation(series_id, day, 0.0, now, flags=flags | INFERRED_ZERO))
        day += timedelta(days=1)
    return rows


class WikipediaCollector:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        mapper: FranchiseMapper,
        client: PageviewsClient,
        budget_seconds: float = 60.0,
        fallback: FallbackMapper | None = None,
    ) -> None:
        self._fallback = fallback
        self._sessions = sessions
        self._mapper = mapper
        self._client = client
        self._budget = budget_seconds

    async def run(self, now: datetime) -> None:
        await self.refresh_mapping(now)
        await self.collect(now)

    async def refresh_mapping(self, now: datetime) -> bool:
        async with self._sessions() as session:
            titles = await IdentifierRepository().load(session, now)
            previous = {
                row.title_id: row for row in (await session.execute(select(WikiMapping))).scalars()
            }
            known = {title_id: row.wikidata_id for title_id, row in previous.items()}
            last = await session.scalar(select(func.max(WikiMapping.checked_at)))
            wanted = {title.id: title.identifier("wikidata") for title in titles}
            outdated = any(row.method is None for row in previous.values())
            latest = await session.scalar(
                select(TsRun)
                .filter_by(source=SOURCE, kind="mapping")
                .order_by(TsRun.finished_at.desc())
                .limit(1)
            )
            if latest is not None and latest.status == "partial":
                # A failed fallback lookup is retried hourly, also across restarts.
                if now < latest.finished_at + RETRY_AFTER:
                    return False
                outdated = True
            if not titles or (
                wanted == known and not outdated and last is not None and now - last < REMAP_AFTER
            ):
                return False
            anchors = {title.id: title.anchor for title in titles}
            pages = {
                title_id: page
                for title_id, page, anchor in await session.execute(
                    select(
                        JapaneseSourceRecord.title_id,
                        JapaneseSourceRecord.external_id,
                        JapaneseSourceRecord.anchor,
                    ).where(
                        JapaneseSourceRecord.source == "jawikipedia",
                        JapaneseSourceRecord.status == "matched",
                        JapaneseSourceRecord.title_id.is_not(None),
                    )
                )
                if page and page.isdigit() and anchors.get(title_id) == anchor
            }
        resolved = await self._mapper.map({qid for qid in wanted.values() if qid})

        failed = False
        recovered: dict[int, tuple[Franchise, str]] = {}
        kept: set[int] = set()
        unmapped = [title for title in titles if not wanted[title.id]]
        if self._fallback is not None and unmapped:
            try:
                recovered = await self._fallback.map(unmapped, pages)
            except ProviderError as exc:
                # Keep earlier fallback results and direct mappings while a lookup is down.
                logger.warning("wikipedia fallback mapping failed: %s", type(exc).__name__)
                failed = True
                kept = {
                    t.id
                    for t in unmapped
                    if t.id in previous
                    and previous[t.id].wikidata_id is None
                    and previous[t.id].method not in (None, "direct", "none")
                }

        results: dict[int, Franchise] = {}
        for title in titles:
            qid = wanted[title.id]
            if title.id in kept:
                continue
            found = title.identifiers.get("wikidata")
            if qid:
                results[title.id] = resolved[qid]
            elif title.id in recovered:
                results[title.id] = recovered[title.id][0]
            elif found is not None and found.status == "ambiguous":
                results[title.id] = Franchise("ambiguous", reason="wikidata_id")
            else:
                results[title.id] = Franchise("no_mapping", reason="no_wikidata_id")

        async with self._sessions() as session:
            day = now.date()
            links = defaultdict(dict)
            rows = await session.execute(
                select(TsEntityLink, TsEntity.external_key)
                .join(TsEntity, TsEntity.id == TsEntityLink.entity_id)
                .where(TsEntity.source == SOURCE, TsEntityLink.valid_to.is_(None))
            )
            for link, key in rows:
                links[link.title_id][key] = link
            entities: dict[str, int] = {}
            for title_id, result in results.items():
                method = "direct" if wanted[title_id] else "none"
                if title_id in recovered:
                    method = recovered[title_id][1]
                values = {
                    "method": method,
                    "wikidata_id": wanted[title_id],
                    "status": result.status,
                    "franchise_key": result.root,
                    "label": result.label,
                    "reason": result.reason,
                    "checked_at": now,
                }
                await session.execute(
                    insert(WikiMapping)
                    .values(title_id=title_id, **values)
                    .on_conflict_do_update(index_elements=["title_id"], set_=values)
                )
                target = {
                    f"{lang}wiki:{name.replace(' ', '_')}": (lang, name)
                    for lang, name in result.articles.items()
                }
                for key, link in links[title_id].items():
                    if key not in target:
                        link.valid_to = day
                    else:
                        link.franchise_key = result.root
                for key in target.keys() - links[title_id].keys():
                    if key not in entities:
                        lang, name = target[key]
                        url = f"https://{lang}.wikipedia.org/wiki/{quote(name.replace(' ', '_'))}"
                        entities[key] = await ensure_entity(session, SOURCE, key, url)
                    await session.execute(
                        insert(TsEntityLink)
                        .values(
                            entity_id=entities[key],
                            title_id=title_id,
                            valid_from=day,
                            method=METHOD,
                            franchise_key=result.root,
                        )
                        .on_conflict_do_update(
                            index_elements=["entity_id", "title_id", "valid_from"],
                            set_={"valid_to": None, "franchise_key": result.root},
                        )
                    )
            counts = Counter(result.status for result in results.values())
            counts.update(previous[title_id].status for title_id in kept)
            mapped = counts.pop("mapped", 0)
            run = await get_run(session, SOURCE, "mapping", day, now)
            status = "partial" if failed else "ok"
            finish_run(run, now, status, len(titles), mapped, dict(counts))
            await session.commit()
        return True

    async def collect(self, now: datetime) -> None:
        target = now.date() - timedelta(days=1)
        linked = select(TsEntityLink.entity_id).where(TsEntityLink.valid_to.is_(None))
        active = select(TsEntity).where(TsEntity.source == SOURCE, TsEntity.id.in_(linked))
        if now.time() < COLLECT_AT:
            # Only an article's first backfill may run before the daily slot.
            active = active.where(TsEntity.collected_through.is_(None))
        async with self._sessions() as session:
            due = list(
                (
                    await session.execute(
                        active.where(
                            or_(TsEntity.next_refresh_at.is_(None), TsEntity.next_refresh_at <= now)
                        ).order_by(TsEntity.next_refresh_at.asc().nulls_first(), TsEntity.id)
                    )
                ).scalars()
            )
            if not due:
                return
            metric = await session.scalar(select(TsMetric.id).filter_by(code=METRIC, version=1))
            run = await get_run(session, SOURCE, "collect", target, now)
            if run.status != "running":
                # New articles reopen a finished day; hold aggregation until they are in.
                run.status, run.started_at = "running", now
            run_id = run.id
            await session.commit()

        starts = {entity.id: self._start(entity.collected_through, target) for entity in due}
        earliest: dict[str, date] = {}
        for entity in due:
            lang = entity.external_key.split("wiki:", 1)[0]
            earliest[lang] = min(earliest.get(lang, target), starts[entity.id])
        loaded: dict[str, set[date]] = {}
        try:
            for lang in LANGUAGES:
                if lang in earliest:
                    loaded[lang] = await self._client.loaded_days(lang, earliest[lang], target)
        except ProviderError as exc:
            await self._summarize(now, target, type(exc).__name__)
            raise

        began = clock_time.monotonic()
        errors = 0
        failure: str | None = None
        try:
            for entity in due:
                lang, name = entity.external_key.split("wiki:", 1)
                start = starts[entity.id]
                try:
                    views = await self._client.article(lang, name, start, target)
                    # Without any views, confirm the article exists before inferring zeros.
                    gone = not any(views.values()) and not await self._client.exists(lang, name)
                except HttpRateLimitError:
                    raise
                except ProviderError as exc:
                    errors += 1
                    failure = type(exc).__name__
                    async with self._sessions() as session:
                        await session.execute(
                            update(TsEntity)
                            .where(TsEntity.id == entity.id)
                            .values(
                                state="error",
                                state_reason="fetch_failed",
                                next_refresh_at=now + RETRY_AFTER,
                            )
                        )
                        await session.commit()
                    if errors >= MAX_ERRORS:
                        raise
                    continue
                errors = 0
                if gone:
                    async with self._sessions() as session:
                        await session.execute(
                            update(TsEntity)
                            .where(TsEntity.id == entity.id)
                            .values(
                                state="gone",
                                state_reason="article_missing",
                                next_refresh_at=_at(now.date() + timedelta(days=1), now),
                            )
                        )
                        await session.commit()
                    continue
                await self._store(
                    entity.id, lang, metric, run_id, views, loaded[lang], start, target, now
                )
                if clock_time.monotonic() - began >= self._budget:
                    break
        except ProviderError as exc:
            failure = type(exc).__name__
            raise
        finally:
            await self._summarize(now, target, failure)

    @staticmethod
    def _start(through: date | None, target: date) -> date:
        oldest = target - timedelta(days=BACKFILL_DAYS - 1)
        if through is None:
            return oldest
        return max(
            oldest, min(through + timedelta(days=1), target - timedelta(days=RECHECK_DAYS - 1))
        )

    async def _store(
        self,
        entity_id: int,
        lang: str,
        metric: int,
        run_id: int,
        views: dict[date, int],
        loaded: set[date],
        start: date,
        target: date,
        now: datetime,
    ) -> None:
        async with self._sessions() as session:
            entity = await session.get(TsEntity, entity_id)
            series = (
                await ensure_series(session, entity_id, [metric], f"lang:{lang}", "language")
            )[metric]
            mine = TsObservation.series_id == series
            first = await session.scalar(select(func.min(TsObservation.day)).where(mine))
            stored = set(
                (
                    await session.execute(
                        select(TsObservation.day).where(
                            mine, TsObservation.day >= start, TsObservation.value > 0
                        )
                    )
                ).scalars()
            )
            history = (
                target - timedelta(days=RECHECK_DAYS - 1)
                if entity.collected_through is None
                else None
            )
            rows = observations(series, views, loaded, start, target, first, stored, now, history)
            await write_observations(session, run_id, rows)

            days = [day for day in loaded if start <= day <= target]
            if days and entity.collected_through is None:
                # Tells aggregation to rebuild older history for this late article.
                finish_run(
                    await get_run(session, SOURCE, "backfill", now.date(), now), now, "ok", 1, 1
                )
            if days:
                entity.collected_through = max(max(days), entity.collected_through or start)
            entity.state, entity.state_reason = "active", None
            if entity.collected_through == target:
                entity.next_refresh_at = _at(now.date() + timedelta(days=1), now)
            elif now.time() < COLLECT_AT:
                entity.next_refresh_at = _at(now.date(), now)
            else:
                entity.next_refresh_at = now + RETRY_AFTER
            if await self._collapsed(session, series, target):
                entity.state, entity.state_reason = "suspect", "views_collapsed"
            await session.commit()

    @staticmethod
    async def _collapsed(session: AsyncSession, series: int, target: date) -> bool:
        """A sudden week of zeros often means the article was renamed."""
        cut = target - timedelta(days=COLLAPSE_DAYS)
        recent = TsObservation.day > cut
        rows = {
            flag: (count, mean)
            for flag, count, mean in await session.execute(
                select(recent, func.count(), func.avg(TsObservation.value))
                .where(
                    TsObservation.series_id == series,
                    TsObservation.day > cut - timedelta(days=28),
                )
                .group_by(recent)
            )
        }
        count, mean = rows.get(True, (0, 0))
        before = rows.get(False, (0, 0))[1]
        return count == COLLAPSE_DAYS and mean == 0 and before >= COLLAPSE_MINIMUM

    async def _summarize(self, now: datetime, target: date, error: str | None) -> None:
        linked = select(TsEntityLink.entity_id).where(TsEntityLink.valid_to.is_(None))
        async with self._sessions() as session:
            entities = (
                await session.execute(
                    select(TsEntity).where(TsEntity.source == SOURCE, TsEntity.id.in_(linked))
                )
            ).scalars()
            counts: Counter[str] = Counter()
            for entity in entities:
                if entity.state == "gone":
                    counts["gone"] += 1
                elif entity.collected_through and entity.collected_through >= target:
                    counts["received"] += 1
                    counts["suspect"] += entity.state == "suspect"
                elif entity.state == "error":
                    counts["error"] += 1
                elif (entity.next_refresh_at and entity.next_refresh_at > now) or (
                    entity.collected_through and now.time() < COLLECT_AT
                ):
                    counts["not_loaded"] += 1
                else:
                    counts["pending"] += 1
            received = counts.pop("received", 0)
            expected = received + sum(counts[k] for k in ("error", "not_loaded", "pending", "gone"))
            run: TsRun = await get_run(session, SOURCE, "collect", target, now)
            if counts["pending"] and not error:
                status = "running"
            elif received == expected:
                status = "ok"
            elif received or not (counts["error"] or error):
                status = "partial"
            else:
                status = "failed"
            finish_run(run, now, status, expected, received, dict(counts), error)
            if status == "running":
                run.finished_at = None
            await session.commit()
