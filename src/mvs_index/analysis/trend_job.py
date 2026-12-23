from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.mention_trends import MentionPoint, compute_mention_trend, sum_series
from mvs_index.db.models import DailyPrice, MentionSnapshot, MentionTrend, Title, TitleTicker


class TrendJob:
    """Stores which titles and tickers gained mentions, and the price on those days."""

    async def run(self, session: AsyncSession) -> str:
        await session.execute(delete(MentionTrend))
        snapshots = (
            await session.execute(
                select(MentionSnapshot, Title)
                .join(Title, Title.id == MentionSnapshot.title_id)
                .order_by(MentionSnapshot.snapshot_date)
            )
        ).all()
        mappings = (await session.execute(select(TitleTicker))).scalars().all()
        titles_for_ticker: dict[int, list[int]] = defaultdict(list)
        ticker_for_title: dict[int, int] = {}
        for mapping in mappings:
            titles_for_ticker[mapping.ticker_id].append(mapping.title_id)
            ticker_for_title.setdefault(mapping.title_id, mapping.ticker_id)

        by_title_source: dict[tuple[int, str], list[MentionPoint]] = defaultdict(list)
        title_by_id: dict[int, Title] = {}
        for snapshot, title in snapshots:
            title_by_id[title.id] = title
            by_title_source[(title.id, snapshot.source)].append(
                MentionPoint(snapshot.snapshot_date, snapshot.value)
            )

        stored = 0
        for (title_id, source), points in by_title_source.items():
            ticker_id = ticker_for_title.get(title_id)
            closes = await self._closes(session, ticker_id) if ticker_id is not None else None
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
            closes = await self._closes(session, ticker_id)
            for source in sorted(sources):
                series = [
                    by_title_source[(title_id, source)]
                    for title_id in title_ids
                    if (title_id, source) in by_title_source
                ]
                trend = compute_mention_trend(sum_series(series), closes)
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
        return f"trends:{stored}"

    async def _closes(self, session: AsyncSession, ticker_id: int) -> dict:
        rows = (
            await session.execute(
                select(DailyPrice.session_date, DailyPrice.close).where(
                    DailyPrice.ticker_id == ticker_id
                )
            )
        ).all()
        return {row.session_date: Decimal(row.close) for row in rows}
