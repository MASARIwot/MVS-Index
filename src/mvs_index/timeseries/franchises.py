"""Find one Wikidata franchise root per title and its Wikipedia articles."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from mvs_index.collection.errors import ProviderError
from mvs_index.sources.domain import as_dict
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_domain import media_wiki_error
from mvs_index.sources.mapping import WIKIDATA_API, claim_values, entity_ids, label

LANGUAGES = ("ja", "uk", "de", "it", "pl")
# Upward links in priority order: part of series, based on, media franchise, follows.
# The source work comes before the franchise so it can stand in for an article-less franchise.
UPWARD = ("P179", "P144", "P8345", "P155")
MAX_STEPS = 8
MAX_DERIVATIVES = 40
# Umbrella franchises whose Japanese article is a list of works.
REVIEW_ROOTS = frozenset({"Q732120"})  # Gundam
BATCH = 25
# Sitelinks to redirects would count only visits through the redirect.
REDIRECT_BADGES = frozenset({"Q70893996", "Q70894304"})

# Works and franchises only. Program blocks, publishers and characters are excluded.
WORK_TYPES = frozenset(
    {
        "Q63952888",  # anime television series
        "Q100269041",  # anime television series season
        "Q125354488",  # animated television season
        "Q61704031",  # web series season
        "Q117467246",  # animated television series
        "Q117467240",  # animated web series
        "Q581714",  # animated series
        "Q113671041",  # original net animation series
        "Q1047299",  # original net animation
        "Q220898",  # original video animation
        "Q20650540",  # anime film
        "Q29982285",  # anime film series
        "Q202866",  # animated film
        "Q21198342",  # manga series
        "Q8274",  # manga
        "Q865484",  # yonkoma
        "Q213369",  # webcomic
        "Q7978994",  # webtoon
        "Q74262765",  # manhwa series
        "Q137637896",  # manhua series
        "Q14406742",  # comic book series
        "Q104213567",  # light novel series
        "Q747381",  # light novel
        "Q1667921",  # novel series
        "Q277759",  # book series
        "Q7725634",  # literary work
        "Q8261",  # novel
        "Q196600",  # media franchise
        "Q18591554",  # media mix
        "Q7889",  # video game
        "Q7058673",  # video game series
        "Q689445",  # visual novel
        "Q57663626",  # toy line
    }
)

SEASONS = frozenset({"Q100269041", "Q125354488", "Q61704031"})
COMICS = frozenset(
    {"Q21198342", "Q8274", "Q865484", "Q213369", "Q7978994", "Q74262765", "Q137637896", "Q14406742"}
)
PROSE = frozenset({"Q104213567", "Q747381", "Q1667921", "Q277759", "Q7725634", "Q8261"})

# Folklore and premodern classics are not the franchise of a modern adaptation.
FOLKLORE = frozenset({"Q1221280", "Q699", "Q44342", "Q12827256", "Q11385322"})
PREMODERN_BEFORE = 1800


def _year(entity: dict[str, Any]) -> int | None:
    years = []
    for prop in ("P577", "P571", "P580"):
        for value in claim_values(entity, prop):
            match = re.match(r"([+-])(\d+)-", str(as_dict(value).get("time", "")))
            if match:
                years.append(int(match[1] + match[2]))
    return min(years, default=None)


@dataclass(frozen=True)
class Node:
    qid: str
    label: str
    types: frozenset[str]
    up: tuple[tuple[str, ...], ...]
    articles: dict[str, str]
    derivatives: int = 0
    traditional: bool = False

    @classmethod
    def parse(cls, qid: str, entity: dict[str, Any]) -> Node:
        links = as_dict(entity.get("sitelinks"))
        year = _year(entity)
        kinds = {q for p in ("P31", "P136", "P7937") for q in entity_ids(entity, p)}
        articles = {}
        for language in LANGUAGES:
            link = as_dict(links.get(f"{language}wiki"))
            title = link.get("title")
            if REDIRECT_BADGES.intersection(link.get("badges") or ()):
                continue
            if isinstance(title, str) and title:
                articles[language] = title
        return cls(
            qid,
            label(entity, "en") or label(entity, "mul") or label(entity, "ja") or qid,
            frozenset(entity_ids(entity, "P31")),
            tuple(tuple(entity_ids(entity, prop)) for prop in UPWARD),
            articles,
            len(entity_ids(entity, "P4969")),
            bool(kinds & FOLKLORE) or (year is not None and year < PREMODERN_BEFORE),
        )


@dataclass(frozen=True)
class Franchise:
    status: str  # mapped, ambiguous, no_mapping, not_in_source
    root: str | None = None
    label: str | None = None
    reason: str | None = None
    articles: dict[str, str] = field(default_factory=dict)


def _followable(prop: str, node: Node, parent: Node) -> bool:
    if not parent.types & WORK_TYPES:
        return False
    if prop == "P144" and parent.traditional:
        return False
    # A comic based on another comic, or prose on other prose, is usually a separate spin-off.
    return prop != "P144" or not any(
        node.types & medium and parent.types & medium for medium in (COMICS, PROSE)
    )


def resolve(start: str, nodes: dict[str, Node]) -> Franchise:
    if start not in nodes:
        return Franchise("no_mapping", reason="entity_missing")
    path = [start]
    while True:
        node = nodes[path[-1]]
        parents: list[str] = []
        options = [(prop, node, group) for prop, group in zip(UPWARD, node.up, strict=True)]
        # A source work may omit the franchise that an earlier node on the path names.
        options += [("P8345", nodes[qid], nodes[qid].up[2]) for qid in reversed(path[:-1])]
        for prop, child, group in options:
            parents = [
                qid
                for qid in group
                if qid not in path and qid in nodes and _followable(prop, child, nodes[qid])
            ]
            if parents:
                break
        if not parents:
            break
        if len(parents) > 1:
            return Franchise("ambiguous", node.qid, node.label, "several_parents")
        if len(path) > MAX_STEPS:
            return Franchise("ambiguous", node.qid, node.label, "path_too_long")
        path.append(parents[0])
    if node.qid in REVIEW_ROOTS:
        return Franchise("ambiguous", node.qid, node.label, "umbrella_franchise")
    if node.derivatives > MAX_DERIVATIVES:
        return Franchise("ambiguous", node.qid, node.label, "too_many_derivatives")
    if node.articles:
        return Franchise("mapped", node.qid, node.label, None, dict(node.articles))
    # All languages still come from a single entity: the highest work on the path.
    for qid in reversed(path[:-1]):
        work = nodes[qid]
        if work.articles and not work.types & SEASONS:
            return Franchise("mapped", node.qid, node.label, "source_work", dict(work.articles))
    return Franchise("not_in_source", node.qid, node.label, "no_articles")


class FranchiseMapper:
    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def _load(self, ids: Iterable[str], nodes: dict[str, Node]) -> None:
        wanted = sorted(set(ids) - nodes.keys())
        for offset in range(0, len(wanted), BATCH):
            chunk = wanted[offset : offset + BATCH]
            payload = media_wiki_error(
                "wikidata",
                await self._http.json(
                    WIKIDATA_API,
                    params={
                        "action": "wbgetentities",
                        "ids": "|".join(chunk),
                        "props": "labels|claims|sitelinks",
                        "languages": "en|mul|ja",
                        "sitefilter": "|".join(f"{lang}wiki" for lang in LANGUAGES),
                        "format": "json",
                        "maxlag": 5,
                    },
                    accept="application/json",
                ),
            )
            entities = payload.get("entities")
            if not isinstance(entities, dict):
                raise ProviderError("wikidata: unusable entity response")
            for qid in chunk:
                entity = entities.get(qid)
                if not isinstance(entity, dict):
                    raise ProviderError("wikidata: entity response is incomplete")
                if "missing" not in entity:
                    nodes[qid] = Node.parse(qid, entity)

    async def map(self, starts: Iterable[str]) -> dict[str, Franchise]:
        starts = set(starts)
        nodes: dict[str, Node] = {}
        frontier = starts
        for _ in range(MAX_STEPS + 2):
            await self._load(frontier, nodes)
            frontier = {
                parent
                for qid in frontier
                if qid in nodes
                for group in nodes[qid].up
                for parent in group
            } - nodes.keys()
            if not frontier:
                break
        return {qid: resolve(qid, nodes) for qid in starts}
