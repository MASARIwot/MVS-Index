"""Calculate the anime popularity index from stored daily snapshots."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from statistics import median
from typing import Protocol

from mvs_index.analysis.titles import headline_contains_title, title_names_for_headline
from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.popularity.domain import (
    DIMENSIONS,
    AnimeTitle,
    Category,
    Dimension,
    PopularityData,
    PopularityQuery,
    Snapshot,
)
from mvs_index.popularity.response import (
    BreakdownGroup,
    BreakdownResponse,
    CategoryResponse,
    ChangeResponse,
    CoverageResponse,
    CurrentContextResponse,
    HistoryPoint,
    Number,
    PopularityIndexResponse,
    SelectedDayResponse,
    StatisticsResponse,
)

ZERO = Decimal(0)


class PopularityRepository(Protocol):
    async def load(self, now: datetime) -> PopularityData: ...


def as_number(value: Decimal | int | None) -> Number | None:
    if value is None:
        return None
    decimal = Decimal(value)
    if decimal == decimal.to_integral_value():
        return int(decimal)
    return float(decimal)


def required_number(value: Decimal | int) -> Number:
    result = as_number(value)
    assert result is not None
    return result


def category_response(category: Category) -> CategoryResponse:
    return CategoryResponse(key=category.key, label=category.label, unknown=category.unknown)


def by_day(
    snapshots: Sequence[Snapshot], titles: Mapping[int, AnimeTitle]
) -> dict[date, dict[int, Decimal]]:
    result: dict[date, dict[int, Decimal]] = defaultdict(dict)
    for snapshot in snapshots:
        if snapshot.title_id in titles:
            result[snapshot.day][snapshot.title_id] = Decimal(snapshot.value)
    return dict(result)


class StatisticsCalculator:
    def calculate(
        self, values: Mapping[int, Decimal], titles: Mapping[int, AnimeTitle]
    ) -> StatisticsResponse:
        if not values:
            raise ValueError("Statistics require at least one stored popularity value")
        popularity = list(values.values())
        total = sum(popularity, ZERO)
        selected = [titles[title_id] for title_id in values]
        episodes = [title.episodes for title in selected if title.episodes is not None]
        scored = [
            (Decimal(titles[title_id].average_score), value)  # type: ignore[arg-type]
            for title_id, value in values.items()
            if titles[title_id].average_score is not None
        ]
        average = sum((score for score, _ in scored), ZERO) / len(scored) if scored else None
        weight = sum((value for _, value in scored), ZERO)
        weighted = (
            sum((score * value for score, value in scored), ZERO) / weight if weight > 0 else None
        )
        return StatisticsResponse(
            total=required_number(total),
            title_count=len(values),
            median=required_number(median(popularity)),
            mean=required_number(total / len(values)),
            known_episodes=sum(episodes) if episodes else None,
            episodes_title_count=len(episodes),
            average_score=as_number(average),
            weighted_average_score=as_number(weighted),
            scored_title_count=len(scored),
        )


class ChangeCalculator:
    def calculate(
        self,
        previous_day: date,
        previous: Mapping[int, Decimal],
        day: date,
        current: Mapping[int, Decimal],
    ) -> ChangeResponse:
        common = current.keys() & previous.keys()
        entering = current.keys() - previous.keys()
        leaving = previous.keys() - current.keys()
        comparable = sum((current[i] - previous[i] for i in common), ZERO)
        comparable_base = sum((previous[i] for i in common), ZERO)
        entered = sum((current[i] for i in entering), ZERO)
        left = -sum((previous[i] for i in leaving), ZERO)
        return ChangeResponse(
            previous_day=previous_day,
            day=day,
            total=required_number(comparable + entered + left),
            comparable=required_number(comparable),
            comparable_percent=(
                as_number(comparable / comparable_base * 100) if comparable_base > 0 else None
            ),
            comparable_count=len(common),
            entering=required_number(entered),
            entering_count=len(entering),
            leaving=required_number(left),
            leaving_count=len(leaving),
        )


class PopularityIndexService:
    def __init__(
        self,
        repository: PopularityRepository,
        clock: Clock | None = None,
        dimensions: Sequence[Dimension] = DIMENSIONS,
    ) -> None:
        self._repository = repository
        self._clock = clock or SystemClock()
        self._dimensions = tuple(dimensions)
        self._statistics = StatisticsCalculator()
        self._changes = ChangeCalculator()

    async def read(self, query: PopularityQuery) -> PopularityIndexResponse:
        now = self._clock.now().astimezone(UTC)
        data = await self._repository.load(now)
        all_titles = {title.id: title for title in data.titles}
        popularity = by_day(data.popularity, all_titles)
        available_days = sorted(popularity)
        latest_day = available_days[-1] if available_days else None
        selected_day = query.day if query.day is not None else latest_day

        dimensions = {dimension.key: dimension for dimension in self._dimensions}
        titles = {
            title_id: title
            for title_id, title in all_titles.items()
            if all(
                any(category.key == value for category in dimensions[key].categories(title))
                for key, value in query.filters.items()
            )
        }

        filtered: dict[date, dict[int, Decimal]] = {}
        for day in available_days:
            values = {
                title_id: value for title_id, value in popularity[day].items() if title_id in titles
            }
            if values:
                filtered[day] = values

        history: list[HistoryPoint] = []
        previous_day: date | None = None
        for day, values in filtered.items():
            change = None
            if previous_day is not None:
                change = self._changes.calculate(previous_day, filtered[previous_day], day, values)
            history.append(
                HistoryPoint(
                    day=day,
                    total=required_number(sum(values.values(), ZERO)),
                    title_count=len(values),
                    provisional=day == now.date(),
                    partial=day in data.partial_days,
                    change=change,
                )
            )
            previous_day = day

        selected = None
        breakdowns: list[BreakdownResponse] = []
        if selected_day is not None and selected_day in filtered:
            values = filtered[selected_day]
            point = next(item for item in history if item.day == selected_day)
            trending = by_day(data.trending, titles).get(selected_day, {})
            same_day_trending = [trending[title_id] for title_id in values if title_id in trending]
            previously_seen = {
                title_id
                for day, day_values in filtered.items()
                if day <= selected_day
                for title_id in day_values
            }
            selected = SelectedDayResponse(
                day=selected_day,
                provisional=point.provisional,
                partial=point.partial,
                statistics=self._statistics.calculate(values, titles),
                change=point.change,
                trending=(
                    required_number(sum(same_day_trending, ZERO)) if same_day_trending else None
                ),
                trending_title_count=len(same_day_trending),
                previously_seen_missing_count=len(previously_seen - values.keys()),
            )
            breakdowns = [
                self._breakdown(dimension, values, titles) for dimension in self._dimensions
            ]

        coverage = None
        if latest_day is not None and selected_day == latest_day:
            present = filtered.get(latest_day, {})
            coverage = CoverageResponse(
                stored_title_count=len(titles),
                missing_title_count=len(titles.keys() - present.keys()),
            )

        return PopularityIndexResponse(
            as_of=now,
            available_days=available_days,
            latest_day=latest_day,
            selected_day=selected_day,
            selected=selected,
            history=history,
            breakdowns=breakdowns,
            filter_options={
                dimension.key: self._options(dimension, all_titles.values())
                for dimension in self._dimensions
            },
            current_context=self._context(data, titles),
            latest_coverage=coverage,
        )

    def _breakdown(
        self,
        dimension: Dimension,
        values: Mapping[int, Decimal],
        titles: Mapping[int, AnimeTitle],
    ) -> BreakdownResponse:
        categories: dict[str, Category] = {}
        groups: dict[str, dict[int, Decimal]] = defaultdict(dict)
        for title_id, value in values.items():
            for category in dimension.categories(titles[title_id]):
                categories.setdefault(category.key, category)
                groups[category.key][title_id] = value
        ordered = sorted(
            groups,
            key=lambda key: (
                categories[key].unknown,
                -sum(groups[key].values(), ZERO),
                categories[key].label.casefold(),
                key,
            ),
        )
        return BreakdownResponse(
            dimension=dimension.key,
            overlapping=dimension.overlapping,
            groups=[
                BreakdownGroup(
                    category=category_response(categories[key]),
                    statistics=self._statistics.calculate(groups[key], titles),
                )
                for key in ordered
            ],
        )

    @staticmethod
    def _options(dimension: Dimension, titles) -> list[CategoryResponse]:
        categories: dict[str, Category] = {}
        for title in titles:
            for category in dimension.categories(title):
                categories.setdefault(category.key, category)
        if dimension.key == "year":
            ordered = sorted(
                categories.values(),
                key=lambda c: (c.unknown, -int(c.label) if not c.unknown else 0),
            )
        elif dimension.key == "season":
            order = {"WINTER": 0, "SPRING": 1, "SUMMER": 2, "FALL": 3}
            ordered = sorted(
                categories.values(),
                key=lambda c: (c.unknown, order.get(c.label, 4), c.label),
            )
        else:
            ordered = sorted(
                categories.values(),
                key=lambda c: (c.unknown, c.label.casefold(), c.key),
            )
        return [category_response(category) for category in ordered]

    @staticmethod
    def _context(data: PopularityData, titles: Mapping[int, AnimeTitle]) -> CurrentContextResponse:
        names = [
            name
            for title in titles.values()
            for name in title_names_for_headline(title.name_en, title.name_uk)
        ]
        matched = {
            article.id
            for article in data.news
            if any(headline_contains_title(article.headline, name) for name in names)
        }
        return CurrentContextResponse(
            upcoming_episode_airings=sum(
                1 for title_id in data.upcoming_airings if title_id in titles
            ),
            matched_news_articles=len(matched),
        )
