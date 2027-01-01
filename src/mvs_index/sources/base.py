"""Contracts implemented by supplemental data providers."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from mvs_index.sources.domain import WEEK, Episode, Identifier, Metadata, TrackedTitle
from mvs_index.sources.japanese_domain import JapaneseMatch
from mvs_index.sources.mikai_domain import MikaiFetch


@dataclass(frozen=True)
class PosterData:
    external_id: str
    url: str
    data: bytes


@dataclass
class SourceResult:
    mappings: dict[str, Identifier] | None = None
    metadata: Metadata | None = None
    episodes: list[Episode] | None = None
    episode_mapping: str | None = None
    poster: PosterData | None = None
    # The provider successfully responded that this title can no longer use its data.
    clear_previous: bool = False
    japanese: JapaneseMatch | None = None
    mikai: MikaiFetch | None = None
    partial: bool = False


@dataclass
class FetchContext:
    now: datetime
    extra: dict[str, object] = field(default_factory=dict)


class SourceProvider(ABC):
    """A provider fetches one batch and never writes to the database itself."""

    name: str
    batch_size: int = 20
    refresh_interval: timedelta = WEEK
    cache_lifetime: timedelta | None = None
    # Which stored identifier this provider uses. None means the local AniList anchor.
    identifier: str | None = None
    stores_metadata: bool = False
    stores_episodes: bool = False
    stores_posters: bool = False
    stores_mappings: bool = False
    stores_japanese: bool = False
    stores_mikai: bool = False
    # Set when the provider expects a one-time client introduction.
    client_name: str | None = None

    async def announce(self) -> bool:
        """Introduce this client to the provider. Return whether it was accepted."""
        return False

    def mapping_key(self, title: TrackedTitle) -> str:
        if self.identifier is None:
            target: object = title.anilist_id
        else:
            found = title.identifiers.get(self.identifier)
            target = [found.status, found.value, found.extra] if found is not None else None
        return json.dumps([title.anchor, target], sort_keys=True, default=str)

    def applicable(self, title: TrackedTitle) -> bool:
        if self.identifier is None:
            return title.anilist_id is not None
        return title.identifier(self.identifier) is not None

    @abstractmethod
    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        """Return results keyed by local title ID. Raise when the provider fails."""
