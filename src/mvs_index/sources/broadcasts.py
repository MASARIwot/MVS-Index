"""Free broadcast and fallback poster sources: Shoboi Calendar and TVmaze."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from mvs_index.collection.anilist_details import short_description
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.posters import MAX_POSTER_BYTES, PosterLibrary, image_extension
from mvs_index.sources.base import FetchContext, PosterData, SourceProvider, SourceResult
from mvs_index.sources.domain import (
    DAY,
    Episode,
    Metadata,
    TrackedTitle,
    as_dict,
    as_list,
    instant,
    integer,
    number,
    numeric_id,
    parse_xml,
    published_date,
    source_url,
    text,
    unique,
)
from mvs_index.sources.http import SourceHttpClient

JAPAN = ZoneInfo("Asia/Tokyo")
SHOBOI_URL = "https://cal.syoboi.jp/db.php"
TVMAZE_URL = "https://api.tvmaze.com"


class ShoboiProvider(SourceProvider):
    name = "shoboi"
    identifier = "shoboi"
    batch_size = 50
    refresh_interval = DAY
    cache_lifetime = timedelta(days=7)
    stores_episodes = True

    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        ids = unique([title.identifier("shoboi") for title in titles])
        if not ids:
            return {}
        start = context.now
        end = start + timedelta(days=7)
        range_value = (
            start.astimezone(JAPAN).strftime("%Y%m%d_%H%M%S")
            + "-"
            + end.astimezone(JAPAN).strftime("%Y%m%d_%H%M%S")
        )
        root = await self._query(
            {
                "Command": "ProgLookup",
                "TID": ",".join(ids),
                "Range": range_value,
                "Fields": "PID,TID,StTime,Count,Flag,Deleted,ChID",
            }
        )
        programs = root.findall("./ProgItems/ProgItem") if root is not None else []
        if len(programs) >= 5000:
            raise ProviderError("shoboi: broadcast response reached the row limit")

        parsed: dict[str, list[tuple[Episode, str | None]]] = defaultdict(list)
        for program in programs:
            tid = numeric_id(program.findtext("TID"))
            pid = numeric_id(program.findtext("PID"))
            if tid not in ids or pid is None:
                continue
            if (program.findtext("Deleted") or "0").strip() not in ("", "0"):
                continue
            flag = integer(program.findtext("Flag") or "0")
            if flag is None or flag & 8:
                continue
            episode = integer(program.findtext("Count"), 1)
            when = self._time(program.findtext("StTime"))
            if episode is None or when is None or not start < when < end:
                continue
            parsed[tid].append(
                (
                    Episode(
                        external_id=pid,
                        episode=episode,
                        airing_at=when,
                        url=source_url("shoboi", tid) or "",
                    ),
                    numeric_id(program.findtext("ChID")),
                )
            )

        # Keep the earliest published broadcast of each episode across Japanese channels.
        selected: dict[str, list[tuple[Episode, str | None]]] = {}
        channels: set[str] = set()
        for tid, items in parsed.items():
            first: dict[int, tuple[Episode, str | None]] = {}
            for item in sorted(items, key=lambda value: value[0].airing_at):
                first.setdefault(item[0].episode, item)
            selected[tid] = list(first.values())
            channels.update(channel for _, channel in first.values() if channel)

        channel_names: dict[str, str] = {}
        if channels:
            channel_root = await self._query(
                {
                    "Command": "ChLookup",
                    "ChID": ",".join(sorted(channels, key=int)),
                    "Fields": "ChID,ChName",
                }
            )
            if channel_root is not None:
                for channel in channel_root.findall("./ChItems/ChItem"):
                    channel_id = numeric_id(channel.findtext("ChID"))
                    name = text(channel.findtext("ChName"), 300)
                    if channel_id and name:
                        channel_names[channel_id] = name

        result: dict[int, SourceResult] = {}
        for title in titles:
            tid = title.identifier("shoboi")
            if tid is None:
                continue
            episodes = [
                Episode(
                    external_id=episode.external_id,
                    episode=episode.episode,
                    airing_at=episode.airing_at,
                    url=episode.url,
                    channel=channel_names.get(channel or ""),
                )
                for episode, channel in selected.get(tid, [])
            ]
            result[title.id] = SourceResult(episodes=episodes, episode_mapping=tid)
        return result

    async def _query(self, params: dict[str, str]) -> ElementTree.Element | None:
        data = await self._http.get(SHOBOI_URL, params=params, accept="application/xml")
        root = parse_xml(data)
        code = (root.findtext("./Result/Code") or "").strip()
        if code == "404":
            return None
        if code != "200":
            raise ProviderError("shoboi: unsuccessful database response")
        return root

    @staticmethod
    def _time(value: str | None) -> datetime | None:
        if not value or not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", value.strip()):
            return None
        try:
            parsed = datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=JAPAN)
            return parsed.astimezone(ZoneInfo("UTC"))
        except (ValueError, OverflowError):
            return None


class TVmazeProvider(SourceProvider):
    """Use TVmaze only when the mapped show or season identifies one tracked title."""

    name = "tvmaze"
    identifier = "tvmaze"
    batch_size = 10
    refresh_interval = timedelta(days=2)
    stores_metadata = True
    stores_episodes = True
    stores_posters = True

    def __init__(self, http: SourceHttpClient, posters: PosterLibrary) -> None:
        self._http = http
        self._posters = posters

    def mapping_key(self, title: TrackedTitle) -> str:
        return json.dumps(
            [
                title.anchor,
                title.identifier("tvmaze"),
                title.identifier("tvdb"),
                self._whole_series(title),
            ]
        )

    @staticmethod
    def _whole_series(title: TrackedTitle) -> bool:
        tvdb = title.identifiers.get("tvdb")
        return bool(tvdb and tvdb.status == "resolved" and tvdb.extra.get("tvdb_unique") is True)

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        result: dict[int, SourceResult] = {}
        for title in titles:
            show_id = title.identifier("tvmaze")
            if show_id is None:
                continue
            payload = await self._http.json(
                f"{TVMAZE_URL}/shows/{show_id}",
                params=[("embed[]", "episodes"), ("embed[]", "seasons")],
                accept="application/json",
                allow_404=True,
            )
            if payload is None:
                result[title.id] = SourceResult(episodes=[], episode_mapping=show_id)
                continue
            if not isinstance(payload, dict) or numeric_id(payload.get("id")) != show_id:
                raise ProviderError("tvmaze: unusable show response")

            embedded = as_dict(payload.get("_embedded"))
            episodes = [
                item for item in as_list(embedded.get("episodes")) if isinstance(item, dict)
            ]
            seasons = {
                number_
                for item in as_list(embedded.get("seasons"))
                if (number_ := integer(as_dict(item).get("number"), 1)) is not None
            }
            seasons.update(
                number_
                for item in episodes
                if (number_ := integer(item.get("season"), 1)) is not None
            )
            external_tvdb = numeric_id(as_dict(payload.get("externals")).get("thetvdb"))
            whole_series = (
                self._whole_series(title)
                and external_tvdb is not None
                and external_tvdb == title.identifier("tvdb")
            )
            if len(seasons) > 1 and not whole_series:
                result[title.id] = SourceResult(
                    episodes=[], episode_mapping=show_id, clear_previous=True
                )
                continue

            url = source_url("tvmaze", show_id) or ""
            metadata = Metadata(show_id, url)
            metadata.put("title", text(payload.get("name")))
            metadata.put(
                "genres",
                unique(
                    [
                        text(genre, 100)
                        for genre in as_list(payload.get("genres"))
                        if text(genre, 100) and text(genre, 100) != "Anime"
                    ]
                ),
            )
            metadata.put("description", short_description(payload.get("summary")))
            metadata.put("start_date", published_date(payload.get("premiered")))
            metadata.put("end_date", published_date(payload.get("ended")))
            score = number(as_dict(payload.get("rating")).get("average"), 0, 10)
            if score is not None:
                metadata.put("score", {"value": score, "scale": 10})

            channel = text(as_dict(payload.get("network")).get("name"), 300) or text(
                as_dict(payload.get("webChannel")).get("name"), 300
            )
            upcoming: list[Episode] = []
            for item in episodes:
                episode = self._episode(item, context.now, url, channel)
                if episode is not None:
                    upcoming.append(episode)

            poster = None
            if self._needs_poster(title):
                image = as_dict(payload.get("image"))
                image_url = image.get("original") or image.get("medium")
                if self._safe_image(image_url):
                    data = await self._http.request(
                        str(image_url),
                        accept="image/*",
                        max_bytes=MAX_POSTER_BYTES,
                        allow_404=True,
                    )
                    if data:
                        if image_extension(data) is None:
                            raise ProviderError("tvmaze: unusable poster image")
                        poster = PosterData(f"show:{show_id}", str(image_url), data)

            result[title.id] = SourceResult(
                metadata=metadata,
                episodes=upcoming,
                episode_mapping=show_id,
                poster=poster,
            )
        return result

    def _needs_poster(self, title: TrackedTitle) -> bool:
        if self._posters.visible_url(title.poster_path):
            return False
        return not (title.anilist_id and self._posters.existing_public_path(title.anilist_id))

    @staticmethod
    def _safe_image(value: Any) -> bool:
        if not isinstance(value, str):
            return False
        parsed = urlparse(value)
        return (
            parsed.scheme == "https"
            and parsed.hostname == "static.tvmaze.com"
            and not parsed.username
            and not parsed.password
        )

    @staticmethod
    def _episode(
        item: dict[str, Any], now: datetime, url: str, channel: str | None
    ) -> Episode | None:
        # TVmaze fills airstamp with a placeholder when no airtime was published.
        airtime = item.get("airtime")
        if not isinstance(airtime, str) or not re.fullmatch(
            r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", airtime
        ):
            return None
        airdate = published_date(item.get("airdate"))
        if airdate is None or len(airdate) != 10:
            return None
        when = instant(item.get("airstamp"))
        episode = integer(item.get("number"), 1)
        identifier = numeric_id(item.get("id"))
        if when is None or episode is None or identifier is None:
            return None
        if not now < when < now + timedelta(days=9):
            return None
        return Episode(identifier, episode, when, url, channel)
