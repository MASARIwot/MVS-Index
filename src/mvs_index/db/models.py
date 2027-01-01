from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Ticker(Base):
    __tablename__ = "tickers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False)
    name_uk: Mapped[str] = mapped_column(String(200), nullable=False)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Title(Base):
    __tablename__ = "titles"
    __table_args__ = (UniqueConstraint("kind", "external_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False)
    name_uk: Mapped[str] = mapped_column(String(200), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(64))
    poster_path: Mapped[str | None] = mapped_column(Text)


class Studio(Base):
    __tablename__ = "studios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False)
    name_uk: Mapped[str] = mapped_column(String(200), nullable=False)


class TitleTicker(Base):
    __tablename__ = "title_tickers"
    __table_args__ = (UniqueConstraint("title_id", "ticker_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title_id: Mapped[int] = mapped_column(ForeignKey("titles.id"), nullable=False)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id"), nullable=False)


class StudioTicker(Base):
    __tablename__ = "studio_tickers"
    __table_args__ = (UniqueConstraint("studio_id", "ticker_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    studio_id: Mapped[int] = mapped_column(ForeignKey("studios.id"), nullable=False)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id"), nullable=False)


class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('premiere', 'season_finale', 'studio_announcement', 'game_release')",
            name="calendar_events_kind",
        ),
        UniqueConstraint("source", "external_id", name="calendar_events_source_external_id_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title_id: Mapped[int | None] = mapped_column(ForeignKey("titles.id"))
    ticker_id: Mapped[int | None] = mapped_column(ForeignKey("tickers.id"))
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    label_en: Mapped[str] = mapped_column(String(300), nullable=False)
    label_uk: Mapped[str] = mapped_column(String(300), nullable=False)
    source: Mapped[str | None] = mapped_column(String(32))
    external_id: Mapped[str | None] = mapped_column(String(64))


class EpisodeAiring(Base):
    __tablename__ = "episode_airings"
    __table_args__ = (CheckConstraint("episode >= 0", name="episode_airings_episode_nonnegative"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    anilist_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False)
    title_id: Mapped[int | None] = mapped_column(ForeignKey("titles.id", ondelete="SET NULL"))
    label_en: Mapped[str] = mapped_column(String(300), nullable=False)
    label_uk: Mapped[str] = mapped_column(String(300), nullable=False)
    episode: Mapped[int] = mapped_column(Integer, nullable=False)
    airing_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DailyPrice(Base):
    __tablename__ = "daily_prices"
    __table_args__ = (UniqueConstraint("ticker_id", "session_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id"), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    open: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    high: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    low: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    close: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class FxRate(Base):
    __tablename__ = "fx_rates"
    __table_args__ = (UniqueConstraint("base", "quote", "rate_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    base: Mapped[str] = mapped_column(String(8), nullable=False)
    quote: Mapped[str] = mapped_column(String(8), nullable=False)
    rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    stale_from: Mapped[date | None] = mapped_column(Date)


class NewsItem(Base):
    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("url", "ticker_id"),
        CheckConstraint(
            "sentiment_score IS NULL OR (sentiment_score >= -1 AND sentiment_score <= 1)",
            name="news_items_sentiment_score_range",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id"), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    headline: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sentiment_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    sentiment_reason: Mapped[str | None] = mapped_column(Text)
    sentiment_model: Mapped[str | None] = mapped_column(String(64))
    sentiment_prompt_version: Mapped[str | None] = mapped_column(String(32))
    sentiment_scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AnimeNewsItem(Base):
    __tablename__ = "anime_news_items"
    __table_args__ = (UniqueConstraint("url", name="anime_news_items_url_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    headline: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    image_url: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class MelodicVoiceStory(Base):
    __tablename__ = "melodic_voice_stories"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'published')",
            name="melodic_voice_stories_status",
        ),
        CheckConstraint(
            "status <> 'published' OR published_at IS NOT NULL",
            name="melodic_voice_stories_published_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SentimentScore(Base):
    __tablename__ = "sentiment_scores"
    __table_args__ = (UniqueConstraint("ticker_id", "session_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id"), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    headline_count: Mapped[int] = mapped_column(Integer, nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)


class MentionSnapshot(Base):
    __tablename__ = "mention_snapshots"
    __table_args__ = (UniqueConstraint("title_id", "snapshot_date", "source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title_id: Mapped[int] = mapped_column(ForeignKey("titles.id"), nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IndexVersion(Base):
    __tablename__ = "index_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    base_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    base_value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    constituents: Mapped[list["IndexConstituent"]] = relationship(back_populates="version")


class IndexConstituent(Base):
    __tablename__ = "index_constituents"
    __table_args__ = (UniqueConstraint("version_id", "ticker_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("index_versions.id"), nullable=False)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id"), nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    version: Mapped[IndexVersion] = relationship(back_populates="constituents")


class IndexValue(Base):
    __tablename__ = "index_values"
    __table_args__ = (UniqueConstraint("version_id", "session_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("index_versions.id"), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class TickerFact(Base):
    __tablename__ = "ticker_facts"
    __table_args__ = (UniqueConstraint("ticker_id", "session_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    day_change: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    period_change: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    period_sessions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    news_sentiment: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    news_headline_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    vs_index: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))


class MentionTrend(Base):
    __tablename__ = "mention_trends"
    __table_args__ = (
        UniqueConstraint(
            "subject_kind",
            "title_id",
            "ticker_id",
            "source",
            "as_of_date",
            name="mention_trends_subject_source_date_key",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    title_id: Mapped[int | None] = mapped_column(ForeignKey("titles.id", ondelete="CASCADE"))
    ticker_id: Mapped[int | None] = mapped_column(ForeignKey("tickers.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    previous_date: Mapped[date | None] = mapped_column(Date)
    previous_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    current_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    mention_change: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    price_change: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    history_status: Mapped[str] = mapped_column(String(16), nullable=False)


class DemoTrendCall(Base):
    __tablename__ = "demo_trend_calls"
    __table_args__ = (
        UniqueConstraint("ticker_id", "session_date"),
        CheckConstraint(
            "direction IN ('up', 'flat', 'down')",
            name="demo_trend_calls_direction",
        ),
        CheckConstraint(
            "mode IN ('full', 'price_only', 'insufficient')",
            name="demo_trend_calls_mode",
        ),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('up', 'flat', 'down')",
            name="demo_trend_calls_outcome",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False)
    inputs_json: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    horizon_end: Mapped[date] = mapped_column(Date, nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(16))
    outcome_return: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))


class Digest(Base):
    __tablename__ = "digests"
    __table_args__ = (
        UniqueConstraint("session_date", "language"),
        CheckConstraint(
            "status IN ('ready', 'unavailable')",
            name="digests_status",
        ),
        CheckConstraint(
            "language IN ('en', 'uk')",
            name="digests_language",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready")
    stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    currency: Mapped[str | None] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SiteText(Base):
    __tablename__ = "site_texts"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_en: Mapped[str] = mapped_column(Text, nullable=False)
    value_uk: Mapped[str] = mapped_column(Text, nullable=False)


class CollectionSetting(Base):
    __tablename__ = "collection_settings"

    exchange: Mapped[str] = mapped_column(String(16), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    run_at_local: Mapped[str] = mapped_column(String(8), nullable=False)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detail: Mapped[str | None] = mapped_column(Text)


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)


class ServiceStatus(Base):
    __tablename__ = "service_status"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)


class TitleDetails(Base):
    """Descriptive AniList metadata, stored separately from popularity and trending."""

    __tablename__ = "title_details"

    title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), primary_key=True
    )
    anilist_id: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    average_score: Mapped[int | None] = mapped_column(Integer)
    genres: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    studios: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    other_studios: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    relations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    format: Mapped[str | None] = mapped_column(String(16))
    season: Mapped[str | None] = mapped_column(String(16))
    season_year: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(String(16))
    episodes: Mapped[int | None] = mapped_column(Integer)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_refresh_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    collected_fields: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    backfill_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AniListStudioTicker(Base):
    """An admin-confirmed link from an AniList studio ID to a tracked ticker."""

    __tablename__ = "anilist_studio_tickers"
    __table_args__ = (
        UniqueConstraint("anilist_studio_id", "ticker_id"),
        CheckConstraint("anilist_studio_id > 0", name="anilist_studio_tickers_studio_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    anilist_studio_id: Mapped[int] = mapped_column(Integer, nullable=False)
    studio_name: Mapped[str] = mapped_column(String(200), nullable=False)
    ticker_id: Mapped[int] = mapped_column(
        ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class NewsSummary(Base):
    """One bilingual summary and its generation state for a canonical article URL."""

    __tablename__ = "news_summaries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="news_summaries_status",
        ),
        CheckConstraint("attempts >= 0", name="news_summaries_attempts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("anime_news_items.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    license: Mapped[str | None] = mapped_column(String(32))
    source_text: Mapped[str | None] = mapped_column(Text)
    summary_uk: Mapped[str | None] = mapped_column(Text)
    summary_en: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(120))


class NewsSummaryUsage(Base):
    """Persistent ledger of every model request, retained if an article is deleted."""

    __tablename__ = "news_summary_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    budget_day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    finished_day: Mapped[date | None] = mapped_column(Date, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    reserved_cost_nano: Mapped[int] = mapped_column(BigInteger, nullable=False)
    charged_cost_nano: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(String(120))
