from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mention_trends import MentionPoint, compute_mention_trend, sum_series
from mvs_index.db.models import DailyPrice, MentionSnapshot, MentionTrend, TitleTicker


class TrendJob:
    """Stores which titles and tickers gained mentions, and the price on those days."""

    def __init__(self) -> None:
        self._seen: tuple | None = None
        self._stored = 0

    async def _fingerprint(self, session: AsyncSession) -> tuple:
        s = MentionSnapshot
        snapshots = (
            await session.execute(
                select(func.count(), func.max(s.id), func.max(s.collected_at), func.sum(s.value))
            )
        ).one()
        other = await session.scalar(
            text(
                """SELECT md5(concat(
                (SELECT string_agg(title_id || ':' || ticker_id, ',' ORDER BY id) FROM title_tickers),
                '|',
                (SELECT string_agg(ticker_id || ':' || session_date || ':' || close, ',' ORDER BY id)
                 FROM daily_prices WHERE ticker_id IN (SELECT ticker_id FROM title_tickers)),
                '|', (SELECT count(*) || ':' || coalesce(max(id), 0) FROM mention_trends)))"""
            )
        )
        return (*snapshots, other)

    async def run(self, session: AsyncSession) -> str:
        seen = await self._fingerprint(session)
        if seen == self._seen:
            return f"trends:{self._stored}"
        await session.execute(delete(MentionTrend))
        s = MentionSnapshot
        ranked = select(
            s.title_id,
            s.source,
            s.snapshot_date,
            s.value,
            func.row_number()
            .over(partition_by=(s.title_id, s.source), order_by=s.snapshot_date.desc())
            .label("position"),
        ).subquery()
        # The last two days of each series also cover the last two days of any ticker sum.
        snapshots = (await session.execute(select(ranked).where(ranked.c.position <= 2))).all()
        mappings = (await session.execute(select(TitleTicker))).scalars().all()
        titles_for_ticker: dict[int, list[int]] = defaultdict(list)
        ticker_for_title: dict[int, int] = {}
        for mapping in mappings:
            titles_for_ticker[mapping.ticker_id].append(mapping.title_id)
            ticker_for_title.setdefault(mapping.title_id, mapping.ticker_id)

        by_title_source: dict[tuple[int, str], list[MentionPoint]] = defaultdict(list)
        for snapshot in snapshots:
            by_title_source[(snapshot.title_id, snapshot.source)].append(
                MentionPoint(snapshot.snapshot_date, snapshot.value)
            )

        stored = 0
        for (title_id, source), points in by_title_source.items():
            ticker_id = ticker_for_title.get(title_id)
            closes = await self._closes(session, ticker_id, points) if ticker_id is not None else None
            trend = compute_mention_trend(points, closes)
            if trend is None:
                continue
            session.add(
                MentionTrend(
                    subject_kind="title",
                    title_id=title_id,
                    ticker_id=ticker_id,
                    source=source,
                    as_of_date=trend.as_of_date,
                    previous_date=trend.previous_date,
                    previous_value=trend.previous_value,
                    current_value=trend.current_value,
                    mention_change=trend.mention_change,
                    price_change=trend.price_change,
                    history_status=trend.history_status,
                )
            )
            stored += 1

        for ticker_id, title_ids in titles_for_ticker.items():
            sources = {
                source
                for title_id, source in by_title_source
                if title_id in title_ids
            }
            for source in sorted(sources):
                series = [
                    by_title_source[(title_id, source)]
                    for title_id in title_ids
                    if (title_id, source) in by_title_source
                ]
                total = sum_series(series)[-2:]
                closes = await self._closes(session, ticker_id, total)
                trend = compute_mention_trend(total, closes)
                if trend is None:
                    continue
                session.add(
                    MentionTrend(
                        subject_kind="ticker",
                        title_id=None,
                        ticker_id=ticker_id,
                        source=source,
                        as_of_date=trend.as_of_date,
                        previous_date=trend.previous_date,
                        previous_value=trend.previous_value,
                        current_value=trend.current_value,
                        mention_change=trend.mention_change,
                        price_change=trend.price_change,
                        history_status=trend.history_status,
                    )
                )
                stored += 1

        await session.commit()
        after = await self._fingerprint(session)
        self._seen, self._stored = (*seen[:-1], after[-1]), stored
        return f"trends:{stored}"

    async def _closes(self, session: AsyncSession, ticker_id: int, points) -> dict:
        if len(points) < 2:
            return {}
        closes = {}
        for point in points:
            row = (
                await session.execute(
                    select(DailyPrice.session_date, DailyPrice.close)
                    .where(
                        DailyPrice.ticker_id == ticker_id,
                        DailyPrice.session_date <= point.snapshot_date,
                    )
                    .order_by(DailyPrice.session_date.desc())
                    .limit(1)
                )
            ).first()
            if row is not None:
                closes[row.session_date] = Decimal(row.close)
        return closes
