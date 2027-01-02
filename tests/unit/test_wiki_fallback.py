import asyncio
import json
import re
from dataclasses import replace
from urllib.parse import parse_qs

import httpx

from mvs_index.sources.domain import Identifier, TrackedTitle
from mvs_index.sources.http import SourceHttpClient
from mvs_index.timeseries import fallback
from mvs_index.timeseries.franchises import Franchise, Node, resolve
from tests.unit.test_franchises import ANIME, graph, node

INDEX = {("P4086", "50"): "Q50", ("P8729", "100"): "Q100", ("P8731", "200"): "Q200"}
INDEX[("P4835", "60")] = "Q60"
RELATIONS = {
    2: [("PREQUEL", 99, "ANIME")],
    99: [("PREQUEL", 100, "ANIME"), ("PREQUEL", 2, "ANIME")],
    3: [("ADAPTATION", 200, "MANGA")],
}


class Poster:
    def __init__(self):
        self.calls = 0

    async def post_json(self, url, body):
        self.calls += 1
        media = [
            {
                "id": i,
                "relations": {
                    "edges": [
                        {"relationType": r, "node": {"id": n, "type": k}}
                        for r, n, k in RELATIONS.get(i, [])
                    ]
                },
            }
            for i in body["variables"]["ids"]
        ]
        return json.dumps({"data": {"Page": {"media": media}}})


class Mapper:
    async def map(self, starts):
        out = {q: Franchise("mapped", q, q, None, {"ja": q}) for q in starts}
        if "Q7" in out:
            out["Q7"] = Franchise("not_in_source")
        return out


def handle(request):
    if request.url.host == "ja.wikipedia.org":
        page = {"pageid": 9, "pageprops": {"wikibase_item": "Q90"}}
        return httpx.Response(200, json={"query": {"pages": [page]}})
    query = parse_qs(request.content.decode())["query"][0]
    rows = [
        {
            k: {"value": v}
            for k, v in (("item", f"x/{INDEX[key]}"), ("p", f"x/{key[0]}"), ("v", key[1]))
        }
        for key in re.findall(r'wdt:(P\d+) "(\w+)"', query)
        if key in INDEX
    ]
    return httpx.Response(200, json={"results": {"bindings": rows}})


def title(i, **ids):
    return TrackedTitle(
        i, str(i), str(i), "t", "t", identifiers={k: Identifier.of(v) for k, v in ids.items()}
    )


def test_fallback_chain_order_and_conflicts():
    http = SourceHttpClient(
        "wikipedia",
        {"query.wikidata.org", "ja.wikipedia.org"},
        interval_seconds=0,
        transport=httpx.MockTransport(handle),
    )
    titles = [
        title(1, wikidata=["Q7", "Q8"]),
        title(2, tvdb=["60"]),
        title(3),
        title(4, mal=["50"]),
        title(5, tvdb=["60"]),
        title(6),
        title(7, wikidata=["Q8", "Q9"], mal=["50"]),
        title(8),
    ]
    mapper = fallback.FallbackMapper(http, Mapper(), fallback.AniListRelations(Poster()))
    out = asyncio.run(mapper.map(titles, {6: "9", 7: "9"}))
    assert {t: (f.root, m) for t, (f, m) in out.items()} == {
        1: ("Q8", "shared_anilist_id"),
        2: ("Q100", "prequel"),
        3: ("Q200", "source_work"),
        4: ("Q50", "season_id"),
        5: ("Q60", "series_id"),
        6: ("Q90", "jawikipedia"),
        7: (None, "shared_anilist_id"),
    }


def test_relations_are_batched_and_paced(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(fallback.asyncio, "sleep", sleep)
    poster = Poster()
    asyncio.run(fallback.AniListRelations(poster, 3).load(str(i) for i in range(1, 61)))
    assert poster.calls == 2 and len(waits) == 1 and 2 < waits[0] <= 3


def claim(value):
    return [{"mainsnak": {"snaktype": "value", "datavalue": {"value": value}}}]


def test_folklore_and_premodern_works_are_not_roots():
    def parse(**claims):
        return Node.parse("Q2", {"claims": claims})

    assert parse(P136=claim({"id": "Q699"})).traditional
    assert parse(P577=claim({"time": "+1590-00-00T00:00:00Z"})).traditional
    assert not parse(P577=claim({"time": "+1950-00-00T00:00:00Z"})).traditional
    old = replace(node("Q2", "Q8261", ja="tale"), traditional=True)
    nodes = graph(node("Q1", ANIME, based=("Q2",), ja="anime"), old)
    assert resolve("Q1", nodes).root == "Q1"
