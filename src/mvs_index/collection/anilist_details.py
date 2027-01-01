"""Read descriptive metadata for anime titles already stored by MVS-Index."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields
from html.parser import HTMLParser
from typing import Any

from mvs_index.collection.anilist import ANILIST_URL
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import JsonPoster

DETAILS_BATCH_SIZE = 25
DESCRIPTION_LIMIT = 400
MAX_GENRES = 5
MAX_RELATIONS = 10
MAX_INT = 2_147_483_647

FORMATS = frozenset({"TV", "TV_SHORT", "MOVIE", "SPECIAL", "OVA", "ONA", "MUSIC"})
SEASONS = frozenset({"WINTER", "SPRING", "SUMMER", "FALL"})
STATUSES = frozenset({"FINISHED", "RELEASING", "NOT_YET_RELEASED", "CANCELLED", "HIATUS"})
RELATIONS = frozenset({"PREQUEL", "SEQUEL"})

DETAILS_QUERY = """
query TitleDetails($ids: [Int], $perPage: Int) {
  Page(page: 1, perPage: $perPage) {
    media(id_in: $ids, type: ANIME) {
      id
      description(asHtml: false)
      genres
      averageScore
      format
      season
      seasonYear
      status
      episodes
      studios {
        edges {
          isMain
          node { id name isAnimationStudio }
        }
      }
      relations {
        edges {
          relationType
          node { id type isAdult title { english romaji } }
        }
      }
    }
  }
}
"""


def positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= MAX_INT:
        return None
    return value


def anilist_id(external_id: str | None) -> int | None:
    if external_id is None or re.fullmatch(r"[0-9]{1,10}", external_id) is None:
        return None
    return positive_int(int(external_id))


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.replace("\x00", "").split())
    return cleaned or None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _enum(value: Any, allowed: frozenset[str]) -> str | None:
    return value if isinstance(value, str) and value in allowed else None


class _PlainTextParser(HTMLParser):
    _BLOCKS = frozenset({"br", "p", "div", "li", "ul", "ol", "blockquote", "hr"})
    _HIDDEN = frozenset({"script", "style"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._HIDDEN:
            self._hidden += 1
        elif tag in self._BLOCKS and not self._hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._HIDDEN:
            self._hidden = max(0, self._hidden - 1)
        elif tag in self._BLOCKS and not self._hidden:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def short_description(value: Any, limit: int = DESCRIPTION_LIMIT) -> str | None:
    if not isinstance(value, str):
        return None
    # AniList marks spoilers with ~!...!~.
    value = re.sub(r"~!.*?(?:!~|$)", " ", value, flags=re.DOTALL)
    parser = _PlainTextParser()
    parser.feed(value)
    parser.close()
    text = "".join(parser.parts)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__|~~)(.+?)\1", r"\2", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\w)([*_])([^*_\n]+)\1(?!\w)", r"\2", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}\s+|>\s*)", "", text)
    text = re.sub(
        r"\((?:Source|Written by)\s*:?\s*[^)]*\)\s*$",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )
    return truncate_description(_text(text), limit)


def truncate_description(cleaned: str | None, limit: int = DESCRIPTION_LIMIT) -> str | None:
    if cleaned is None or len(cleaned) <= limit:
        return cleaned

    prefix = cleaned[: limit - 1]
    sentences = list(re.finditer(r"[.!?…](?=\s|$)", prefix))
    if sentences and sentences[-1].end() >= limit // 2:
        return prefix[: sentences[-1].end()]
    if cleaned[limit - 1] != " " and " " in prefix:
        prefix = prefix.rsplit(" ", 1)[0]
    return prefix.rstrip(" ,;:-") + "…"


@dataclass(frozen=True)
class AniListDetails:
    anilist_id: int
    description: str | None = None
    average_score: int | None = None
    genres: tuple[str, ...] = ()
    studios: tuple[tuple[int, str], ...] = ()
    relations: tuple[tuple[str, int, str], ...] = ()
    format: str | None = None
    season: str | None = None
    season_year: int | None = None
    status: str | None = None
    episodes: int | None = None
    other_studios: tuple[tuple[int, str], ...] = ()
    # True when AniList returned this title without some requested fields.
    partial: bool = False


# Adding a stored field to AniListDetails makes previously collected titles incomplete.
STORED_DETAIL_FIELDS: tuple[str, ...] = tuple(
    field.name for field in fields(AniListDetails) if field.name not in {"anilist_id", "partial"}
)

_RESPONSE_FIELDS = (
    "description",
    "genres",
    "averageScore",
    "format",
    "season",
    "seasonYear",
    "status",
    "episodes",
    "studios",
    "relations",
)


def _partial_response(data: dict[str, Any]) -> bool:
    """Distinguish omitted or malformed fields from valid null and empty values."""
    for name in _RESPONSE_FIELDS:
        if name not in data:
            return True
        value = data[name]
        if value is None:
            continue
        if name == "genres":
            if not isinstance(value, list):
                return True
        elif name in {"studios", "relations"}:
            if not isinstance(value, dict) or "edges" not in value:
                return True
            if value["edges"] is not None and not isinstance(value["edges"], list):
                return True
        elif name in {"averageScore", "seasonYear", "episodes"}:
            if isinstance(value, bool) or not isinstance(value, int):
                return True
        elif not isinstance(value, str):
            return True
    return False


def _studios(value: Any, *, main: bool = True) -> tuple[tuple[int, str], ...]:
    studios: dict[int, str] = {}
    for raw in _list(_dict(value).get("edges")):
        edge = _dict(raw)
        node = _dict(edge.get("node"))
        is_main = edge.get("isMain") is True and node.get("isAnimationStudio") is True
        if is_main != main:
            continue
        studio_id = positive_int(node.get("id"))
        name = _text(node.get("name"))
        if studio_id is not None and name is not None:
            studios.setdefault(studio_id, name[:200])
    return tuple(studios.items())


def _relations(value: Any, media_id: int) -> tuple[tuple[str, int, str], ...]:
    relations: dict[tuple[str, int], str] = {}
    for raw in _list(_dict(value).get("edges")):
        edge = _dict(raw)
        kind = _enum(edge.get("relationType"), RELATIONS)
        node = _dict(edge.get("node"))
        related_id = positive_int(node.get("id"))
        if (
            kind is None
            or related_id is None
            or related_id == media_id
            or node.get("type") != "ANIME"
            or node.get("isAdult") is True
        ):
            continue
        title = _dict(node.get("title"))
        name = _text(title.get("english")) or _text(title.get("romaji"))
        if name is not None:
            relations.setdefault((kind, related_id), name[:200])
    return tuple(
        (kind, related_id, name)
        for (kind, related_id), name in list(relations.items())[:MAX_RELATIONS]
    )


def parse_details(row: Any) -> AniListDetails | None:
    data = _dict(row)
    media_id = positive_int(data.get("id"))
    if media_id is None:
        return None
    genres: list[str] = []
    for raw in _list(data.get("genres")):
        genre = _text(raw)
        if genre is not None and genre[:100] not in genres:
            genres.append(genre[:100])
    score = data.get("averageScore")
    average_score = (
        score
        if isinstance(score, int) and not isinstance(score, bool) and 0 <= score <= 100
        else None
    )
    studios = _studios(data.get("studios"))
    main_ids = {studio_id for studio_id, _ in studios}
    other_studios = tuple(
        (studio_id, name)
        for studio_id, name in _studios(data.get("studios"), main=False)
        if studio_id not in main_ids
    )
    return AniListDetails(
        anilist_id=media_id,
        description=short_description(data.get("description")),
        average_score=average_score,
        genres=tuple(genres[:MAX_GENRES]),
        studios=studios,
        other_studios=other_studios,
        relations=_relations(data.get("relations"), media_id),
        format=_enum(data.get("format"), FORMATS),
        season=_enum(data.get("season"), SEASONS),
        season_year=positive_int(data.get("seasonYear")),
        status=_enum(data.get("status"), STATUSES),
        episodes=positive_int(data.get("episodes")),
        partial=_partial_response(data),
    )


class AniListDetailsProvider:
    def __init__(self, poster: JsonPoster, url: str = ANILIST_URL) -> None:
        self._poster = poster
        self._url = url

    async def details(self, media_ids: list[int]) -> dict[int, AniListDetails]:
        if not media_ids:
            return {}
        if len(media_ids) > DETAILS_BATCH_SIZE:
            raise ValueError("too many AniList ids for one details request")
        payload = await self._poster.post_json(
            self._url,
            {
                "query": DETAILS_QUERY,
                "variables": {"ids": media_ids, "perPage": len(media_ids)},
            },
        )
        try:
            body = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ProviderError("anilist returned invalid JSON") from exc
        if not isinstance(body, dict):
            raise ProviderError("anilist returned an unusable payload")
        if body.get("errors"):
            raise ProviderError("anilist returned GraphQL errors")
        page = _dict(_dict(body.get("data")).get("Page"))
        rows = page.get("media")
        if not isinstance(rows, list):
            raise ProviderError("anilist returned no media page")
        requested = set(media_ids)
        result: dict[int, AniListDetails] = {}
        for row in rows:
            item = parse_details(row)
            if item is not None and item.anilist_id in requested:
                result.setdefault(item.anilist_id, item)
        return result
