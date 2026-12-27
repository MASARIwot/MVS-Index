from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.news_summary_read import attach_news_summaries
from mvs_index.collection.anime_news_dedup import NewsDeduplicator
from mvs_index.collection.anime_news_sources import anime_news_metadata
from mvs_index.db.models import AnimeNewsItem

DEFAULT_HEADLINE_LIMIT = 50
RESERVED_PER_SOURCE = 10


async def latest_anime_news_payloads(
    session: AsyncSession,
    limit: int = DEFAULT_HEADLINE_LIMIT,
    *,
    ann_original_content: str = "",
) -> list[dict[str, object]]:
    if limit <= 0:
        return []
    ranked = select(
        AnimeNewsItem.id,
        func.row_number()
        .over(
            partition_by=AnimeNewsItem.source,
            order_by=(AnimeNewsItem.published_at.desc(), AnimeNewsItem.id.desc()),
        )
        .label("source_rank"),
    ).subquery()
    window = limit
    while True:
        rows = list(
            (
                await session.execute(
                    select(AnimeNewsItem)
                    .join(ranked, ranked.c.id == AnimeNewsItem.id)
                    .where(ranked.c.source_rank <= window)
                    .order_by(AnimeNewsItem.id)
                )
            ).scalars()
        )

        # Existing rows may predate cross-source deduplication. Keep the first stored article.
        deduplicator = NewsDeduplicator()
        unique: list[AnimeNewsItem] = []
        fetched_counts: dict[str, int] = defaultdict(int)
        unique_counts: dict[str, int] = defaultdict(int)
        for row in rows:
            fetched_counts[row.source] += 1
            if not deduplicator.contains(row):
                deduplicator.add(row)
                unique.append(row)
                unique_counts[row.source] += 1

        # Load older rows when duplicates leave a source with too few unique articles.
        if not any(
            count == window and unique_counts[source] < limit
            for source, count in fetched_counts.items()
        ):
            break
        window *= 2
    unique.sort(key=lambda item: (item.published_at, item.id), reverse=True)

    by_source: dict[str, list[AnimeNewsItem]] = defaultdict(list)
    for item in unique:
        by_source[item.source].append(item)

    selected: set[int] = set()
    reserve = min(RESERVED_PER_SOURCE, max(1, limit // max(1, len(by_source))))
    for position in range(reserve):
        for source_items in by_source.values():
            if position < len(source_items) and len(selected) < limit:
                selected.add(source_items[position].id)
    for item in unique:
        if len(selected) >= limit:
            break
        selected.add(item.id)

    payloads: list[dict[str, object]] = [
        {
            "headline": item.headline,
            "url": item.url,
            "source": item.source,
            "published_at": item.published_at.isoformat(),
            "image_url": item.image_url,
            **anime_news_metadata(item.source, item.url),
        }
        for item in unique
        if item.id in selected
    ]
    return await attach_news_summaries(session, payloads, ann_original_content=ann_original_content)
