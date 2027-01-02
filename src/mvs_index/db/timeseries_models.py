"""Shared daily time series for anime popularity sources."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mvs_index.db.models import Base


def _source() -> Mapped[str]:
    return mapped_column(ForeignKey("ts_sources.code"), nullable=False)


class TsSource(Base):
    __tablename__ = "ts_sources"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    terms_url: Mapped[str | None] = mapped_column(Text)
    attribution: Mapped[str | None] = mapped_column(Text)
    retention_days: Mapped[int | None] = mapped_column(Integer)
    allow_derived: Mapped[bool] = mapped_column(Boolean, server_default="false")
    public_access: Mapped[str] = mapped_column(String(16), server_default="none")


class TsMetric(Base):
    __tablename__ = "ts_metrics"
    __table_args__ = (UniqueConstraint("code", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = _source()
    code: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    origin: Mapped[str] = mapped_column(String(32))
    unit: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))
    grain_days: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    rounding: Mapped[float | None] = mapped_column(Double)
    revision_policy: Mapped[str] = mapped_column(String(8), server_default="latest")
    definition: Mapped[str] = mapped_column(Text)
    # Overrides of the source's terms; NULL inherits them.
    public_access: Mapped[str | None] = mapped_column(String(16))
    allow_derived: Mapped[bool | None] = mapped_column(Boolean)


class TsEntity(Base):
    __tablename__ = "ts_entities"
    __table_args__ = (UniqueConstraint("source", "external_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = _source()
    external_key: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), server_default="active")
    state_reason: Mapped[str | None] = mapped_column(String(32))
    next_refresh_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    collected_through: Mapped[date | None] = mapped_column(Date)


class TsEntityLink(Base):
    __tablename__ = "ts_entity_links"

    entity_id: Mapped[int] = mapped_column(
        ForeignKey("ts_entities.id", ondelete="CASCADE"), primary_key=True
    )
    title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    valid_from: Mapped[date] = mapped_column(Date, primary_key=True)
    valid_to: Mapped[date | None] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(32))
    franchise_key: Mapped[str | None] = mapped_column(String(64))


class TsSeries(Base):
    __tablename__ = "ts_series"
    __table_args__ = (UniqueConstraint("metric_id", "entity_id", "geo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    metric_id: Mapped[int] = mapped_column(ForeignKey("ts_metrics.id"))
    entity_id: Mapped[int] = mapped_column(ForeignKey("ts_entities.id", ondelete="CASCADE"))
    geo: Mapped[str] = mapped_column(String(48))
    geo_basis: Mapped[str] = mapped_column(String(16))


class TsObservation(Base):
    __tablename__ = "ts_observations"
    __table_args__ = (Index("ix_ts_observations_day", "day", "series_id"),)

    series_id: Mapped[int] = mapped_column(
        ForeignKey("ts_series.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Double)
    sample_size: Mapped[int | None] = mapped_column(Integer)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[int | None] = mapped_column(Integer)
    flags: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    revision: Mapped[int] = mapped_column(SmallInteger, server_default="0")


class TsObservationRevision(Base):
    __tablename__ = "ts_observation_revisions"

    series_id: Mapped[int] = mapped_column(
        ForeignKey("ts_series.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    revision: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    value: Mapped[float] = mapped_column(Double)
    sample_size: Mapped[int | None] = mapped_column(Integer)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[int | None] = mapped_column(Integer)


class TsRun(Base):
    __tablename__ = "ts_runs"
    __table_args__ = (UniqueConstraint("source", "kind", "target_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = _source()
    kind: Mapped[str] = mapped_column(String(16))
    target_day: Mapped[date] = mapped_column(Date)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    expected: Mapped[int] = mapped_column(Integer, server_default="0")
    received: Mapped[int] = mapped_column(Integer, server_default="0")
    missing: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)


class WikiMapping(Base):
    """Current franchise mapping of one title, including why it has none."""

    __tablename__ = "wiki_mappings"

    title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), primary_key=True
    )
    wikidata_id: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    franchise_key: Mapped[str | None] = mapped_column(String(64))
    label: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(String(32))
    method: Mapped[str | None] = mapped_column(String(32))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TitleStateHistory(Base):
    """Intervals of a title's release status and catalog membership."""

    __tablename__ = "title_state_history"

    title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), primary_key=True
    )
    valid_from: Mapped[date] = mapped_column(Date, primary_key=True)
    valid_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str | None] = mapped_column(String(16))
    format: Mapped[str | None] = mapped_column(String(16))
    tracked: Mapped[bool] = mapped_column(Boolean)


class TsAggregate(Base):
    """Recomputable window results under one methodology version."""

    __tablename__ = "ts_aggregates"
    __table_args__ = (Index("ix_ts_aggregates_metric_day", "metric_id", "day"),)

    method_version: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    scope: Mapped[str] = mapped_column(String(32), primary_key=True)
    metric_id: Mapped[int] = mapped_column(ForeignKey("ts_metrics.id"), primary_key=True)
    geo: Mapped[str] = mapped_column(String(48), primary_key=True)
    window_days: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    subject_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[float] = mapped_column(Double)
    share: Mapped[float | None] = mapped_column(Double)
    percentile: Mapped[float | None] = mapped_column(Double)
    coverage: Mapped[float] = mapped_column(Double)
    actual_days: Mapped[int] = mapped_column(SmallInteger)
    flags: Mapped[int] = mapped_column(SmallInteger, server_default="0")
