from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process settings loaded from the environment. Secrets are never logged."""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = Field(alias="DATABASE_URL")
    db_pool_size: int = Field(default=3, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=2, alias="DB_MAX_OVERFLOW")
    admin_password_hash: str = Field(default="", alias="ADMIN_PASSWORD_HASH")
    admin_password_hash_file: str = Field(default="", alias="ADMIN_PASSWORD_HASH_FILE")
    session_secret: str = Field(alias="SESSION_SECRET")
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    admin_gateway_token: str = Field(alias="ADMIN_GATEWAY_TOKEN")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    openai_headline_limit: int = Field(default=40, alias="OPENAI_HEADLINE_LIMIT")
    news_summaries_enabled: bool = Field(default=True, alias="NEWS_SUMMARIES_ENABLED")
    news_summary_model: str = Field(
        default="gpt-6-luna", alias="NEWS_SUMMARY_MODEL", min_length=1, max_length=100
    )
    news_summary_daily_budget_usd: Decimal = Field(
        default=Decimal("0.10"),
        alias="NEWS_SUMMARY_DAILY_BUDGET_USD",
        ge=0,
        allow_inf_nan=False,
    )
    news_summary_daily_request_limit: int = Field(
        default=100, alias="NEWS_SUMMARY_DAILY_REQUEST_LIMIT", ge=0
    )
    news_summary_max_attempts: int = Field(default=3, alias="NEWS_SUMMARY_MAX_ATTEMPTS", ge=1, le=5)
    news_summary_batch_size: int = Field(default=5, alias="NEWS_SUMMARY_BATCH_SIZE", ge=1, le=20)
    news_summary_input_usd_per_million: Decimal | None = Field(
        default=None,
        alias="NEWS_SUMMARY_INPUT_USD_PER_MILLION",
        gt=0,
        allow_inf_nan=False,
    )
    news_summary_output_usd_per_million: Decimal | None = Field(
        default=None,
        alias="NEWS_SUMMARY_OUTPUT_USD_PER_MILLION",
        gt=0,
        allow_inf_nan=False,
    )
    news_summary_ann_original_content: str = Field(
        default="", alias="NEWS_SUMMARY_ANN_ORIGINAL_CONTENT"
    )
    worker_interval_seconds: int = Field(default=30, alias="WORKER_INTERVAL_SECONDS")
    calendar_interval_seconds: int = Field(default=21600, alias="CALENDAR_INTERVAL_SECONDS")
    episode_interval_seconds: int = Field(default=3600, alias="EPISODE_INTERVAL_SECONDS")
    login_max_failures: int = Field(default=5, alias="LOGIN_MAX_FAILURES")
    login_window_seconds: int = Field(default=900, alias="LOGIN_WINDOW_SECONDS")
    price_backfill_days: int = Field(default=730, alias="PRICE_BACKFILL_DAYS")
    stooq_api_key: str = Field(default="", alias="STOOQ_API_KEY")
    poster_dir: str = Field(default="data/posters", alias="POSTER_DIR")
    animeschedule_api_key: str = Field(default="", alias="ANIMESCHEDULE_API_KEY", repr=False)
    tmdb_api_key: str = Field(default="", alias="TMDB_API_KEY", repr=False)
    annict_token: str = Field(default="", alias="ANNICT_TOKEN", repr=False)
    anisearch_enabled: bool = Field(default=False, alias="ANISEARCH_ENABLED")
    anisearch_token: str = Field(default="", alias="ANISEARCH_TOKEN", repr=False)
    supplemental_sources_enabled: bool = Field(
        default=True, alias="SUPPLEMENTAL_SOURCES_ENABLED"
    )
    wikipedia_pageviews_enabled: bool = Field(default=True, alias="WIKIPEDIA_PAGEVIEWS_ENABLED")

    @property
    def enabled_optional_sources(self) -> frozenset[str]:
        enabled: set[str] = set()
        if self.animeschedule_api_key.strip():
            enabled.add("animeschedule")
        if self.tmdb_api_key.strip():
            enabled.add("tmdb")
        return frozenset(enabled)

    @model_validator(mode="after")
    def load_hash_from_file(self) -> "Settings":
        if self.admin_password_hash:
            return self
        if not self.admin_password_hash_file:
            raise ValueError("ADMIN_PASSWORD_HASH or ADMIN_PASSWORD_HASH_FILE is required")
        digest = Path(self.admin_password_hash_file).read_text(encoding="utf-8").strip()
        if not digest:
            raise ValueError("admin password hash file is empty")
        self.admin_password_hash = digest
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
