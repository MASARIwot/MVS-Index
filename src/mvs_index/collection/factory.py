from pathlib import Path

from mvs_index.collection.anilist import AniListChartProvider
from mvs_index.collection.anilist_calendar import AniListCalendarProvider
from mvs_index.collection.anilist_episodes import AniListEpisodeProvider
from mvs_index.collection.anime_news import AnimeNewsCollector
from mvs_index.collection.ann_news import AnimeNewsNetworkProvider
from mvs_index.collection.calendar import CalendarCollector
from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.episodes import EpisodeCollector
from mvs_index.collection.fallback import FallbackPriceProvider
from mvs_index.collection.frankfurter import FrankfurterUsdJpyProvider
from mvs_index.collection.fx import FxCollector
from mvs_index.collection.http import HttpxTextFetcher
from mvs_index.collection.mentions import AniListCollector, SteamCollector
from mvs_index.collection.nbu import NbuUsdUahProvider
from mvs_index.collection.news import NewsCollector
from mvs_index.collection.ports import Collector
from mvs_index.collection.posters import PosterCollector, PosterLibrary
from mvs_index.collection.prices import PriceCollector
from mvs_index.collection.steam import SteamCurrentPlayersProvider
from mvs_index.collection.stooq import StooqPriceProvider
from mvs_index.collection.yahoo import YahooPriceProvider
from mvs_index.collection.yahoo_news import YahooNewsProvider
from mvs_index.settings import Settings


def live_collectors(settings: Settings, clock: Clock | None = None) -> list[Collector]:
    """Wire live price, FX, news, anime news, AniList, calendar, and Steam providers."""
    resolved_clock = clock or SystemClock()
    fetcher = HttpxTextFetcher()
    prices = FallbackPriceProvider(
        YahooPriceProvider(),
        StooqPriceProvider(fetcher, api_key=settings.stooq_api_key),
    )
    return [
        PriceCollector(prices, resolved_clock, backfill_days=settings.price_backfill_days),
        FxCollector(
            FrankfurterUsdJpyProvider(fetcher),
            NbuUsdUahProvider(fetcher),
            resolved_clock,
            backfill_days=settings.price_backfill_days,
        ),
        NewsCollector(YahooNewsProvider()),
        AnimeNewsCollector(AnimeNewsNetworkProvider(fetcher), fetcher),
        AniListCollector(
            AniListChartProvider(fetcher),
            resolved_clock,
            PosterCollector(PosterLibrary(Path(settings.poster_dir)), fetcher),
        ),
        CalendarCollector(
            AniListCalendarProvider(fetcher),
            resolved_clock,
            interval_seconds=settings.calendar_interval_seconds,
        ),
        EpisodeCollector(
            AniListEpisodeProvider(fetcher),
            resolved_clock,
            interval_seconds=settings.episode_interval_seconds,
            posters=PosterCollector(PosterLibrary(Path(settings.poster_dir)), fetcher),
        ),
        SteamCollector(SteamCurrentPlayersProvider(fetcher), resolved_clock),
    ]
