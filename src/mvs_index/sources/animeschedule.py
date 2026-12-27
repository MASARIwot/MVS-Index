"""Optional AnimeSchedule.net metadata and published episode times."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from mvs_index.collection.anilist_details import short_description
from mvs_index.collection.errors import ProviderError
from mvs_index.sources.base import FetchContext, SourceProvider, SourceResult
from mvs_index.sources.domain import (
    DAY,
    Episode,
    Identifier,
    Metadata,
    TrackedTitle,
    as_dict,
    as_list,
    instant,
    integer,
    number,
    numeric_id,
    source_url,
    text,
    unique,
)
from mvs_index.sources.http import SourceHttpClient

BASE_URL = "https://animeschedule.net/api/v3"
JAPAN = ZoneInfo("Asia/Tokyo")
_ROUTE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def linked_anilist(anime: dict[str, Any]) -> str | None:
    value = as_dict(anime.get("websites")).get("aniList")
    if isinstance(value, int):
        return numeric_id(value)
    if not isinstance(value, str):
        return None
    direct = numeric_id(value)
    if direct:
        return direct
    match = re.search(r"(?:^|/)anime/([0-9]+)(?:[/?#]|$)", value)
    return numeric_id(match.group(1)) if match else None


def categories(value: Any) -> list[str]:
    return unique([text(as_dict(item).get("name"), 300) for item in as_list(value)])


class AnimeScheduleProvider(SourceProvider):
    name = "animeschedule"
    batch_size = 18
    cache_lifetime = timedelta(days=14)
    stores_metadata = True
    stores_mappings = True

    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        wanted = unique([title.anilist_id for title in titles if title.anilist_id])
        if not wanted:
            return {}
        rows = await self._search(wanted)
        matched: dict[str, list[dict[str, Any]]] = defaultdict(list)
        if len(wanted) == 1:
            for row in rows:
                linked = linked_anilist(row)
                if linked is None or linked == wanted[0]:
                    matched[wanted[0]].append(row)
        elif all(linked_anilist(row) is not None for row in rows):
            for row in rows:
                linked = linked_anilist(row)
                if linked in wanted:
                    matched[linked].append(row)
        else:
            # Some responses omit external links. Querying one identifier at a time
            # preserves an exact identifier match without comparing titles.
            for anilist in wanted:
                for row in await self._search([anilist]):
                    linked = linked_anilist(row)
                    if linked is None or linked == anilist:
                        matched[anilist].append(row)

        result: dict[int, SourceResult] = {}
        expires = (context.now + self.cache_lifetime).isoformat()
        for title in titles:
            if title.anilist_id is None:
                continue
            candidates: dict[str, dict[str, Any]] = {}
            for row in matched.get(title.anilist_id, []):
                route = row.get("route")
                if isinstance(route, str) and _ROUTE.fullmatch(route):
                    candidates[route] = row
            identifier = Identifier.of(list(candidates), {"expires_at": expires})
            metadata = None
            if identifier.status == "resolved" and identifier.value:
                metadata = self._metadata(candidates[identifier.value], identifier.value)
            result[title.id] = SourceResult(
                mappings={"animeschedule": identifier},
                metadata=metadata,
            )
        return result

    async def _search(self, ids: list[str]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for page in range(1, 6):
            params: list[tuple[str, str | int]] = [("anilist-ids", value) for value in ids]
            params.extend([("mt", "any"), ("page", page)])
            payload = await self._http.json(
                f"{BASE_URL}/anime",
                params=params,
                accept="application/json",
                allow_404=True,
            )
            if payload is None:
                if page == 1:
                    return []
                raise ProviderError("animeschedule: incomplete search response")
            body = as_dict(payload)
            anime = body.get("anime")
            if anime is None and isinstance(payload, dict) and body.get("totalAmount", 0) == 0:
                return rows
            if not isinstance(anime, list):
                raise ProviderError("animeschedule: unusable anime response")
            rows.extend(item for item in anime if isinstance(item, dict))
            total = integer(body.get("totalAmount"))
            if not anime or (total is not None and len(rows) >= total):
                return rows
            if total is None and len(anime) < 18:
                return rows
        raise ProviderError("animeschedule: too many search results")

    @staticmethod
    def _metadata(anime: dict[str, Any], route: str) -> Metadata:
        metadata = Metadata(route, source_url("animeschedule", route) or "")
        names = as_dict(anime.get("names"))
        metadata.put("title", text(names.get("english")) or text(anime.get("title")))
        metadata.put("title_native", text(names.get("native")))
        metadata.put("description", short_description(anime.get("description")))
        metadata.put("genres", categories(anime.get("genres")))
        metadata.put("studios", [{"name": name} for name in categories(anime.get("studios"))])
        metadata.put("episodes", integer(anime.get("episodes"), 1))
        formats = {
            "tv": "TV",
            "tv-short": "TV_SHORT",
            "movie": "MOVIE",
            "special": "SPECIAL",
            "ova": "OVA",
            "ona": "ONA",
            "music": "MUSIC",
        }
        media = [
            formats[route_value]
            for item in as_list(anime.get("mediaTypes"))
            if (route_value := as_dict(item).get("route")) in formats
        ]
        if len(set(media)) == 1:
            metadata.put("format", media[0])
        status = {
            "Finished": "FINISHED",
            "Ongoing": "RELEASING",
            "Upcoming": "NOT_YET_RELEASED",
        }.get(str(anime.get("status") or ""))
        metadata.put("status", status)
        premier = instant(anime.get("premier"))
        if premier is not None:
            if (premier.hour, premier.minute, premier.second) == (0, 0, 0):
                metadata.put("start_date", premier.date().isoformat())
            else:
                metadata.put("start_date", premier.astimezone(JAPAN).date().isoformat())
        stats = as_dict(anime.get("stats"))
        votes = integer(stats.get("ratingCount"), 1)
        score = number(stats.get("averageScore"), 1, 100)
        if votes is not None and score is not None:
            metadata.put(
                "score",
                {"value": round(float(score), 1), "scale": 100, "votes": votes},
            )
        metadata.popularity = integer(stats.get("trackedCount"), 0)
        return metadata


class AnimeScheduleEpisodesProvider(SourceProvider):
    name = "animeschedule_episodes"
    identifier = "animeschedule"
    batch_size = 500
    refresh_interval = DAY
    cache_lifetime = timedelta(days=3)
    stores_episodes = True

    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http
        self._weeks: dict[tuple[int, int], tuple[datetime, list[dict[str, Any]]]] = {}

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        now = context.now
        end = now + timedelta(days=9)
        weeks: list[tuple[int, int]] = []
        day = now
        while day <= end:
            iso = day.isocalendar()
            week = (iso.year, iso.week)
            if week not in weeks:
                weeks.append(week)
            day += DAY

        timetable: list[dict[str, Any]] = []
        for week in weeks:
            cached = self._weeks.get(week)
            if cached is not None and timedelta(0) <= now - cached[0] < timedelta(hours=6):
                timetable.extend(cached[1])
                continue
            payload = await self._http.json(
                f"{BASE_URL}/timetables/raw",
                params={"year": week[0], "week": week[1], "tz": "UTC"},
                accept="application/json",
            )
            if not isinstance(payload, list):
                raise ProviderError("animeschedule: unusable timetable response")
            rows = [item for item in payload if isinstance(item, dict)]
            self._weeks[week] = (now, rows)
            timetable.extend(rows)
        self._weeks = {week: value for week, value in self._weeks.items() if week in weeks}

        by_route: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in timetable:
            route = row.get("route")
            if isinstance(route, str):
                by_route[route].append(row)

        result: dict[int, SourceResult] = {}
        for title in titles:
            route = title.identifier("animeschedule")
            if route is None:
                continue
            episodes: dict[str, Episode] = {}
            for row in by_route.get(route, []):
                if row.get("airType") not in (None, "", "raw"):
                    continue
                airing_status = str(row.get("airingStatus") or "").lower()
                if "delay" in airing_status or "cancel" in airing_status:
                    continue
                if str(row.get("status") or "").lower() == "delayed":
                    continue
                when = instant(row.get("episodeDate"))
                episode = integer(row.get("episodeNumber"), 1)
                if when is None or episode is None or not now < when < end:
                    continue
                external_id = f"{route}:{episode}:{when.isoformat()}"
                episodes[external_id] = Episode(
                    external_id=external_id,
                    episode=episode,
                    airing_at=when,
                    url=f"https://animeschedule.net/anime/{quote(route, safe='')}",
                )
            result[title.id] = SourceResult(
                episodes=list(episodes.values()),
                episode_mapping=route,
            )
        return result
