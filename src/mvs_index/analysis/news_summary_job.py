"""Worker job that stores one bilingual summary per permitted article."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.anime_news import latest_anime_news_payloads
from mvs_index.analysis.news_summarizer import (
    MAX_SUMMARY_WORDS,
    PROMPT_VERSION,
    NewsSummarizer,
    SummaryInput,
    SummaryRequest,
    SummaryResponse,
)
from mvs_index.analysis.news_summary_read import ann_payloads_allowed
from mvs_index.collection.anime_news_dedup import NewsDeduplicator, canonical_news_url
from mvs_index.collection.anime_news_sources import ANN
from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.news_summary_policy import (
    ann_original_content_valid,
    summary_source_allowed,
)
from mvs_index.collection.news_summary_queue import SUMMARY_LOCK
from mvs_index.db.models import AnimeNewsItem, NewsSummary, NewsSummaryUsage

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=5)
REQUEST_TIMEOUT_SECONDS = 30
MAX_ARTICLE_AGE = timedelta(days=7)


@dataclass(frozen=True)
class SummaryLimits:
    daily_budget_nano: int = 100_000_000
    daily_requests: int = 100
    max_attempts: int = 3
    batch_size: int = 5


@dataclass(frozen=True)
class _Claim:
    summary_id: int
    usage_id: int
    request: SummaryRequest


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


async def _lock(session: AsyncSession) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SUMMARY_LOCK})


class NewsSummaryJob:
    def __init__(
        self,
        summarizer: NewsSummarizer | None,
        limits: SummaryLimits | None = None,
        *,
        clock: Clock | None = None,
        ann_original_content: str = "",
    ) -> None:
        self._summarizer = summarizer
        self._limits = limits or SummaryLimits()
        self._clock = clock or SystemClock()
        self._ann_original_content = ann_original_content

    async def run(self, session: AsyncSession) -> int:
        if self._summarizer is None:
            return 0
        if self._limits.daily_budget_nano <= 0 or self._limits.daily_requests <= 0:
            return 0
        completed = 0
        for _ in range(self._limits.batch_size):
            claim = await self._claim(session)
            if claim is None:
                break
            request_failed = False
            try:
                async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
                    response = await self._summarizer.generate(claim.request)
            except Exception as exc:  # noqa: BLE001 - record failure without exposing secrets
                request_failed = True
                response = SummaryResponse(
                    usage=None,
                    summary=None,
                    error=f"request_failed:{type(exc).__name__}"[:120],
                )
            if await self._finish(session, claim, response):
                completed += 1
            else:
                logger.warning(
                    "news summary failed summary_id=%s error=%s",
                    claim.summary_id,
                    response.error or "permission_changed",
                )
            if request_failed:
                # Avoid consuming attempts for more articles during a provider outage.
                break
        return completed

    async def _claim(self, session: AsyncSession) -> _Claim | None:
        summarizer = self._summarizer
        if summarizer is None:
            return None
        await _lock(session)
        now = _utc(self._clock.now())
        today = now.date()

        usage = (
            await session.execute(
                select(
                    func.coalesce(func.sum(NewsSummaryUsage.charged_cost_nano), 0),
                    func.count(NewsSummaryUsage.id),
                ).where(
                    or_(
                        NewsSummaryUsage.budget_day == today,
                        NewsSummaryUsage.finished_day == today,
                        (
                            NewsSummaryUsage.finished_at.is_(None)
                            & (NewsSummaryUsage.started_at >= now - LEASE)
                        ),
                    )
                )
            )
        ).one()
        spent, requests = int(usage[0]), int(usage[1])
        if spent >= self._limits.daily_budget_nano or requests >= self._limits.daily_requests:
            await session.commit()
            return None

        candidates = (
            await session.execute(
                select(NewsSummary, AnimeNewsItem)
                .join(AnimeNewsItem, AnimeNewsItem.id == NewsSummary.article_id)
                .where(
                    NewsSummary.status.in_(("pending", "processing")),
                    or_(
                        NewsSummary.source_text.is_not(None),
                        NewsSummary.status == "processing",
                    ),
                    AnimeNewsItem.published_at >= now - MAX_ARTICLE_AGE,
                    or_(
                        NewsSummary.next_attempt_at.is_(None),
                        NewsSummary.next_attempt_at <= now,
                    ),
                )
                .order_by(AnimeNewsItem.published_at.desc(), AnimeNewsItem.id.desc())
                .execution_options(populate_existing=True)
            )
        ).all()
        if not candidates:
            await session.commit()
            return None

        visible = await self._visible_articles(session)
        # The API deduplicates only its recent window, so it can display a legacy duplicate
        # whose earlier copy falls outside that window.
        displayed_items = await latest_anime_news_payloads(
            session, ann_original_content=self._ann_original_content
        )
        displayed_urls = {str(item["url"]) for item in displayed_items}
        ann_items = displayed_items
        for summary, article in candidates:
            if summary.attempts >= self._limits.max_attempts:
                summary.status = "failed"
                summary.source_text = None
                summary.next_attempt_at = None
                summary.last_error = summary.last_error or "attempts_exhausted"
                continue
            if not summary.source_text:
                # An interrupted request lost its text when the publisher's license changed.
                summary.status = "pending"
                summary.next_attempt_at = None
                continue
            if (
                article.id not in visible and article.url not in displayed_urls
            ) or summary.source != article.source:
                continue
            if summary.canonical_url != canonical_news_url(article.url):
                continue
            if not summary_source_allowed(
                article.source,
                article.url,
                summary.license,
                ann_original_content=self._ann_original_content,
            ):
                continue
            if article.source == ANN.name:
                if not ann_original_content_valid(self._ann_original_content):
                    continue
                if not self._ann_can_generate(ann_items, article):
                    continue

            request = summarizer.prepare(
                SummaryInput(
                    headline=article.headline,
                    text=summary.source_text or "",
                    source=article.source,
                )
            )
            if spent + request.max_cost_nano > self._limits.daily_budget_nano:
                continue

            summary.attempts += 1
            summary.status = "processing"
            summary.next_attempt_at = now + LEASE
            ledger = NewsSummaryUsage(
                canonical_url=summary.canonical_url,
                attempt=summary.attempts,
                model=summarizer.model,
                budget_day=today,
                started_at=now,
                reserved_cost_nano=request.max_cost_nano,
                charged_cost_nano=request.max_cost_nano,
                status="reserved",
            )
            session.add(ledger)
            await session.flush()
            claim = _Claim(summary.id, ledger.id, request)
            await session.commit()
            return claim

        await session.commit()
        return None

    def _ann_can_generate(self, items: list[dict[str, object]], article: AnimeNewsItem) -> bool:
        if not any(item["url"] == article.url for item in items):
            return False
        projected = [dict(item) for item in items]
        for item in projected:
            if item["url"] == article.url:
                reserved = " ".join(["word"] * MAX_SUMMARY_WORDS)
                item["summary"] = {"uk": reserved, "en": reserved}
        return ann_payloads_allowed(projected, self._ann_original_content)

    async def _visible_articles(self, session: AsyncSession) -> set[int]:
        rows = (await session.execute(select(AnimeNewsItem).order_by(AnimeNewsItem.id))).scalars()
        deduplicator = NewsDeduplicator()
        visible: set[int] = set()
        for row in rows:
            if not deduplicator.contains(row):
                deduplicator.add(row)
                visible.add(row.id)
        return visible

    async def _finish(
        self, session: AsyncSession, claim: _Claim, response: SummaryResponse
    ) -> bool:
        summarizer = self._summarizer
        assert summarizer is not None
        await _lock(session)
        now = _utc(self._clock.now())
        ledger = await session.get(NewsSummaryUsage, claim.usage_id, populate_existing=True)
        summary = await session.get(NewsSummary, claim.summary_id, populate_existing=True)
        if ledger is None:
            await session.rollback()
            raise RuntimeError("news summary usage record is missing")

        ledger.finished_at = now
        ledger.finished_day = now.date()
        if response.usage is not None:
            ledger.input_tokens = response.usage.input_tokens
            ledger.output_tokens = response.usage.output_tokens
            ledger.charged_cost_nano = summarizer.prices.cost(
                response.usage.input_tokens, response.usage.output_tokens
            )

        error = response.error
        if summary is not None:
            article = await session.get(AnimeNewsItem, summary.article_id, populate_existing=True)
            if (
                article is None
                or not summary.source_text
                or summary.source != article.source
                or not summary_source_allowed(
                    article.source,
                    article.url,
                    summary.license,
                    ann_original_content=self._ann_original_content,
                )
            ):
                error = "permission_changed"
        else:
            error = "article_deleted"

        success = response.summary is not None and error is None
        ledger.status = "completed" if success else "failed"
        ledger.error = None if success else (error or "invalid_summary")

        if (
            summary is not None
            and summary.status == "processing"
            and summary.attempts == ledger.attempt
        ):
            if success and response.summary is not None:
                summary.summary_uk = response.summary.uk
                summary.summary_en = response.summary.en
                summary.status = "completed"
                summary.source_text = None
                summary.next_attempt_at = None
                summary.model = summarizer.model
                summary.prompt_version = PROMPT_VERSION
                summary.generated_at = now
                summary.last_error = None
            else:
                summary.last_error = ledger.error
                if summary.attempts >= self._limits.max_attempts:
                    summary.status = "failed"
                    summary.source_text = None
                    summary.next_attempt_at = None
                else:
                    summary.status = "pending"
                    delay = timedelta(minutes=5 * (3 ** (summary.attempts - 1)))
                    summary.next_attempt_at = now + delay
        await session.commit()
        return success
