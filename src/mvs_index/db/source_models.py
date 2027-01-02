"""Stored cross-provider identifiers and supplemental anime data."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mvs_index.db.models import Base


def title_key() -> Mapped[int]:
    return mapped_column(ForeignKey("titles.id", ondelete="CASCADE"), primary_key=True)


class TitleExternalId(Base):
    """One mapping source's identifier for a stable local title."""

    __tablename__ = "title_external_ids"

    title_id: Mapped[int] = title_key()
    mapping_source: Mapped[str] = mapped_column(String(32), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    anchor: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(128))
    candidates: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    extra: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TitleSourceRecord(Base):
    """Metadata from one provider. Each field records its own source and time."""

    __tablename__ = "title_source_records"

    title_id: Mapped[int] = title_key()
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    anchor: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    fields: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceEpisode(Base):
    __tablename__ = "source_episodes"
    __table_args__ = (UniqueConstraint("title_id", "source", "external_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    anchor: Mapped[str | None] = mapped_column(String(64))
    mapping_id: Mapped[str] = mapped_column(String(128), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    episode: Mapped[int] = mapped_column(Integer, nullable=False)
    airing_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    channel: Mapped[str | None] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(Text, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourcePopularity(Base):
    """Provider-specific popularity, kept apart from AniList series."""

    __tablename__ = "source_popularity"

    title_id: Mapped[int] = title_key()
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    anchor: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourcePoster(Base):
    __tablename__ = "source_posters"

    title_id: Mapped[int] = title_key()
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    anchor: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceCollection(Base):
    """Per-title refresh schedule for one supplemental collector."""

    __tablename__ = "source_collections"

    title_id: Mapped[int] = title_key()
    collector: Mapped[str] = mapped_column(String(32), primary_key=True)
    mapping_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    next_refresh_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SourceStatus(Base):
    """Independent cooldown and refresh state of one supplemental provider."""

    __tablename__ = "source_status"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(120))


class JapaneseSourceRecord(Base):
    """Japanese source data found for a local title, including items awaiting review."""

    __tablename__ = "japanese_source_records"
    __table_args__ = (
        CheckConstraint(
            "source IN ('madb', 'jawikipedia')",
            name="japanese_source_records_source",
        ),
        CheckConstraint(
            "(status = 'matched' AND title_id IS NOT NULL AND title_id = lookup_title_id"
            " AND external_id IS NOT NULL AND url IS NOT NULL)"
            " OR (status IN ('unmatched', 'ambiguous') AND title_id IS NULL)",
            name="japanese_source_records_mapping",
        ),
        Index("ix_japanese_source_records_source_external", "source", "external_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    lookup_title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), index=True
    )
    anchor: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(64))
    url: Mapped[str | None] = mapped_column(Text)
    titles: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    creators: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    publishers: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    description: Mapped[str | None] = mapped_column(Text)
    original: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MikaiRecord(Base):
    """Ukrainian localization imported from Mikai. Collector-owned; never holds admin edits."""

    __tablename__ = "mikai_records"

    title_id: Mapped[int] = title_key()
    anchor: Mapped[str | None] = mapped_column(String(64))
    mikai_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title_uk: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    releases: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    etag: Mapped[str | None] = mapped_column(Text)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MikaiStats(Base):
    """Daily Mikai popularity snapshot, kept apart from the popularity index inputs."""

    __tablename__ = "mikai_stats"

    title_id: Mapped[int] = title_key()
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    anchor: Mapped[str | None] = mapped_column(String(64))
    mikai_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    views: Mapped[int | None] = mapped_column(BigInteger)
    list_users: Mapped[int | None] = mapped_column(Integer)
    lists: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    mikai_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    mikai_votes: Mapped[int | None] = mapped_column(Integer)
    hikka_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    hikka_votes: Mapped[int | None] = mapped_column(Integer)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TitleLocalizationOverride(Base):
    """Admin-edited Ukrainian text. Collectors never write here; it outranks imported text."""

    __tablename__ = "title_localization_overrides"

    title_id: Mapped[int] = title_key()
    title_uk: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SourceClientRegistration(Base):
    """Records that MVS-Index has introduced itself to a provider."""

    __tablename__ = "source_client_registrations"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    client_name: Mapped[str] = mapped_column(String(120), nullable=False)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SourceFetchSchedule(Base):
    """Earliest next request to one rate-limited endpoint, kept across restarts."""

    __tablename__ = "source_fetch_schedules"

    source: Mapped[str] = mapped_column(
        ForeignKey("ts_sources.code", ondelete="CASCADE"), primary_key=True
    )
    endpoint: Mapped[str] = mapped_column(String(32), primary_key=True)
    next_allowed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disabled_reason: Mapped[str | None] = mapped_column(String(64))
    # Short fingerprint of the credential in use, so a new one lifts a stop.
    credential: Mapped[str | None] = mapped_column(String(16))
