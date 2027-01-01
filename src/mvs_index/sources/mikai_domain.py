"""Parse Mikai title cards into the localization fields MVS-Index keeps.

Only explicitly listed fields are copied, so video, player, and image links never
reach storage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from mvs_index.collection.anilist_details import short_description
from mvs_index.sources.domain import as_dict, as_list, instant, integer, number, numeric_id, text

MIKAI_SITE = "https://mikai.me"
MIKAI_CREDIT = "Дані: mikai.me"
DESCRIPTION_LIMIT = 5000
RELEASE_KINDS = frozenset({"voice", "sub"})
LIST_STATUSES = ("planned", "watching", "completed", "paused", "dropped")
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,199}$")
_BARE_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


@dataclass(frozen=True)
class MikaiScore:
    value: float
    votes: int


@dataclass(frozen=True)
class MikaiSnapshot:
    views: int | None = None
    list_users: int | None = None
    lists: dict[str, int] = field(default_factory=dict)
    mikai: MikaiScore | None = None
    hikka: MikaiScore | None = None

    @property
    def empty(self) -> bool:
        return all(value is None for value in (self.views, self.list_users, self.mikai, self.hikka))


@dataclass(frozen=True)
class MikaiTitle:
    mikai_id: int
    url: str
    title_uk: str | None
    description: str | None
    releases: list[dict[str, Any]]
    snapshot: MikaiSnapshot
    etag: str | None = None


@dataclass(frozen=True)
class MikaiCached:
    """Validator for the card already stored for one title."""

    mikai_id: int
    etag: str


@dataclass(frozen=True)
class MikaiFetch:
    """Outcome of one lookup: a fresh card, an unchanged card, or no match."""

    title: MikaiTitle | None = None
    unchanged: bool = False


def mikai_id(value: Any) -> int | None:
    parsed = numeric_id(value)
    return int(parsed) if parsed else None


def _slug(value: Any) -> str | None:
    return value if isinstance(value, str) and _SLUG.fullmatch(value) else None


def _plain(value: Any, limit: int) -> str | None:
    cleaned = text(value, limit)
    if cleaned is None:
        return None
    return text(_BARE_URL.sub(" ", cleaned), limit)


def _description(value: Any) -> str | None:
    cleaned = short_description(value, DESCRIPTION_LIMIT)
    return _plain(cleaned, DESCRIPTION_LIMIT)


def _title_url(identifier: int, slug: str | None) -> str:
    return f"{MIKAI_SITE}/anime/{identifier}-{slug}" if slug else MIKAI_SITE


def _team(value: Any) -> dict[str, Any] | None:
    team = as_dict(value)
    identifier = mikai_id(team.get("id"))
    name = _plain(team.get("name"), 200)
    if identifier is None or name is None:
        return None
    slug = _slug(team.get("slug"))
    return {
        "id": identifier,
        "name": name,
        "url": f"{MIKAI_SITE}/team/{slug}" if slug else None,
    }


def _release(value: Any) -> dict[str, Any] | None:
    release = as_dict(value)
    kind = release.get("kind")
    if not isinstance(kind, str) or kind not in RELEASE_KINDS:
        return None
    teams = [team for item in as_list(release.get("teams")) if (team := _team(item))]
    if not teams:
        return None
    updated = instant(release.get("updatedAt"))
    return {
        "kind": kind,
        "collaboration": release.get("isCollab") is True,
        "teams": teams,
        "episodes": integer(release.get("episodesCount")),
        "last_episode": number(release.get("lastEpisode"), 0, 100_000),
        "updated_at": updated.isoformat() if updated else None,
    }


def _releases(value: Any) -> list[dict[str, Any]]:
    releases = [release for item in as_list(value) if (release := _release(item))]
    # Most complete translations first.
    releases.sort(key=lambda item: -(item["episodes"] or 0))
    return releases


def _score(scores: dict[str, Any], name: str) -> MikaiScore | None:
    votes = integer(scores.get(f"{name}Count"), 1)
    value = number(scores.get(name), 0.01, 10)
    if votes is None or value is None:
        return None
    return MikaiScore(round(float(value), 2), votes)


def _snapshot(card: dict[str, Any]) -> MikaiSnapshot:
    lists = as_dict(card.get("lists"))
    scores = as_dict(card.get("scores"))
    return MikaiSnapshot(
        views=integer(card.get("views")),
        list_users=integer(lists.get("total")),
        lists={
            status: count
            for status in LIST_STATUSES
            if (count := integer(lists.get(status))) is not None
        },
        mikai=_score(scores, "mikai"),
        hikka=_score(scores, "hikka"),
    )


def parse_title(card: dict[str, Any], identifier: int, etag: str | None = None) -> MikaiTitle:
    return MikaiTitle(
        mikai_id=identifier,
        url=_title_url(identifier, _slug(as_dict(card.get("ids")).get("slug"))),
        title_uk=_plain(as_dict(card.get("titles")).get("ua"), 500),
        description=_description(card.get("description")),
        releases=_releases(card.get("releases")),
        snapshot=_snapshot(card),
        etag=etag,
    )
