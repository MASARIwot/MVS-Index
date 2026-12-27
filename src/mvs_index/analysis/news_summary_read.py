"""Read stored summaries without calling a model."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anime_news_dedup import canonical_news_url
from mvs_index.collection.anime_news_sources import ANN
from mvs_index.collection.news_summary_policy import (
    ann_section_allowed,
    summary_source_allowed,
)
from mvs_index.db.models import NewsSummary


def ann_payloads_allowed(items: Sequence[dict[str, object]], original_content: str) -> bool:
    articles: list[tuple[str, str]] = []
    for item in items:
        content = str(item.get("headline") or "")
        summary = item.get("summary")
        if isinstance(summary, dict):
            # Use the longer language version for ANN and the displayed Ukrainian version otherwise.
            uk = str(summary.get("uk") or "")
            en = str(summary.get("en") or "")
            if item.get("source") == ANN.name:
                content += " " + max((uk, en), key=lambda value: len(value.split()))
            else:
                content += " " + uk
        articles.append((str(item.get("source") or ""), content))
    return ann_section_allowed(articles, original_content)


async def attach_news_summaries(
    session: AsyncSession,
    items: list[dict[str, object]],
    *,
    ann_original_content: str = "",
) -> list[dict[str, object]]:
    for item in items:
        item["summary"] = None
    if not items:
        return items
    keys = {canonical_news_url(str(item["url"])) for item in items}
    rows = (
        await session.execute(
            select(NewsSummary).where(
                NewsSummary.canonical_url.in_(keys),
                NewsSummary.status == "completed",
            )
        )
    ).scalars()
    by_url = {row.canonical_url: row for row in rows}
    for item in items:
        row = by_url.get(canonical_news_url(str(item["url"])))
        if row is None or not row.summary_uk or not row.summary_en:
            continue
        source = str(item["source"])
        if row.source != source or not summary_source_allowed(
            source,
            str(item["url"]),
            row.license,
            ann_original_content=ann_original_content,
        ):
            continue
        item["summary"] = {
            "uk": row.summary_uk,
            "en": row.summary_en,
            "ai_generated": True,
            "generated_at": row.generated_at.isoformat() if row.generated_at else None,
        }
    has_ann = any(item["source"] == ANN.name and item["summary"] for item in items)
    if has_ann and not ann_payloads_allowed(items, ann_original_content):
        for item in items:
            if item["source"] == ANN.name:
                item["summary"] = None
    return items
