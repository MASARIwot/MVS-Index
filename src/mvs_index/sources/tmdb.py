"""Optional TMDB posters for titles without a stored cover."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.posters import MAX_POSTER_BYTES, PosterLibrary, image_extension
from mvs_index.sources.base import FetchContext, PosterData, SourceProvider, SourceResult
from mvs_index.sources.domain import TrackedTitle, as_dict, integer, numeric_id
from mvs_index.sources.http import SourceHttpClient

API_URL = "https://api.themoviedb.org/3"
IMAGE_URL = "https://image.tmdb.org/t/p/w500"
TMDB_CACHE = timedelta(days=150)


@dataclass(frozen=True)
class TmdbTarget:
    kind: str
    id: str
    season: int | None = None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.id}"


def tmdb_target(title: TrackedTitle) -> TmdbTarget | None:
    movie = title.identifiers.get("tmdb_movie")
    tv = title.identifiers.get("tmdb_tv")
    movie_id = title.identifier("tmdb_movie")
    tv_id = title.identifier("tmdb_tv")
    if movie_id and tv_id:
        return None
    if movie_id:
        if tv is not None and tv.status == "ambiguous":
            return None
        return TmdbTarget("movie", movie_id)
    if tv_id and tv is not None:
        if movie is not None and movie.status == "ambiguous":
            return None
        season = integer(tv.extra.get("season"))
        if season is None and tv.extra.get("series_shared"):
            return None
        return TmdbTarget("tv", tv_id, season)
    return None


class TmdbPosterProvider(SourceProvider):
    name = "tmdb"
    batch_size = 10
    refresh_interval = timedelta(days=30)
    cache_lifetime = TMDB_CACHE
    stores_posters = True

    def __init__(self, http: SourceHttpClient, posters: PosterLibrary) -> None:
        self._http = http
        self._posters = posters

    def mapping_key(self, title: TrackedTitle) -> str:
        target = tmdb_target(title)
        return json.dumps(
            [title.anchor, target.key if target else None, target.season if target else None]
        )

    def applicable(self, title: TrackedTitle) -> bool:
        if tmdb_target(title) is None:
            return False
        current = self._posters.visible_url(title.poster_path)
        # TMDB may replace a lower-priority TVmaze poster, but never an AniList poster.
        if current is not None and not current.startswith(("/posters/tmdb-", "/posters/tvmaze-")):
            return False
        return not (title.anilist_id and self._posters.existing_public_path(title.anilist_id))

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        result: dict[int, SourceResult] = {}
        for title in titles:
            target = tmdb_target(title)
            if target is None:
                continue
            poster_path: str | None = None
            if target.kind == "tv" and target.season is not None:
                season = await self._get(f"{API_URL}/tv/{target.id}/season/{target.season}")
                if season is not None:
                    if integer(season.get("season_number")) != target.season:
                        raise ProviderError("tmdb: season response does not match the request")
                    poster_path = self._path(season.get("poster_path"))
                # A shared series poster can depict a different season.
                tv = title.identifiers.get("tmdb_tv")
                shared = bool(tv and tv.extra.get("series_shared"))
                if poster_path is None and not shared:
                    poster_path = await self._series_poster(target)
            else:
                poster_path = await self._series_poster(target)

            if poster_path is None:
                result[title.id] = SourceResult()
                continue
            data = await self._http.request(
                f"{IMAGE_URL}{poster_path}",
                accept="image/*",
                max_bytes=MAX_POSTER_BYTES,
                allow_404=True,
            )
            if data is None:
                result[title.id] = SourceResult()
                continue
            if image_extension(data) is None:
                raise ProviderError("tmdb: unusable poster image")
            result[title.id] = SourceResult(
                poster=PosterData(target.key, f"{IMAGE_URL}{poster_path}", data)
            )
        return result

    async def _series_poster(self, target: TmdbTarget) -> str | None:
        body = await self._get(f"{API_URL}/{target.kind}/{target.id}")
        if body is None:
            return None
        if numeric_id(body.get("id")) != target.id:
            raise ProviderError("tmdb: response does not match the requested identifier")
        return self._path(body.get("poster_path"))

    async def _get(self, url: str) -> dict[str, Any] | None:
        payload = await self._http.json(url, accept="application/json", allow_404=True)
        if payload is None:
            return None
        if not isinstance(payload, dict):
            raise ProviderError("tmdb: unusable response")
        return as_dict(payload)

    @staticmethod
    def _path(value: Any) -> str | None:
        if isinstance(value, str) and re.fullmatch(r"/[A-Za-z0-9_-]+\.(jpg|jpeg|png|webp)", value):
            return value
        return None
