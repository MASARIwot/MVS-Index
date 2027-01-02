"""Wire supplemental providers, each with its own rate-limited HTTP client."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mvs_index.collection.anilist import REQUEST_INTERVAL_SECONDS
from mvs_index.collection.anilist_rate_limit import (
    AniListCooldown,
    AniListRateLimitedClient,
    PostgresCooldownStore,
)
from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.http import HttpxTextFetcher
from mvs_index.collection.posters import PosterLibrary
from mvs_index.settings import Settings
from mvs_index.sources import anisearch, annict
from mvs_index.sources.animeschedule import AnimeScheduleEpisodesProvider, AnimeScheduleProvider
from mvs_index.sources.ann import AnnEncyclopediaProvider
from mvs_index.sources.base import SourceProvider
from mvs_index.sources.broadcasts import ShoboiProvider, TVmazeProvider
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_links import WikidataJapaneseLinks
from mvs_index.sources.jawikipedia import JapaneseWikipediaProvider
from mvs_index.sources.madb import MadbDatasetReader, MadbSparqlReader, MediaArtsDatabaseProvider
from mvs_index.sources.mapping import FribbProvider, WikidataProvider
from mvs_index.sources.mikai import API_HOST, MikaiClient, MikaiProvider
from mvs_index.sources.runner import SupplementalRunner
from mvs_index.sources.tmdb import TmdbPosterProvider
from mvs_index.timeseries.anilist_ids import AniListIds
from mvs_index.timeseries.anisearch import AniSearchCollector
from mvs_index.timeseries.annict import AnnictCollector
from mvs_index.timeseries.community import DailyCollector
from mvs_index.timeseries.fallback import AniListRelations, FallbackMapper
from mvs_index.timeseries.franchises import LANGUAGES, FranchiseMapper
from mvs_index.timeseries.jobs import SeriesJobs
from mvs_index.timeseries.wikipedia import PageviewsClient, WikipediaCollector


def poster_library(settings: Settings) -> PosterLibrary:
    sources = {"tvmaze"}
    if "tmdb" in settings.enabled_optional_sources:
        sources.add("tmdb")
    return PosterLibrary(Path(settings.poster_dir), frozenset(sources))


def supplemental_providers(settings: Settings, posters: PosterLibrary) -> list[SourceProvider]:
    wikidata_http = SourceHttpClient(
        "wikidata",
        {"query.wikidata.org", "www.wikidata.org"},
        interval_seconds=1,
        timeout_seconds=60,
    )
    japanese_links = WikidataJapaneseLinks(wikidata_http)
    providers: list[SourceProvider] = [
        FribbProvider(
            SourceHttpClient(
                "fribb",
                {"raw.githubusercontent.com"},
                interval_seconds=2,
                timeout_seconds=60,
            )
        ),
        WikidataProvider(wikidata_http),
        AnnEncyclopediaProvider(
            SourceHttpClient(
                "ann",
                {"cdn.animenewsnetwork.com"},
                interval_seconds=1.1,
                timeout_seconds=60,
            )
        ),
    ]
    enabled = settings.enabled_optional_sources
    if "animeschedule" in enabled:
        schedule_http = SourceHttpClient(
            "animeschedule",
            {"animeschedule.net"},
            interval_seconds=1,
            api_host="animeschedule.net",
            headers={"Authorization": f"Bearer {settings.animeschedule_api_key.strip()}"},
        )
        providers.extend(
            [
                AnimeScheduleProvider(schedule_http),
                AnimeScheduleEpisodesProvider(schedule_http),
            ]
        )
    if "tmdb" in enabled:
        key = settings.tmdb_api_key.strip()
        bearer = key.startswith("eyJ") or key.count(".") == 2
        tmdb_http = SourceHttpClient(
            "tmdb",
            {"api.themoviedb.org", "image.tmdb.org"},
            interval_seconds=0.5,
            api_host="api.themoviedb.org",
            headers={"Authorization": f"Bearer {key}"} if bearer else {},
            auth_params={} if bearer else {"api_key": key},
        )
        providers.append(TmdbPosterProvider(tmdb_http, posters))
    providers.extend(
        [
            ShoboiProvider(SourceHttpClient("shoboi", {"cal.syoboi.jp"}, interval_seconds=2)),
            TVmazeProvider(
                SourceHttpClient(
                    "tvmaze",
                    {"api.tvmaze.com", "static.tvmaze.com"},
                    interval_seconds=0.6,
                ),
                posters,
            ),
        ]
    )
    madb_http = SourceHttpClient(
        "madb",
        {
            "mediaarts-db.artmuseums.go.jp",
            "api.github.com",
            "github.com",
            "release-assets.githubusercontent.com",
            "objects.githubusercontent.com",
        },
        interval_seconds=3,
        timeout_seconds=70,
    )
    providers.extend(
        [
            MediaArtsDatabaseProvider(
                MadbSparqlReader(madb_http),
                MadbDatasetReader(madb_http),
                japanese_links,
            ),
            JapaneseWikipediaProvider(
                SourceHttpClient(
                    "jawikipedia",
                    {"ja.wikipedia.org"},
                    interval_seconds=1.5,
                    timeout_seconds=60,
                ),
                japanese_links,
            ),
        ]
    )
    # At most 60 requests a minute, a fifth of Mikai's anonymous limit.
    mikai_http = SourceHttpClient("mikai", {API_HOST}, interval_seconds=1, timeout_seconds=20)
    providers.append(MikaiProvider(MikaiClient(mikai_http)))
    return providers


def supplemental_runner(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    clock: Clock | None = None,
) -> SupplementalRunner:
    posters = poster_library(settings)
    return SupplementalRunner(
        sessions,
        supplemental_providers(settings, posters),
        posters,
        enabled=settings.enabled_optional_sources,
        clock=clock,
    )


def series_jobs(
    settings: Settings, sessions: async_sessionmaker[AsyncSession], clock: Clock | None = None
) -> SeriesJobs:
    if not settings.supplemental_sources_enabled:
        return SeriesJobs(sessions, clock=clock)
    wikipedia = (
        _wikipedia_collector(sessions, clock) if settings.wikipedia_pageviews_enabled else None
    )
    return SeriesJobs(sessions, wikipedia, clock, daily_collectors(settings, sessions, clock))


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def daily_collectors(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    clock: Clock | None = None,
) -> list[DailyCollector]:
    collectors: list[DailyCollector] = []
    cooldown = AniListCooldown(PostgresCooldownStore(lambda: sessions), clock or SystemClock())
    anilist = AniListIds(
        sessions,
        AniListRateLimitedClient(HttpxTextFetcher(), cooldown, "community_mapping"),
        REQUEST_INTERVAL_SECONDS,
    )
    if token := settings.annict_token.strip():
        # Annict allows 600 requests a minute.
        http = SourceHttpClient(
            "annict",
            {annict.API_HOST},
            interval_seconds=0.5,
            api_host=annict.API_HOST,
            headers=_bearer(token),
        )
        collectors.append(AnnictCollector(sessions, annict.AnnictClient(http), anilist))
    if settings.anisearch_enabled:
        token = settings.anisearch_token.strip()
        http = SourceHttpClient(
            "anisearch",
            {anisearch.API_HOST},
            interval_seconds=10,
            timeout_seconds=120,
            api_host=anisearch.API_HOST,
            headers=_bearer(token),
        )
        credential = hashlib.sha256(token.encode()).hexdigest()[:16] if token else ""
        collectors.append(
            AniSearchCollector(sessions, anisearch.AniSearchClient(http), credential, anilist)
        )
    return collectors


def _wikipedia_collector(
    sessions: async_sessionmaker[AsyncSession], clock: Clock | None
) -> WikipediaCollector:
    # At most 60 requests a minute across Wikidata and Wikimedia.
    http = SourceHttpClient(
        "wikipedia",
        {
            "wikimedia.org",
            "www.wikidata.org",
            "query.wikidata.org",
            *(f"{lang}.wikipedia.org" for lang in LANGUAGES),
        },
        interval_seconds=1,
        timeout_seconds=60,
        user_agent=(
            f"MVS-Index-bot/0.1 (https://github.com/MASARIwot/MVS-Index) python-httpx/{httpx.__version__}"
        ),
    )
    mapper = FranchiseMapper(http)
    cooldown = AniListCooldown(PostgresCooldownStore(lambda: sessions), clock or SystemClock())
    relations = AniListRelations(
        AniListRateLimitedClient(HttpxTextFetcher(), cooldown, "wiki_mapping"),
        REQUEST_INTERVAL_SECONDS,
    )
    return WikipediaCollector(
        sessions, mapper, PageviewsClient(http), fallback=FallbackMapper(http, mapper, relations)
    )
