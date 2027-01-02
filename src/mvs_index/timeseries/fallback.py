"""Fallback franchise mapping for titles without a direct Wikidata ID."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections import defaultdict
from collections.abc import Iterable

from mvs_index.collection.anilist import ANILIST_URL
from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import JsonPoster
from mvs_index.sources.domain import TrackedTitle, as_dict, as_list, numeric_id
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_domain import media_wiki_error
from mvs_index.sources.mapping import WIKIDATA_FIELDS, WIKIDATA_SPARQL, normalize_ids
from mvs_index.timeseries.franchises import Franchise, FranchiseMapper

SEASON_IDS = ("mal", "ann", "anidb", "kitsu", "tmdb_movie")
SERIES_IDS = ("tvdb", "imdb", "tmdb_tv")
MAX_HOPS = 8
QID = re.compile(r"Q[1-9][0-9]*")
RELATIONS = """query ($ids: [Int]) { Page(perPage: 50) { media(id_in: $ids, type: ANIME) {
  id relations { edges { relationType node { id type } } } } } }"""

Key = tuple[str, str]
Relations = tuple[tuple[str, ...], tuple[str, ...]]  # prequels, source manga


def _chunks(items: list, size: int):
    for start in range(0, len(items), size):
        yield items[start : start + size]


class AniListRelations:
    def __init__(self, poster: JsonPoster, interval_seconds: float = 0.0) -> None:
        self._poster = poster
        self._interval = interval_seconds
        self._last: float | None = None
        self._cache: dict[str, Relations] = {}

    def clear(self) -> None:
        self._cache.clear()

    async def load(self, ids: Iterable[str]) -> dict[str, Relations]:
        wanted = sorted(set(ids), key=int)
        for chunk in _chunks([i for i in wanted if i not in self._cache], 50):
            if self._last is not None:
                await asyncio.sleep(max(0.0, self._last + self._interval - time.monotonic()))
            try:
                raw = await self._poster.post_json(
                    ANILIST_URL, {"query": RELATIONS, "variables": {"ids": [int(i) for i in chunk]}}
                )
            finally:
                self._last = time.monotonic()
            try:
                body = as_dict(json.loads(raw))
            except ValueError:
                raise ProviderError("anilist: invalid JSON") from None
            media = as_dict(as_dict(body.get("data")).get("Page")).get("media")
            if body.get("errors") or not isinstance(media, list):
                raise ProviderError("anilist: unusable relations response")
            self._cache.update(dict.fromkeys(chunk, ((), ())))
            for item in map(as_dict, media):
                prequels, sources = [], []
                for edge in map(as_dict, as_list(as_dict(item.get("relations")).get("edges"))):
                    node = as_dict(edge.get("node"))
                    target, kind = numeric_id(node.get("id")), edge.get("relationType")
                    if target is None:
                        continue
                    if kind == "PREQUEL" and node.get("type") == "ANIME":
                        prequels.append(target)
                    elif kind in ("ADAPTATION", "SOURCE") and node.get("type") == "MANGA":
                        sources.append(target)
                self._cache[str(item.get("id"))] = (tuple(prequels), tuple(sources))
        return {i: self._cache[i] for i in wanted}


def _stored(title: TrackedTitle, providers: tuple[str, ...]) -> set[Key]:
    keys = set()
    for provider in providers:
        found = title.identifiers.get(provider)
        if found is not None and found.status in ("resolved", "ambiguous"):
            values = normalize_ids(provider, [*found.candidates, found.value])
            keys.update((WIKIDATA_FIELDS[provider], v) for v in values)
    return keys


def choose(results: list[Franchise]) -> Franchise | None:
    """One franchise with articles, an ambiguous stop, or None to try the next step."""
    for result in results:
        if result.status == "ambiguous":
            return result
    mapped = {r.root: r for r in results if r.status == "mapped"}
    if len(mapped) > 1:
        return Franchise("ambiguous", reason="conflicting_franchises")
    return next(iter(mapped.values()), None)


class FallbackMapper:
    def __init__(
        self, http: SourceHttpClient, mapper: FranchiseMapper, relations: AniListRelations
    ) -> None:
        self._http = http
        self._mapper = mapper
        self._relations = relations
        self._resolved: dict[str, Franchise] = {}

    async def _lookup(self, keys: set[Key]) -> dict[Key, set[str]]:
        found: dict[Key, set[str]] = defaultdict(set)
        for chunk in _chunks(sorted(keys), 200):
            values = " ".join(f'(wdt:{p} "{v}")' for p, v in chunk)
            query = f"SELECT ?item ?p ?v WHERE {{ VALUES (?p ?v) {{ {values} }} ?item ?p ?v . }}"
            payload = await self._http.json(
                WIKIDATA_SPARQL,
                form={"query": query, "format": "json"},
                accept="application/sparql-results+json",
            )
            bindings = as_dict(as_dict(payload).get("results")).get("bindings")
            if not isinstance(bindings, list):
                raise ProviderError("wikidata: unusable search response")
            for b in map(as_dict, bindings):
                item, prop, value = (
                    str(as_dict(b.get(k)).get("value", "")) for k in ("item", "p", "v")
                )
                key, qid = (prop.rsplit("/", 1)[-1], value), item.rsplit("/", 1)[-1]
                if key in keys and QID.fullmatch(qid):
                    found[key].add(qid)
        return found

    async def _by_keys(self, wanted: dict[int, set[Key]]) -> dict[int, set[str]]:
        found = await self._lookup(set().union(*wanted.values()))
        return {t: {q for k in keys for q in found.get(k, ())} for t, keys in wanted.items()}

    async def _prequels(self, titles: list[TrackedTitle]) -> dict[int, set[str]]:
        """Follow each title's prequels to the nearest ones known to Wikidata."""
        frontier = {t.id: {t.anilist_id} for t in titles if t.anilist_id}
        seen = {t: set(ids) for t, ids in frontier.items()}
        result: dict[int, set[str]] = {}
        for _ in range(MAX_HOPS):
            if not frontier:
                break
            relations = await self._relations.load(set().union(*frontier.values()))
            frontier = {
                t: {p for i in ids for p in relations[i][0]} - seen[t]
                for t, ids in frontier.items()
            }
            frontier = {t: ids for t, ids in frontier.items() if ids}
            hits = await self._by_keys(
                {t: {("P8729", i) for i in ids} for t, ids in frontier.items()}
            )
            for t, ids in list(frontier.items()):
                seen[t] |= ids
                if hits[t]:
                    result[t] = hits[t]
                    del frontier[t]
        return result

    async def _sources(self, titles: list[TrackedTitle]) -> dict[int, set[str]]:
        relations = await self._relations.load(t.anilist_id for t in titles if t.anilist_id)
        return await self._by_keys(
            {
                t.id: {("P8731", i) for i in relations[t.anilist_id][1]}
                for t in titles
                if t.anilist_id
            }
        )

    async def _pages(self, pages: dict[int, str]) -> dict[int, set[str]]:
        items: dict[str, str] = {}
        for chunk in _chunks(sorted(set(pages.values())), 50):
            payload = media_wiki_error(
                "wikipedia",
                await self._http.json(
                    "https://ja.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "prop": "pageprops",
                        "ppprop": "wikibase_item",
                        "pageids": "|".join(chunk),
                        "format": "json",
                        "formatversion": 2,
                    },
                    accept="application/json",
                ),
            )
            for page in map(as_dict, as_list(as_dict(payload.get("query")).get("pages"))):
                qid = as_dict(page.get("pageprops")).get("wikibase_item")
                if isinstance(qid, str) and QID.fullmatch(qid):
                    items[str(page.get("pageid"))] = qid
        return {t: {items[p]} for t, p in pages.items() if p in items}

    async def _settle(
        self,
        method: str,
        candidates: dict[int, set[str]],
        left: dict[int, TrackedTitle],
        out: dict[int, tuple[Franchise, str]],
    ) -> None:
        new = set().union(*candidates.values()) - self._resolved.keys()
        if new:
            self._resolved.update(await self._mapper.map(new))
        for t, qids in candidates.items():
            result = choose([self._resolved[q] for q in sorted(qids)])
            if result is not None:
                out[t] = (result, method)
                del left[t]

    async def map(
        self, titles: list[TrackedTitle], pages: dict[int, str]
    ) -> dict[int, tuple[Franchise, str]]:
        self._resolved = {}
        self._relations.clear()
        left = {t.id: t for t in titles}
        out: dict[int, tuple[Franchise, str]] = {}

        shared = {}
        for t in titles:
            found = t.identifiers.get("wikidata")
            if found is not None and found.status == "ambiguous":
                shared[t.id] = {q for q in found.candidates if QID.fullmatch(q)}
        await self._settle("shared_anilist_id", shared, left, out)
        await self._settle(
            "season_id",
            await self._by_keys({t: _stored(v, SEASON_IDS) for t, v in left.items()}),
            left,
            out,
        )
        await self._settle("prequel", await self._prequels(list(left.values())), left, out)
        await self._settle("source_work", await self._sources(list(left.values())), left, out)
        await self._settle(
            "series_id",
            await self._by_keys({t: _stored(v, SERIES_IDS) for t, v in left.items()}),
            left,
            out,
        )
        await self._settle(
            "jawikipedia",
            await self._pages({t: p for t, p in pages.items() if t in left}),
            left,
            out,
        )
        return out
