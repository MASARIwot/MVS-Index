"""Public response of the anime popularity index."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

Number = int | float


class ResponseModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class CategoryResponse(ResponseModel):
    key: str
    label: str
    unknown: bool = False


class StatisticsResponse(ResponseModel):
    total: Number
    title_count: int
    median: Number
    mean: Number
    known_episodes: int | None
    episodes_title_count: int
    average_score: Number | None
    weighted_average_score: Number | None
    scored_title_count: int


class ChangeResponse(ResponseModel):
    previous_day: date
    day: date
    total: Number
    comparable: Number
    comparable_percent: Number | None
    comparable_count: int
    entering: Number
    entering_count: int
    leaving: Number
    leaving_count: int


class HistoryPoint(ResponseModel):
    day: date
    total: Number
    title_count: int
    provisional: bool
    partial: bool
    change: ChangeResponse | None


class CoverageResponse(ResponseModel):
    stored_title_count: int
    missing_title_count: int


class SelectedDayResponse(ResponseModel):
    day: date
    provisional: bool
    partial: bool
    statistics: StatisticsResponse
    change: ChangeResponse | None
    trending: Number | None
    trending_title_count: int
    previously_seen_missing_count: int


class BreakdownGroup(ResponseModel):
    category: CategoryResponse
    statistics: StatisticsResponse


class BreakdownResponse(ResponseModel):
    dimension: str
    overlapping: bool
    groups: list[BreakdownGroup]


class CurrentContextResponse(ResponseModel):
    upcoming_episode_airings: int
    matched_news_articles: int


class PopularityIndexResponse(ResponseModel):
    as_of: datetime
    metadata_source: str = "current"
    available_days: list[date]
    latest_day: date | None
    selected_day: date | None
    selected: SelectedDayResponse | None
    history: list[HistoryPoint]
    breakdowns: list[BreakdownResponse]
    filter_options: dict[str, list[CategoryResponse]]
    current_context: CurrentContextResponse
    latest_coverage: CoverageResponse | None
