"""Cross-provider identifier mapping from Fribb anime-lists and Wikidata."""

from __future__ import annotations

import asyncio
import gc
import json
import re
from collections import defaultdict
from datetime import timedelta
from typing import Any

from mvs_index.collection.errors import ProviderError
from mvs_index.sources.base import FetchContext, SourceProvider, SourceResult
from mvs_index.sources.domain import (
    Identifier,
    Metadata,
    TrackedTitle,
    as_dict,
    as_list,
    integer,
    numeric_id,
    published_date,
    source_url,
    text,
    unique,
)
from mvs_index.sources.http import SourceHttpClient

FRIBB_URL = "https://raw.githubusercontent.com/Fribb/anime-lists/master/anime-list-mini.json"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"

FRIBB_FIELDS = {
    "ann": "animenewsnetwork_id",
    "mal": "mal_id",
    "anidb": "anidb_id",
    "kitsu": "kitsu_id",
    "tvdb": "tvdb_id",
    "imdb": "imdb_id",
    "tmdb_tv": "themoviedb_id",
    "tmdb_movie": "themoviedb_id",
}

WIKIDATA_FIELDS = {
    "ann": "P1985",
    "mal": "P4086",
    "anidb": "P5646",
    "kitsu": "P11495",
    "tvdb": "P4835",
    "imdb": "P345",
    "tmdb_tv": "P4983",
    "tmdb_movie": "P4947",
    "shoboi": "P11648",
    "tvmaze": "P8600",
}


def normalize_ids(provider: str, value: Any) -> list[str]:
    values = value if isinstance(value, list) else [value]
    result: list[str] = []
    for item in values:
        if provider == "imdb":
            normalized = (
                item if isinstance(item, str) and re.fullmatch(r"tt[0-9]{5,12}", item) else None
            )
        else:
            normalized = numeric_id(item)
        if normalized and normalized not in result:
            result.append(normalized)
    return result


class FribbProvider(SourceProvider):
    name = "fribb"
    batch_size = 500
    stores_mappings = True

    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http
        self._index: dict[str, list[dict[str, Any]]] | None = None
        self._loaded_at = None

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        if (
            self._index is None
            or self._loaded_at is None
            or context.now - self._loaded_at >= timedelta(days=1)
        ):
            data = await self._http.get(FRIBB_URL, max_bytes=30_000_000)
            self._index = await asyncio.to_thread(self._parse, data)
            self._loaded_at = context.now
        result: dict[int, SourceResult] = {}
        for title in titles:
            if title.anilist_id is None:
                continue
            rows = self._index.get(title.anilist_id, [])
            result[title.id] = SourceResult(mappings=self._mappings(rows))
        return result

    def release(self) -> None:
        """Free the downloaded dataset once every due title has been mapped."""
        if self._index is not None:
            self._index = None
            self._loaded_at = None
            gc.collect()

    @staticmethod
    def _parse(data: bytes) -> dict[str, list[dict[str, Any]]]:
        try:
            payload = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            raise ProviderError("fribb: invalid JSON") from None
        if not isinstance(payload, list) or not payload:
            raise ProviderError("fribb: unusable dataset")

        reverse: dict[str, dict[str, set[str]]] = {
            provider: defaultdict(set) for provider in ("ann", "mal", "anidb", "kitsu")
        }
        series: dict[str, set[str]] = defaultdict(set)
        tvdb_series: dict[str, set[str]] = defaultdict(set)
        index: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in payload:
            if not isinstance(row, dict):
                raise ProviderError("fribb: unusable dataset row")
            anilist = numeric_id(row.get("anilist_id"))
            if anilist is None:
                continue
            compact = {
                key: row[key]
                for key in (
                    "type",
                    "animenewsnetwork_id",
                    "mal_id",
                    "anidb_id",
                    "kitsu_id",
                    "tvdb_id",
                    "imdb_id",
                    "themoviedb_id",
                    "season",
                    "episode_offset",
                )
                if key in row
            }
            index[anilist].append(compact)
            for provider in reverse:
                for value in normalize_ids(provider, row.get(FRIBB_FIELDS[provider])):
                    reverse[provider][value].add(anilist)
            for value in normalize_ids("tvdb", row.get("tvdb_id")):
                tvdb_series[value].add(anilist)
            tmdb = as_dict(row.get("themoviedb_id"))
            for value in normalize_ids("tmdb_tv", tmdb.get("tv")):
                series[value].add(anilist)

        if not index:
            raise ProviderError("fribb: dataset contains no AniList identifiers")

        for anilist, rows in index.items():
            for row in rows:
                shared = [
                    provider
                    for provider in reverse
                    for value in normalize_ids(provider, row.get(FRIBB_FIELDS[provider]))
                    if len(reverse[provider][value]) > 1
                ]
                row["_shared"] = shared
                tvdb_ids = normalize_ids("tvdb", row.get("tvdb_id"))
                row["_tvdb_unique"] = len(tvdb_ids) == 1 and tvdb_series[tvdb_ids[0]] == {anilist}
                tmdb = as_dict(row.get("themoviedb_id"))
                row["_series_shared"] = any(
                    len(series[value]) > 1 for value in normalize_ids("tmdb_tv", tmdb.get("tv"))
                )
        return dict(index)

    @staticmethod
    def _mappings(rows: list[dict[str, Any]]) -> dict[str, Identifier]:
        mappings: dict[str, Identifier] = {}
        seasons = as_dict(rows[0].get("season")) if len(rows) == 1 else {}
        offsets = as_dict(rows[0].get("episode_offset")) if len(rows) == 1 else {}
        for provider, field in FRIBB_FIELDS.items():
            values: list[str] = []
            for row in rows:
                raw = row.get(field)
                if provider == "tmdb_tv":
                    raw = as_dict(raw).get("tv")
                elif provider == "tmdb_movie":
                    raw = as_dict(raw).get("movie")
                values.extend(normalize_ids(provider, raw))
            extra: dict[str, Any] = {}
            if provider in ("tmdb_tv", "tvdb"):
                key = "tmdb" if provider == "tmdb_tv" else "tvdb"
                season = integer(seasons.get(key))
                offset = integer(offsets.get(key))
                if season is not None:
                    extra["season"] = season
                if offset is not None:
                    extra["episode_offset"] = offset
                if provider == "tvdb" and rows:
                    extra["tvdb_unique"] = all(bool(row.get("_tvdb_unique")) for row in rows)
                if provider == "tmdb_tv" and rows:
                    extra["series_shared"] = any(bool(row.get("_series_shared")) for row in rows)
            identifier = Identifier.of(values, extra)
            if identifier.status == "resolved" and any(
                provider in row.get("_shared", []) for row in rows
            ):
                identifier = Identifier("ambiguous", None, identifier.candidates)
            mappings[provider] = identifier
        return mappings


def claims(entity: dict[str, Any], prop: str) -> list[dict[str, Any]]:
    statements = [
        item
        for item in as_list(as_dict(entity.get("claims")).get(prop))
        if isinstance(item, dict) and item.get("rank") != "deprecated"
    ]
    preferred = [item for item in statements if item.get("rank") == "preferred"]
    return preferred or statements


def claim_value(statement: dict[str, Any]) -> Any:
    snak = as_dict(statement.get("mainsnak"))
    if snak.get("snaktype") != "value":
        return None
    return as_dict(snak.get("datavalue")).get("value")


def claim_values(entity: dict[str, Any], prop: str) -> list[Any]:
    return [value for item in claims(entity, prop) if (value := claim_value(item)) is not None]


def entity_ids(entity: dict[str, Any], prop: str) -> list[str]:
    result: list[str] = []
    for value in claim_values(entity, prop):
        identifier = as_dict(value).get("id")
        if isinstance(identifier, str) and re.fullmatch(r"Q[1-9][0-9]*", identifier):
            result.append(identifier)
    return unique(result)


def label(entity: dict[str, Any], language: str) -> str | None:
    return text(as_dict(as_dict(entity.get("labels")).get(language)).get("value"), 300)


def best_label(entity: dict[str, Any]) -> str | None:
    return label(entity, "uk") or label(entity, "en") or label(entity, "mul") or label(entity, "ja")


def wikidata_time(value: Any) -> str | None:
    data = as_dict(value)
    raw = data.get("time")
    precision = data.get("precision")
    if not isinstance(raw, str):
        return None
    match = re.match(r"^\+(\d{4})-(\d{2})-(\d{2})T", raw)
    if not match:
        return None
    year, month, day = match.groups()
    if precision == 11:
        return published_date(f"{year}-{month}-{day}")
    if precision == 10:
        return published_date(f"{year}-{month}")
    if precision == 9:
        return published_date(year)
    return None


class WikidataProvider(SourceProvider):
    """Identifiers and CC0 metadata for entities that explicitly reference AniList."""

    name = "wikidata"
    batch_size = 20
    stores_mappings = True
    stores_metadata = True

    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        wanted = sorted({title.anilist_id for title in titles if title.anilist_id}, key=int)
        if not wanted:
            return {}
        values = " ".join(f'"{value}"' for value in wanted)
        query = (
            "SELECT ?item ?anilist WHERE { "
            f"VALUES ?anilist {{ {values} }} "
            "?item wdt:P8729 ?anilist . }"
        )
        payload = await self._http.json(
            WIKIDATA_SPARQL,
            form={"query": query, "format": "json"},
            accept="application/sparql-results+json",
        )
        bindings = as_dict(as_dict(payload).get("results")).get("bindings")
        if not isinstance(bindings, list):
            raise ProviderError("wikidata: unusable search response")

        found: dict[str, list[str]] = defaultdict(list)
        for binding in bindings:
            item = as_dict(as_dict(binding).get("item")).get("value")
            anilist = numeric_id(as_dict(as_dict(binding).get("anilist")).get("value"))
            if not isinstance(item, str) or anilist not in wanted:
                continue
            match = re.fullmatch(r"https?://www\.wikidata\.org/entity/(Q[1-9][0-9]*)", item)
            if match and match.group(1) not in found[anilist]:
                found[anilist].append(match.group(1))

        single = sorted({items[0] for items in found.values() if len(items) == 1})
        entities = await self._entities(single, "labels|claims")

        related: list[str] = []
        for entity in entities.values():
            for prop in ("P272", "P136", "P123", "P449"):
                related.extend(entity_ids(entity, prop)[:20])
        labels = await self._entities(unique(related), "labels")

        result: dict[int, SourceResult] = {}
        for title in titles:
            if title.anilist_id is None:
                continue
            candidates = found.get(title.anilist_id, [])
            if not candidates:
                result[title.id] = SourceResult(mappings=self._empty("missing", ()))
                continue
            if len(candidates) > 1:
                result[title.id] = SourceResult(
                    mappings=self._empty("ambiguous", tuple(sorted(candidates)))
                )
                continue
            qid = candidates[0]
            entity = entities.get(qid)
            if entity is None:
                raise ProviderError("wikidata: entity response is incomplete")
            linked = {
                value
                for raw in claim_values(entity, "P8729")
                if (value := numeric_id(raw)) is not None
            }
            if linked != {title.anilist_id}:
                status = "ambiguous" if title.anilist_id in linked else "missing"
                result[title.id] = SourceResult(
                    mappings=self._empty(status, (qid,) if status == "ambiguous" else ())
                )
                continue

            mappings: dict[str, Identifier] = {"wikidata": Identifier.of([qid])}
            for provider, prop in WIKIDATA_FIELDS.items():
                ids: list[str] = []
                for raw in claim_values(entity, prop):
                    ids.extend(normalize_ids(provider, raw))
                mappings[provider] = Identifier.of(ids)
            result[title.id] = SourceResult(
                mappings=mappings,
                metadata=self._metadata(qid, entity, labels),
            )
        return result

    @staticmethod
    def _empty(status: str, candidates: tuple[str, ...]) -> dict[str, Identifier]:
        mappings = {"wikidata": Identifier(status, None, candidates)}
        # An unresolved Wikidata entity supplies no identifiers. Fribb may still
        # provide an independent, unambiguous mapping for the same AniList ID.
        for provider in WIKIDATA_FIELDS:
            mappings[provider] = Identifier("missing")
        return mappings

    async def _entities(self, ids: list[str], props: str) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for start in range(0, len(ids), 50):
            chunk = ids[start : start + 50]
            payload = await self._http.json(
                WIKIDATA_API,
                params={
                    "action": "wbgetentities",
                    "ids": "|".join(chunk),
                    "props": props,
                    "languages": "uk|en|ja|mul",
                    "format": "json",
                },
                accept="application/json",
            )
            body = as_dict(payload)
            entities = body.get("entities")
            if body.get("error") or not isinstance(entities, dict):
                raise ProviderError("wikidata: unusable entity response")
            for qid, entity in entities.items():
                if isinstance(entity, dict) and "missing" not in entity:
                    result[qid] = entity
        return result

    @staticmethod
    def _date(entity: dict[str, Any], prop: str) -> str | None:
        statements = claims(entity, prop)
        if prop == "P577":
            japanese = []
            for statement in statements:
                places = as_list(as_dict(statement.get("qualifiers")).get("P291"))
                for place in places:
                    value = as_dict(as_dict(place).get("datavalue")).get("value")
                    if as_dict(value).get("id") == "Q17":
                        japanese.append(statement)
            if japanese:
                statements = japanese
            else:
                # A foreign release date is not necessarily the original premiere.
                statements = [
                    statement
                    for statement in statements
                    if not as_dict(statement.get("qualifiers")).get("P291")
                ]
        dates = unique([wikidata_time(claim_value(statement)) for statement in statements])
        return dates[0] if len(dates) == 1 else None

    def _metadata(
        self,
        qid: str,
        entity: dict[str, Any],
        labels: dict[str, dict[str, Any]],
    ) -> Metadata:
        metadata = Metadata(qid, source_url("wikidata", qid) or "")
        metadata.put("title", label(entity, "en") or best_label(entity))
        metadata.put("title_uk", label(entity, "uk"))
        metadata.put("title_native", label(entity, "ja"))

        genres = [best_label(labels.get(item, {})) for item in entity_ids(entity, "P136")[:20]]
        metadata.put("genres", unique(genres))

        companies: list[dict[str, str]] = []
        for prop, role in (
            ("P272", "Виробництво"),
            ("P123", "Видавець"),
            ("P449", "Телеканал"),
        ):
            for item in entity_ids(entity, prop)[:20]:
                name = best_label(labels.get(item, {}))
                if name:
                    companies.append({"name": name, "role": role})
        metadata.put("companies", unique(companies))

        metadata.put(
            "start_date",
            self._date(entity, "P580") or self._date(entity, "P577"),
        )
        metadata.put("end_date", self._date(entity, "P582"))

        counts: list[int] = []
        for value in claim_values(entity, "P1113"):
            amount = as_dict(value).get("amount")
            if isinstance(amount, str) and re.fullmatch(r"\+?[0-9]{1,9}", amount):
                count = integer(amount.lstrip("+"), 1)
                if count is not None:
                    counts.append(count)
        distinct = unique(counts)
        if len(distinct) == 1:
            metadata.put("episodes", distinct[0])
        return metadata
