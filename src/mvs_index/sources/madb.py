"""Media Arts Database collection through its official SPARQL endpoint and datasets."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import time
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import urlparse

from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.errors import HttpRateLimitError, ProviderError
from mvs_index.sources.base import FetchContext, SourceProvider, SourceResult
from mvs_index.sources.domain import WEEK, TrackedTitle, as_dict, as_list, retry_after, utc
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_domain import (
    JapaneseLinks,
    JapaneseMatch,
    JapaneseRecord,
    TitleMatcher,
    distinct,
    japanese_mapping_key,
    normalize,
    original,
    short_excerpt,
    title_names,
    year_of,
)

logger = logging.getLogger(__name__)

BASE = "https://mediaarts-db.artmuseums.go.jp/"
SPARQL_URL = BASE + "sparql"
RELEASE_URL = "https://api.github.com/repos/mediaarts-db/dataset/releases/latest"
DATASETS = ("207", "208", "210", "205")
SCHEMA = "https://schema.org/"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
MA = BASE + "data/property#"
DCTERMS = "http://purl.org/dc/terms/"

FIELDS = {
    RDF_TYPE: "@type",
    LABEL: "rdfs:label",
    SCHEMA + "name": "schema:name",
    SCHEMA + "alternativeHeadline": "schema:alternativeHeadline",
    SCHEMA + "creator": "schema:creator",
    DCTERMS + "creator": "dcterms:creator",
    MA + "originalWorkCreator": "ma:originalWorkCreator",
    SCHEMA + "contributor": "schema:contributor",
    SCHEMA + "publisher": "schema:publisher",
    SCHEMA + "description": "schema:description",
    SCHEMA + "startDate": "schema:startDate",
    SCHEMA + "datePublished": "schema:datePublished",
    SCHEMA + "isPartOf": "schema:isPartOf",
}

TYPES = {
    "AnimationTVRegularSeries": ("TV", "TV_SHORT", "ONA"),
    "AnimationTVSpecialSeries": ("TV", "TV_SHORT", "SPECIAL"),
    "AnimationMovieSeries": ("MOVIE",),
    "AnimationMovie": ("MOVIE",),
    "AnimationVideoPackageSeries": ("OVA", "ONA", "SPECIAL"),
}
PRIMARY_TYPES = (
    "AnimationTVRegularSeries",
    "AnimationTVSpecialSeries",
    "AnimationMovieSeries",
    "AnimationMovie",
)
CREATOR_ROLES = {"原作", "原作者", "作者", "監督", "総監督", "演出", "シリーズ構成"}
MAX_SUBJECTS = 300


class JapaneseLinkProvider(Protocol):
    async def load(self, titles: list[TrackedTitle], now: datetime) -> dict[int, JapaneseLinks]: ...


def madb_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    for prefix in (BASE + "id/", "https://mediaarts-db.bunka.go.jp/id/"):
        if value.startswith(prefix):
            value = value[len(prefix) :]
            break
    return value if re.fullmatch(r"[A-Z][0-9]{1,18}", value) else None


def values(raw: dict[str, Any], key: str, *, readings: bool | None = None) -> list[str]:
    value = raw.get(key)
    items = value if isinstance(value, list) else [value]
    result: list[str | None] = []
    for item in items:
        language = ""
        if isinstance(item, dict):
            language = str(item.get("@language") or "")
            item = item.get("@value", item.get("@id"))
        if readings is True and language != "ja-hrkt":
            continue
        if readings is False and language == "ja-hrkt":
            continue
        result.append(original(item))
    return distinct(result)


def record_type(raw: dict[str, Any]) -> str:
    for value in values(raw, "@type"):
        name = value.rsplit("#", 1)[-1].rsplit(":", 1)[-1]
        if name in TYPES:
            return name
    return ""


def split_credits(value: str) -> list[str]:
    return distinct([part.strip() for part in re.split(r"\s*[／]\s*|\n", value)])


def creator_credits(raw: dict[str, Any]) -> list[str]:
    result: list[str | None] = []
    for key in ("ma:originalWorkCreator", "schema:creator", "dcterms:creator"):
        for value in values(raw, key):
            result.extend(split_credits(value))
    for value in values(raw, "schema:contributor"):
        role = ""
        for part in split_credits(value):
            match = re.match(r"[\[［【]([^\]］】]+)[\]］】]\s*(.*)", part)
            if match:
                role, name = match.group(1).strip(), match.group(2).strip()
                if role in CREATOR_ROLES and name:
                    result.append(part)
            elif role in CREATOR_ROLES:
                result.append(part)
    return distinct(result)


def parse_record(raw: dict[str, Any]) -> JapaneseRecord | None:
    identifier = madb_id(raw.get("@id"))
    kind = record_type(raw)
    if identifier is None or not kind:
        return None
    labels = values(raw, "rdfs:label", readings=False)
    names = values(raw, "schema:name", readings=False)
    titles = distinct([*labels, *names])
    if not titles:
        return None
    readings = values(raw, "schema:name", readings=True)
    alternatives = values(raw, "schema:alternativeHeadline")
    publishers: list[str | None] = []
    for value in values(raw, "schema:publisher"):
        publishers.extend(split_credits(value))
    descriptions = values(raw, "schema:description")
    dates = values(raw, "schema:startDate") or values(raw, "schema:datePublished")
    return JapaneseRecord(
        external_id=identifier,
        url=f"{BASE}id/{identifier}",
        titles=titles,
        creators=creator_credits(raw),
        publishers=distinct(publishers),
        description=short_excerpt(next(iter(descriptions), None)),
        original={"madb": raw},
        aliases=distinct([*readings, *alternatives]),
        formats=TYPES[kind],
        year=year_of(next(iter(dates), None)),
    )


def clean_raw(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep only relevant fields and remove NUL characters recursively."""

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return value.replace("\x00", "")
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, dict):
            return {str(key): clean(item) for key, item in value.items()}
        return value

    return {
        key: clean(value) for key, value in raw.items() if key == "@id" or key in FIELDS.values()
    }


class MadbDatasetReader:
    """Download and cache the official anime collection datasets."""

    def __init__(
        self,
        http: SourceHttpClient,
        *,
        clock: Clock | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http
        self._clock = clock or SystemClock()
        self._monotonic = monotonic
        self._records: dict[str, dict[str, Any]] | None = None
        self._loaded_at: datetime | None = None
        self._retry_at: float | None = None
        self._blocked_error: ProviderError | None = None
        self.version: str | None = None

    async def load(self, now: datetime) -> dict[str, dict[str, Any]]:
        if (
            self._records is not None
            and self._loaded_at is not None
            and now - self._loaded_at < WEEK
        ):
            return self._records
        if (
            self._retry_at is not None
            and self._blocked_error is not None
            and self._monotonic() < self._retry_at
        ):
            raise self._blocked_error
        try:
            records = await self._download()
        except ProviderError as exc:
            if isinstance(exc, HttpRateLimitError) or exc.status_code == 403:
                # Start the pause when the failure occurs, which can be well after the batch began.
                self._blocked_error = exc
                delay = self._cooldown(exc, self._clock.now())
                self._retry_at = self._monotonic() + delay.total_seconds()
            raise
        self._records = records[0]
        self._loaded_at = now
        self.version = records[1]
        self._retry_at = None
        self._blocked_error = None
        return self._records

    @staticmethod
    def _cooldown(exc: ProviderError, now: datetime) -> timedelta:
        requested: list[timedelta] = []
        after = retry_after(exc.retry_after, utc(now))
        if after is not None:
            requested.append(after)
        if exc.rate_reset:
            try:
                reset = datetime.fromtimestamp(float(exc.rate_reset), UTC)
                requested.append(max(timedelta(0), reset - utc(now)))
            except (ValueError, OverflowError, OSError):
                pass
        if requested:
            return max(max(requested), timedelta(minutes=1))
        return timedelta(hours=1)

    async def _download(self) -> tuple[dict[str, dict[str, Any]], str]:
        release = as_dict(await self._http.json(RELEASE_URL, accept="application/vnd.github+json"))
        version = release.get("tag_name")
        if not isinstance(version, str) or not version:
            raise ProviderError("madb: unusable dataset release")
        assets = {
            asset.get("name"): asset.get("browser_download_url")
            for asset in as_list(release.get("assets"))
            if isinstance(asset, dict)
        }
        records: dict[str, dict[str, Any]] = {}
        for dataset in DATASETS:
            url = assets.get(f"metadata{dataset}_json.zip")
            if not isinstance(url, str):
                raise ProviderError("madb: anime dataset is missing from the release")
            parsed = urlparse(url)
            if (
                parsed.scheme != "https"
                or parsed.hostname != "github.com"
                or not parsed.path.startswith("/mediaarts-db/dataset/releases/download/")
            ):
                raise ProviderError("madb: unexpected dataset location")
            data = await self._http.get(url, follow_redirects=True, max_bytes=30_000_000)
            records.update(await asyncio.to_thread(self.parse, data))
        return records, version

    @staticmethod
    def parse(data: bytes) -> dict[str, dict[str, Any]]:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                files = [item for item in archive.infolist() if item.filename.endswith(".json")]
                if not files or sum(item.file_size for item in files) > 100_000_000:
                    raise ProviderError("madb: unusable dataset archive")
                result: dict[str, dict[str, Any]] = {}
                for item in files:
                    payload = json.loads(archive.read(item))
                    graph = as_dict(payload).get("@graph")
                    if not isinstance(graph, list):
                        raise ProviderError("madb: unusable dataset")
                    for entry in graph:
                        if not isinstance(entry, dict):
                            continue
                        identifier = madb_id(entry.get("@id"))
                        if identifier and record_type(entry):
                            result[identifier] = clean_raw(entry)
                return result
        except (zipfile.BadZipFile, ValueError, UnicodeDecodeError, RuntimeError, OSError) as exc:
            if isinstance(exc, ProviderError):
                raise
            raise ProviderError("madb: invalid dataset archive") from None


def literal(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    escaped = "".join(
        f"\\u{ord(char):04X}" if ord(char) < 32 or ord(char) == 127 else char for char in escaped
    )
    return f'"{escaped}"'


class MadbSparqlReader:
    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def fetch(
        self,
        ids: set[str],
        names: list[str],
        types: tuple[str, ...] = PRIMARY_TYPES,
    ) -> dict[str, dict[str, Any]]:
        branches: list[str] = []
        valid_ids = sorted(identifier for identifier in ids if madb_id(identifier) == identifier)
        if valid_ids:
            subjects = " ".join(f"<{BASE}id/{identifier}>" for identifier in valid_ids)
            branches.append(f"{{ VALUES ?s {{ {subjects} }} }}")
        if names:
            literals: list[str] = []
            for name in names:
                base = literal(name)
                literals.extend([base, base + "@en", base + "@ja"])
            branches.append(
                "{ VALUES ?name { "
                + " ".join(literals)
                + " } { ?s schema:name ?name . } UNION { ?s rdfs:label ?name . } "
                "UNION { ?s schema:alternativeHeadline ?name . } }"
            )
        if not branches:
            return {}
        classes = " ".join(f"class:{kind}" for kind in types)
        predicates = " ".join(f"<{predicate}>" for predicate in FIELDS)
        query = f"""
PREFIX schema: <https://schema.org/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX class: <https://mediaarts-db.artmuseums.go.jp/data/class#>
SELECT ?s ?p ?o ?lang WHERE {{
 {{
  SELECT DISTINCT ?s WHERE {{
   {" UNION ".join(branches)}
   ?s a ?type .
   VALUES ?type {{ {classes} }}
  }}
  LIMIT {MAX_SUBJECTS + 1}
 }}
 ?s ?p ?o .
 VALUES ?p {{ {predicates} }}
 BIND(LANG(?o) AS ?lang)
}}
"""
        payload = await self._http.json(
            SPARQL_URL,
            form={"query": query},
            accept="application/sparql-results+json",
        )
        bindings = as_dict(as_dict(payload).get("results")).get("bindings")
        if not isinstance(bindings, list):
            raise ProviderError("madb: unusable SPARQL response")
        records: dict[str, dict[str, Any]] = {}
        for binding in bindings:
            row = as_dict(binding)
            identifier = madb_id(as_dict(row.get("s")).get("value"))
            key = FIELDS.get(str(as_dict(row.get("p")).get("value")))
            obj = as_dict(row.get("o"))
            value = original(obj.get("value"))
            if identifier is None or key is None or value is None:
                continue
            record = records.setdefault(identifier, {"@id": f"{BASE}id/{identifier}"})
            language = as_dict(row.get("lang")).get("value")
            item: Any = value
            if obj.get("type") == "uri":
                item = {"@id": value}
            elif language:
                item = {"@value": value, "@language": language}
            items = record.setdefault(key, [])
            if item not in items:
                items.append(item)
        if len(records) > MAX_SUBJECTS:
            raise ProviderError("madb: SPARQL response contains too many records")
        return records


class MadbCatalog:
    """Combine current SPARQL values with fields from downloadable datasets."""

    def __init__(
        self,
        dataset: dict[str, dict[str, Any]],
        sparql: dict[str, dict[str, Any]],
        version: str | None,
    ) -> None:
        self._dataset = dataset
        self._sparql = sparql
        self._version = version
        self._index: dict[str, set[str]] = {}
        for source in (dataset, sparql):
            for identifier, raw in source.items():
                for key in ("rdfs:label", "schema:name", "schema:alternativeHeadline"):
                    for name in values(raw, key):
                        self._index.setdefault(normalize(name), set()).add(identifier)
        self._children: dict[str, list[str]] = {}
        seen: set[tuple[str, str]] = set()
        for source in (dataset, sparql):
            for identifier, raw in source.items():
                if record_type(raw) == "AnimationMovie":
                    for parent in values(raw, "schema:isPartOf"):
                        parent_id = madb_id(parent)
                        if parent_id and (parent_id, identifier) not in seen:
                            seen.add((parent_id, identifier))
                            self._children.setdefault(parent_id, []).append(identifier)

    def find(self, names: list[str]) -> set[str]:
        result: set[str] = set()
        for name in names:
            result.update(self._index.get(normalize(name), set()))
        return result

    def raw(self, identifier: str) -> dict[str, Any]:
        merged = dict(self._dataset.get(identifier, {}))
        merged.update(self._sparql.get(identifier, {}))
        return merged

    def canonical(self, identifier: str) -> str:
        raw = self.raw(identifier)
        if record_type(raw) != "AnimationMovie":
            return identifier
        for parent in values(raw, "schema:isPartOf"):
            parent_id = madb_id(parent)
            if parent_id is None:
                continue
            parent_raw = self.raw(parent_id)
            if record_type(parent_raw) != "AnimationMovieSeries":
                continue
            children = self._children.get(parent_id, [])
            same_name = {normalize(name) for name in values(raw, "rdfs:label")} & {
                normalize(name) for name in values(parent_raw, "rdfs:label")
            }
            if len(children) == 1 and same_name:
                return parent_id
        return identifier

    def record(self, identifier: str) -> JapaneseRecord | None:
        identifier = self.canonical(identifier)
        raw = self.raw(identifier)
        record = parse_record(raw)
        if record is None:
            return None
        sources: list[dict[str, Any]] = []
        related = [identifier]
        if record_type(raw) == "AnimationMovieSeries":
            children = self._children.get(identifier, [])
            if len(children) == 1 and self.canonical(children[0]) == identifier:
                related.extend(children)
        for item in related:
            for channel, data in (("sparql", self._sparql), ("dataset", self._dataset)):
                if item in data:
                    entry: dict[str, Any] = {
                        "channel": channel,
                        "url": f"{BASE}id/{item}",
                        "data": data[item],
                    }
                    if channel == "dataset" and self._version:
                        entry["version"] = self._version
                    sources.append(entry)
        for child_id in related[1:]:
            child = parse_record(self.raw(child_id))
            if child is not None:
                record.creators = record.creators or child.creators
                record.publishers = record.publishers or child.publishers
                record.description = record.description or child.description
                record.aliases = distinct([*record.aliases, *child.titles, *child.aliases])
        record.original = {"sources": sources}
        return record


class MediaArtsDatabaseProvider(SourceProvider):
    name = "madb"
    batch_size = 10
    refresh_interval = WEEK
    stores_japanese = True

    def __init__(
        self,
        sparql: MadbSparqlReader,
        datasets: MadbDatasetReader,
        links: JapaneseLinkProvider,
        matcher: TitleMatcher | None = None,
    ) -> None:
        self._sparql = sparql
        self._datasets = datasets
        self._links = links
        self._matcher = matcher or TitleMatcher()

    def applicable(self, title: TrackedTitle) -> bool:
        return True

    def mapping_key(self, title: TrackedTitle) -> str:
        return japanese_mapping_key(title)

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        links = await self._links.load(titles, context.now)
        dataset: dict[str, dict[str, Any]] = {}
        dataset_error: ProviderError | None = None
        try:
            dataset = await self._datasets.load(context.now)
        except ProviderError as exc:
            # GitHub hosts the datasets independently of the Media Arts Database SPARQL service.
            if exc.status_code == 401:
                raise
            dataset_error = exc
            logger.warning("madb dataset unavailable; using SPARQL")

        initial = MadbCatalog(dataset, {}, self._datasets.version)
        ids: set[str] = set()
        names: list[str] = []
        video_names: list[str] = []
        video_ids: set[str] = set()
        for title in titles:
            link = links.get(title.id, JapaneseLinks())
            local_names = title_names(title, link)
            ids.update(link.madb_ids)
            found = initial.find(local_names)
            ids.update(found)
            names.extend(local_names)
            if title.format in ("OVA", "ONA") or (
                not link.madb_ids and not found and title.format in (None, "SPECIAL")
            ):
                video_names.extend(local_names)
            video_ids.update(link.madb_ids)

        sparql: dict[str, dict[str, Any]] = {}
        primary_failed = False
        video_failed = False
        try:
            await self._query(ids, distinct(names), PRIMARY_TYPES, sparql)
        except HttpRateLimitError:
            raise
        except ProviderError as exc:
            if exc.status_code in (401, 403) or (dataset_error is not None and not sparql):
                raise
            logger.warning("madb SPARQL unavailable; using available records")
            primary_failed = True

        video_ids = {
            identifier
            for identifier in video_ids
            if identifier not in sparql and identifier not in dataset
        }
        if not primary_failed and (video_names or video_ids):
            videos: dict[str, dict[str, Any]] = {}
            try:
                await self._query(
                    video_ids,
                    distinct(video_names),
                    ("AnimationVideoPackageSeries",),
                    videos,
                )
            except HttpRateLimitError:
                raise
            except ProviderError as exc:
                if exc.status_code in (401, 403):
                    raise
                logger.warning("madb video SPARQL query failed; using available records")
                video_failed = True
            sparql.update(videos)

        catalog = MadbCatalog(dataset, sparql, self._datasets.version)
        result: dict[int, SourceResult] = {}
        for title in titles:
            link = links.get(title.id, JapaneseLinks())
            explicit = tuple(dict.fromkeys(catalog.canonical(item) for item in link.madb_ids))
            candidate_ids = set(explicit)
            candidate_ids.update(
                catalog.canonical(item) for item in catalog.find(title_names(title, link))
            )
            records = [
                record
                for identifier in sorted(candidate_ids)
                if (record := catalog.record(identifier)) is not None
            ]
            primary = [
                record
                for record in records
                if record_type(catalog.raw(record.external_id)) != "AnimationVideoPackageSeries"
            ]
            partial = dataset_error is not None or primary_failed
            if explicit:
                selected = records
                if video_failed and any(identifier in video_ids for identifier in link.madb_ids):
                    partial = True
            else:
                selected = primary
                # Home-video releases are a fallback for titles absent from the main catalog.
                primary_match = self._matcher.match(title, primary, link, ())
                if primary_match.status == "unmatched":
                    video_records = [record for record in records if record not in primary]
                    if video_records:
                        selected = video_records
                    partial = partial or video_failed
            match = self._matcher.match(title, selected, link, explicit)
            if partial and match.status == "matched" and match.reason == "exact_title":
                # A partial view cannot establish that a title match is unique.
                match = JapaneseMatch.ambiguous(match.records, "partial_collection")
            result[title.id] = SourceResult(japanese=match, partial=partial)
        return result

    async def _query(
        self,
        ids: set[str],
        names: list[str],
        types: tuple[str, ...],
        collected: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, dict[str, Any]]:
        # Keep each request bounded and retain completed chunks if a later one fails.
        result: dict[str, dict[str, Any]] = {} if collected is None else collected
        ordered = sorted(ids)
        chunks = max(1, (len(ordered) + 99) // 100, (len(names) + 39) // 40)
        for index in range(chunks):
            chunk_ids = set(ordered[index * 100 : (index + 1) * 100])
            chunk_names = names[index * 40 : (index + 1) * 40]
            if chunk_ids or chunk_names:
                fetched = await self._sparql.fetch(chunk_ids, chunk_names, types)
                for identifier, raw in fetched.items():
                    result.setdefault(identifier, {}).update(raw)
        return result
