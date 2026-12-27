"""Read cross-references from Wikidata entities already linked to AniList."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from mvs_index.collection.errors import ProviderError
from mvs_index.sources.domain import TrackedTitle, as_dict, numeric_id
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_domain import JapaneseLinks, media_wiki_error, original
from mvs_index.sources.mapping import WIKIDATA_API, claim_values


class WikidataJapaneseLinks:
    """Shared, cached lookup used by both Japanese collectors."""

    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http
        self._cache: dict[tuple[str, str], tuple[datetime, JapaneseLinks]] = {}

    async def load(self, titles: list[TrackedTitle], now: datetime) -> dict[int, JapaneseLinks]:
        result: dict[int, JapaneseLinks] = {}
        pending: dict[str, list[TrackedTitle]] = {}
        for title in titles:
            identifier = title.identifiers.get("wikidata")
            if identifier is not None and identifier.status == "ambiguous":
                result[title.id] = JapaneseLinks(ambiguous=True)
                continue
            qid = title.identifier("wikidata")
            if not qid or not title.anilist_id or not re.fullmatch(r"Q[1-9][0-9]*", qid):
                result[title.id] = JapaneseLinks()
                continue
            cached = self._cache.get((qid, title.anilist_id))
            if cached is not None and now - cached[0] < timedelta(days=1):
                result[title.id] = cached[1]
            else:
                pending.setdefault(qid, []).append(title)

        ids = sorted(pending)
        for start in range(0, len(ids), 50):
            chunk = ids[start : start + 50]
            payload = media_wiki_error(
                "wikidata",
                await self._http.json(
                    WIKIDATA_API,
                    params={
                        "action": "wbgetentities",
                        "ids": "|".join(chunk),
                        "props": "labels|claims|sitelinks",
                        "languages": "ja",
                        "sitefilter": "jawiki",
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
                entity = as_dict(entities.get(qid))
                for title in pending[qid]:
                    linked = {
                        value
                        for raw in claim_values(entity, "P8729")
                        if (value := numeric_id(raw)) is not None
                    }
                    if not entity or "missing" in entity:
                        raise ProviderError("wikidata: entity response is incomplete")
                    if linked != {title.anilist_id}:
                        links = JapaneseLinks(ambiguous=bool(title.anilist_id in linked))
                    else:
                        madb = tuple(
                            sorted(
                                {
                                    value
                                    for value in claim_values(entity, "P7886")
                                    if isinstance(value, str)
                                    and re.fullmatch(r"[A-Z][0-9]{1,18}", value)
                                }
                            )
                        )
                        sitelink = as_dict(as_dict(entity.get("sitelinks")).get("jawiki"))
                        links = JapaneseLinks(
                            wikidata_id=qid,
                            madb_ids=madb,
                            wikipedia_title=original(sitelink.get("title")),
                            japanese_title=original(
                                as_dict(as_dict(entity.get("labels")).get("ja")).get("value")
                            ),
                        )
                    result[title.id] = links
                    self._cache[(qid, title.anilist_id or "")] = (now, links)
        if len(self._cache) > 5000:
            self._cache = {
                key: value
                for key, value in self._cache.items()
                if now - value[0] < timedelta(days=1)
            }
            if len(self._cache) > 5000:
                self._cache.clear()
        return result
