from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anime_news_dedup import canonical_news_url
from mvs_index.collection.news_summary_policy import summary_source_allowed
from mvs_index.collection.ports import AnimeNewsHeadline
from mvs_index.db.models import AnimeNewsItem, NewsSummary

SUMMARY_LOCK = 68421018


async def queue_news_summary(
    session: AsyncSession, article: AnimeNewsItem, item: AnimeNewsHeadline
) -> None:
    """Queue licensed feed text once. Completed and exhausted articles stay unchanged."""
    if not item.summary_text or article.source != item.source:
        return
    # ANN text is collected only when enabled. Generation and display recheck all conditions.
    if not summary_source_allowed(
        article.source,
        article.url,
        item.summary_license,
        ann_collection_only=True,
    ):
        return
    statement = insert(NewsSummary).values(
        article_id=article.id,
        canonical_url=canonical_news_url(article.url),
        source=article.source,
        license=item.summary_license,
        source_text=item.summary_text,
        status="pending",
        attempts=0,
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[NewsSummary.canonical_url],
            set_={
                "source_text": statement.excluded.source_text,
                "license": statement.excluded.license,
            },
            where=(
                (NewsSummary.article_id == article.id)
                & (NewsSummary.status == "pending")
                & NewsSummary.source_text.is_(None)
                & NewsSummary.license.is_(None)
            ),
        )
    )
