from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from mvs_index.collection.clock import FrozenClock
from mvs_index.popularity.domain import (
    UNKNOWN_KEY,
    AnimeTitle,
    PopularityData,
    PopularityQuery,
    Snapshot,
    StoredNews,
)
from mvs_index.popularity.service import PopularityIndexService

D23 = date(2026, 12, 23)
D24 = date(2026, 12, 24)
D26 = date(2026, 12, 26)
D27 = date(2026, 12, 27)


def snap(title_id: int, day: date, value: int) -> Snapshot:
    return Snapshot(title_id, day, Decimal(value))


class MemoryRepository:
    def __init__(self, data: PopularityData) -> None:
        self.data = data

    async def load(self, now: datetime, query=None) -> PopularityData:
        return self.data


TITLES = (
    AnimeTitle(
        1,
        "First Anime Title",
        "Перше аніме",
        format="TV",
        status="FINISHED",
        season="FALL",
        season_year=2026,
        episodes=12,
        average_score=80,
        genres=("Action", "Drama", "Action"),
        studios=((10, "Same Studio"), (10, "Same Studio")),
    ),
    AnimeTitle(
        2,
        "Second Anime Title",
        "Друге аніме",
        format="ONA",
        status="RELEASING",
        season="WINTER",
        season_year=2027,
        average_score=60,
        genres=("Action",),
        studios=((20, "Same Studio"),),
    ),
    AnimeTitle(3, "Unknown Anime", "Невідоме аніме"),
    AnimeTitle(4, "No Snapshot Anime", "Без знімка", format="TV"),
)

DATA = PopularityData(
    titles=TITLES,
    popularity=(
        snap(1, D23, 100),
        snap(2, D23, 300),
        snap(1, D24, 120),
        snap(3, D24, 0),
        snap(1, D26, 110),
        snap(2, D26, 350),
        snap(1, D27, 150),
        snap(2, D27, 400),
        snap(3, D27, 0),
    ),
    trending=(
        snap(1, D27, 0),
        snap(2, D27, 7),
        snap(3, D26, 99),
        snap(4, D27, 500),
    ),
    partial_days=frozenset({D26}),
    upcoming_airings=(1, 1, 2),
    news=(
        StoredNews(1, "First Anime Title meets Second Anime Title"),
        StoredNews(2, "Second Anime Title returns"),
        StoredNews(3, "Unrelated headline"),
    ),
)


async def read(data: PopularityData = DATA, **kwargs):
    service = PopularityIndexService(
        MemoryRepository(data),
        FrozenClock(datetime(2026, 12, 27, 23, 30, tzinfo=UTC)),
    )
    return await service.read(PopularityQuery(**kwargs))


async def test_latest_index_and_supporting_statistics() -> None:
    result = await read()
    selected = result.selected
    assert selected is not None
    assert selected.day == D27
    assert selected.provisional is True
    assert selected.partial is False
    stats = selected.statistics
    assert stats.total == 550
    assert stats.title_count == 3
    assert stats.median == 150
    assert stats.mean == pytest.approx(550 / 3)
    assert stats.known_episodes == 12
    assert stats.episodes_title_count == 1
    assert stats.average_score == 70
    assert stats.weighted_average_score == pytest.approx((80 * 150 + 60 * 400) / 550)
    assert stats.scored_title_count == 2
    assert selected.trending == 7
    assert selected.trending_title_count == 2
    assert result.latest_coverage is not None
    assert result.latest_coverage.stored_title_count == 4
    assert result.latest_coverage.missing_title_count == 1
    assert result.metadata_source == "current"


async def test_changes_separate_existing_entering_and_leaving_titles() -> None:
    result = await read()
    assert [point.day for point in result.history] == [D23, D24, D26, D27]
    assert [point.total for point in result.history] == [400, 120, 460, 550]
    assert result.history[0].change is None

    second = result.history[1].change
    assert second is not None
    assert (second.previous_day, second.day) == (D23, D24)
    assert second.comparable == 20
    assert second.comparable_percent == 20
    assert (second.entering, second.entering_count) == (0, 1)
    assert (second.leaving, second.leaving_count) == (-300, 1)
    assert second.total == -280

    third = result.history[2]
    assert third.partial is True
    assert third.provisional is False
    assert third.change is not None
    assert third.change.previous_day == D24
    assert third.change.comparable == -10
    assert third.change.entering == 350
    assert third.change.leaving_count == 1

    for previous, current in zip(result.history, result.history[1:], strict=False):
        change = current.change
        assert change is not None
        assert change.comparable + change.entering + change.leaving == (
            current.total - previous.total
        )
        assert change.total == current.total - previous.total


async def test_breakdowns_include_unknown_and_deduplicate_overlapping_groups() -> None:
    result = await read()
    breakdowns = {item.dimension: item for item in result.breakdowns}
    assert set(breakdowns) == {"format", "status", "genre", "season", "year", "studio"}
    for dimension in ("format", "status", "season", "year"):
        groups = breakdowns[dimension].groups
        assert breakdowns[dimension].overlapping is False
        assert sum(group.statistics.total for group in groups) == 550
        assert sum(group.statistics.title_count for group in groups) == 3
        unknown = next(group for group in groups if group.category.key == UNKNOWN_KEY)
        assert unknown.statistics.title_count == 1
        assert unknown.statistics.total == 0

    genres = {group.category.key: group.statistics for group in breakdowns["genre"].groups}
    assert breakdowns["genre"].overlapping is True
    assert genres["Action"].title_count == 2
    assert genres["Action"].total == 550
    studios = {group.category.key: group.statistics for group in breakdowns["studio"].groups}
    assert set(studios) == {"10", "20", UNKNOWN_KEY}
    assert studios["10"].title_count == 1


@pytest.mark.parametrize(
    ("filters", "total", "count"),
    [
        ({"format": "TV"}, 150, 1),
        ({"status": "RELEASING"}, 400, 1),
        ({"genre": "Action"}, 550, 2),
        ({"season": "WINTER"}, 400, 1),
        ({"year": "2026"}, 150, 1),
        ({"studio": "20"}, 400, 1),
        ({"genre": "Action", "year": "2026"}, 150, 1),
        ({"format": UNKNOWN_KEY}, 0, 1),
    ],
)
async def test_filters_apply_to_every_statistic(filters, total, count) -> None:
    result = await read(filters=filters)
    assert result.selected is not None
    assert result.selected.statistics.total == total
    assert result.selected.statistics.title_count == count
    assert result.history[-1].total == total
    for breakdown in result.breakdowns:
        if not breakdown.overlapping:
            assert sum(group.statistics.title_count for group in breakdown.groups) == count


async def test_filtered_history_omits_days_without_matching_titles() -> None:
    result = await read(day=D24, filters={"format": "ONA"})
    assert result.selected is None
    assert result.selected_day == D24
    assert [point.day for point in result.history] == [D23, D26, D27]
    assert result.breakdowns == []
    change = result.history[1].change
    assert change is not None
    assert change.previous_day == D23
    assert change.comparable == 50


async def test_unknown_statistics_remain_unavailable() -> None:
    result = await read(filters={"format": UNKNOWN_KEY})
    assert result.selected is not None
    stats = result.selected.statistics
    assert stats.total == 0
    assert stats.known_episodes is None
    assert stats.average_score is None
    assert stats.weighted_average_score is None
    assert result.selected.trending is None
    assert result.selected.trending_title_count == 0

    zero = PopularityData(
        titles=(AnimeTitle(1, "Zero", "Zero", episodes=0, average_score=70),),
        popularity=(snap(1, D23, 0), snap(1, D24, 0)),
        trending=(snap(1, D24, 0),),
    )
    result = await read(zero)
    assert result.selected is not None
    assert result.selected.statistics.known_episodes == 0
    assert result.selected.statistics.average_score == 70
    assert result.selected.statistics.weighted_average_score is None
    assert result.selected.trending == 0
    assert result.selected.change is not None
    assert result.selected.change.comparable_percent is None


async def test_historical_day_has_no_current_catalog_coverage() -> None:
    result = await read(day=D24)
    assert result.selected is not None
    assert result.selected.day == D24
    assert result.selected.previously_seen_missing_count == 1
    assert result.latest_coverage is None
    assert result.metadata_source == "current"


async def test_current_context_counts_distinct_news_and_respects_filters() -> None:
    result = await read(day=D23)
    assert result.current_context.upcoming_episode_airings == 3
    assert result.current_context.matched_news_articles == 2
    filtered = await read(filters={"format": "TV"})
    assert filtered.current_context.upcoming_episode_airings == 2
    assert filtered.current_context.matched_news_articles == 1


async def test_empty_data_and_unmatched_selections() -> None:
    empty = await read(PopularityData())
    assert empty.available_days == []
    assert empty.history == []
    assert empty.selected is None
    assert empty.selected_day is None

    unmatched = await read(filters={"genre": "Horror"})
    assert unmatched.selected is None
    assert unmatched.history == []
    assert unmatched.latest_coverage is not None
    assert unmatched.latest_coverage.stored_title_count == 0
    assert unmatched.filter_options["format"]

    missing_day = await read(day=date(2026, 12, 25))
    assert missing_day.selected is None
    assert missing_day.selected_day == date(2026, 12, 25)


def test_unsupported_filter_is_rejected() -> None:
    with pytest.raises(ValueError):
        PopularityQuery(filters={"views": "1"})
