"""Load stored facts and write the bilingual digest. The API never calls this."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.digest import (
    DIGEST_HEADLINE_LIMIT,
    ComposedDigest,
    DigestFacts,
    DigestHeadlineFact,
    DigestIndexFact,
    DigestPriceFact,
    DigestTitleFact,
    FactualDigestComposer,
)
from mvs_index.analysis.index import daily_return
from mvs_index.analysis.telegram import digest_session_or_today
from mvs_index.db.models import (
    DailyPrice,
    Digest,
    IndexValue,
    IndexVersion,
    MentionTrend,
    NewsItem,
    Ticker,
    TickerFact,
    Title,
)


class DigestFactLoader:
    """Reads stored prices, index, headlines, and title trends. Writes nothing."""

    async def load(self, session: AsyncSession) -> DigestFacts:
        prices = await self._prices(session)
        index = await self._index(session)
        headlines = await self._headlines(session)
        titles = await self._titles(session)
        session_dates = [price.session_date for price in prices]
        if index is not None:
            session_dates.append(index.session_date)
        session_date = max(session_dates) if session_dates else None
        currency = _digest_currency(index, prices)
        return DigestFacts(
            session_date=session_date,
            currency=currency,
            prices=tuple(prices),
            index=index,
            headlines=tuple(headlines),
            titles=tuple(titles),
        )

    async def _prices(self, session: AsyncSession) -> list[DigestPriceFact]:
        tickers = (await session.execute(select(Ticker).order_by(Ticker.symbol))).scalars().all()
        facts: list[DigestPriceFact] = []
        for ticker in tickers:
            price = await session.scalar(
                select(DailyPrice)
                .where(DailyPrice.ticker_id == ticker.id)
                .order_by(DailyPrice.session_date.desc())
                .limit(1)
            )
            if price is None:
                continue
            stored_fact = await session.scalar(
                select(TickerFact).where(
                    TickerFact.ticker_id == ticker.id,
                    TickerFact.session_date == price.session_date,
                )
            )
            facts.append(
                DigestPriceFact(
                    symbol=ticker.symbol,
                    name_en=ticker.name_en,
                    name_uk=ticker.name_uk,
                    currency=ticker.currency,
                    session_date=price.session_date,
                    close=price.close,
                    stale=price.stale,
                    day_change=None if stored_fact is None else stored_fact.day_change,
                )
            )
        return facts

    async def _index(self, session: AsyncSession) -> DigestIndexFact | None:
        version = await session.scalar(select(IndexVersion).order_by(IndexVersion.valid_from.desc()))
        if version is None:
            return None
        rows = (
            await session.execute(
                select(IndexValue)
                .where(IndexValue.version_id == version.id)
                .order_by(IndexValue.session_date.desc())
                .limit(2)
            )
        ).scalars().all()
        if not rows:
            return None
        latest = rows[0]
        day_change = None
        if len(rows) == 2:
            try:
                day_change = daily_return(rows[1].value, latest.value)
            except ValueError:
                day_change = None
        return DigestIndexFact(
            session_date=latest.session_date,
            value=latest.value,
            currency=version.base_currency,
            stale=latest.stale,
            day_change=day_change,
        )

    async def _headlines(self, session: AsyncSession) -> list[DigestHeadlineFact]:
        rows = (
            await session.execute(
                select(NewsItem, Ticker.symbol)
                .join(Ticker, Ticker.id == NewsItem.ticker_id)
                .order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
                .limit(DIGEST_HEADLINE_LIMIT)
            )
        ).all()
        return [
            DigestHeadlineFact(symbol=symbol, headline=item.headline, source=item.source)
            for item, symbol in rows
        ]

    async def _titles(self, session: AsyncSession) -> list[DigestTitleFact]:
        latest = await session.scalar(
            select(MentionTrend.as_of_date)
            .where(MentionTrend.subject_kind == "title")
            .order_by(MentionTrend.as_of_date.desc())
            .limit(1)
        )
        if latest is None:
            return []
        rows = (
            await session.execute(
                select(MentionTrend, Title, Ticker.symbol)
                .join(Title, Title.id == MentionTrend.title_id)
                .outerjoin(Ticker, Ticker.id == MentionTrend.ticker_id)
                .where(
                    MentionTrend.subject_kind == "title",
                    MentionTrend.as_of_date == latest,
                )
                .order_by(Title.name_en, MentionTrend.source)
            )
        ).all()
        return [
            DigestTitleFact(
                name_en=title.name_en,
                name_uk=title.name_uk,
                symbol=symbol,
                source=trend.source,
                mention_change=trend.mention_change,
                price_change=trend.price_change,
                history_status=trend.history_status,
            )
            for trend, title, symbol in rows
        ]


class DigestStore:
    """Upserts one digest row per session date and language."""

    async def save(self, session: AsyncSession, composed: ComposedDigest) -> None:
        stored_date = digest_session_or_today(composed.session_date, datetime.now(UTC).date())
        await self._upsert(session, stored_date, "en", composed.body_en, composed)
        await self._upsert(session, stored_date, "uk", composed.body_uk, composed)

    async def _upsert(
        self,
        session: AsyncSession,
        session_date: date,
        language: str,
        body: str,
        composed: ComposedDigest,
    ) -> None:
        statement = insert(Digest).values(
            session_date=session_date,
            language=language,
            body=body,
            status=composed.status,
            stale=composed.stale,
            currency=composed.currency,
        )
        statement = statement.on_conflict_do_update(
            constraint="digests_session_date_language_key",
            set_={
                "body": statement.excluded.body,
                "status": statement.excluded.status,
                "stale": statement.excluded.stale,
                "currency": statement.excluded.currency,
            },
        )
        await session.execute(statement)


class DigestJob:
    """Computes the stored digest after collection and analysis. Does not call OpenAI."""

    def __init__(
        self,
        loader: DigestFactLoader | None = None,
        composer: FactualDigestComposer | None = None,
        store: DigestStore | None = None,
    ) -> None:
        self._loader = loader or DigestFactLoader()
        self._composer = composer or FactualDigestComposer()
        self._store = store or DigestStore()

    async def run(self, session: AsyncSession) -> str:
        facts = await self._loader.load(session)
        composed = self._composer.compose(facts)
        await self._store.save(session, composed)
        await session.commit()
        return f"digest:{composed.status}"


def _digest_currency(
    index: DigestIndexFact | None,
    prices: list[DigestPriceFact],
) -> str | None:
    if index is not None:
        return index.currency
    currencies = {price.currency for price in prices}
    if len(currencies) == 1:
        return next(iter(currencies))
    return None
