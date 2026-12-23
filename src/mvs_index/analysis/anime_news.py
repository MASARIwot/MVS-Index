from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import AnimeNewsItem

DEFAULT_HEADLINE_LIMIT = 50


async def latest_anime_news_payloads(
    session: AsyncSession,
    limit: int = DEFAULT_HEADLINE_LIMIT,
) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(AnimeNewsItem)
            .order_by(AnimeNewsItem.published_at.desc(), AnimeNewsItem.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "headline": item.headline,
            "url": item.url,
            "source": item.source,
            "published_at": item.published_at.isoformat(),
            "image_url": item.image_url,
        }
        for item in rows
    ]
