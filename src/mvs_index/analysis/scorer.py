from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.http import SentimentRequestError
from mvs_index.analysis.sentiment import HeadlineSentiment, SentimentPayloadError, SentimentProvider
from mvs_index.db.models import NewsItem, Ticker

DEFAULT_HEADLINE_LIMIT = 40


class HeadlineSentimentScorer:
    """Scores stored headlines that do not yet have a sentiment value."""

    def __init__(
        self,
        provider: SentimentProvider,
        headline_limit: int = DEFAULT_HEADLINE_LIMIT,
    ) -> None:
        self._provider = provider
        self._headline_limit = headline_limit

    async def score_unscored(self, session: AsyncSession) -> str:
        if not self._provider.enabled:
            return "sentiment:skipped"
        rows = await self._unscored(session)
        stored = 0
        failed = 0
        for item, symbol in rows:
            try:
                sentiment = await self._provider.score(item.headline, symbol)
            except (SentimentPayloadError, SentimentRequestError):
                failed += 1
                continue
            if self._store(item, sentiment):
                stored += 1
                await session.commit()
            else:
                failed += 1
        return f"sentiment:{stored}:failed:{failed}"

    async def _unscored(self, session: AsyncSession) -> list[tuple[NewsItem, str]]:
        result = await session.execute(
            select(NewsItem, Ticker.symbol)
            .join(Ticker, Ticker.id == NewsItem.ticker_id)
            .where(NewsItem.sentiment_score.is_(None))
            .order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
            .limit(self._headline_limit)
        )
        return [(item, symbol) for item, symbol in result.all()]

    def _store(self, item: NewsItem, sentiment: HeadlineSentiment) -> bool:
        if item.sentiment_score is not None:
            return False
        item.sentiment_score = Decimal(sentiment.score)
        item.sentiment_reason = sentiment.reason
        item.sentiment_model = self._provider.model
        item.sentiment_prompt_version = self._provider.prompt_version
        item.sentiment_scored_at = datetime.now(UTC)
        return True
