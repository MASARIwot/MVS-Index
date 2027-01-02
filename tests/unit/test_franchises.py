import asyncio
from datetime import UTC, date, datetime

from mvs_index.collection import anilist
from mvs_index.timeseries.franchises import Node, resolve
from mvs_index.timeseries.store import BACKFILLED, INFERRED_ZERO
from mvs_index.timeseries.wikipedia import observations

ANIME, SEASON, MANGA, FRANCHISE, BLOCK = (
    "Q63952888",
    "Q100269041",
    "Q21198342",
    "Q196600",
    "Q2155186",
)


def node(qid, kind, series=(), based=(), franchise=(), follows=(), ja=None, derivatives=0):
    return Node(
        qid,
        qid,
        frozenset({kind}),
        (series, based, franchise, follows),
        {"ja": ja} if ja else {},
        derivatives,
    )


def graph(*nodes):
    return {n.qid: n for n in nodes}


def test_root_skips_program_blocks_and_spin_off_origins():
    nodes = graph(
        node("Q1", SEASON, series=("Q2",)),
        node("Q2", ANIME, series=("Q9",), based=("Q3",)),
        node("Q3", MANGA, based=("Q4",), ja="a"),
        node("Q4", MANGA, ja="b"),
        node("Q9", BLOCK, ja="block"),
    )
    result = resolve("Q1", nodes)
    assert (result.status, result.root, result.articles) == ("mapped", "Q3", {"ja": "a"})


def test_source_work_represents_franchise_without_articles():
    nodes = graph(
        node("Q1", ANIME, based=("Q2",), franchise=("Q3",), ja="anime"),
        node("Q2", MANGA, ja="manga"),
        node("Q3", FRANCHISE),
    )
    result = resolve("Q1", nodes)
    assert (result.root, result.articles) == ("Q3", {"ja": "manga"})


def test_ambiguous_and_missing():
    two = graph(node("Q1", ANIME, based=("Q2", "Q3")), node("Q2", MANGA), node("Q3", MANGA))
    assert resolve("Q1", two).reason == "several_parents"
    big = graph(node("Q1", FRANCHISE, ja="a", derivatives=100))
    assert resolve("Q1", big).status == "ambiguous"
    assert resolve("Q1", graph(node("Q1", ANIME))).status == "not_in_source"
    assert resolve("Q5", {}).status == "no_mapping"


def test_inferred_zeros():
    d = [date(2026, 12, i) for i in range(1, 6)]
    now = datetime(2026, 12, 6, tzinfo=UTC)
    rows = observations(1, {d[1]: 5}, {d[0], d[1], d[2], d[3]}, d[0], d[4], None, {d[3]}, now, d[2])
    assert [(r.day, r.value, r.flags) for r in rows] == [
        (d[1], 5.0, BACKFILLED),
        (d[2], 0.0, INFERRED_ZERO),
    ]


def test_anilist_requests_are_paced(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    class Poster:
        async def post_json(self, url, body):
            return '{"data": {"Page": {"media": []}}}'

    monkeypatch.setattr(anilist.asyncio, "sleep", sleep)
    provider = anilist.AniListChartProvider(Poster(), interval_seconds=3)

    async def both():
        await provider.chart(anilist.TRENDING_SORT)
        await provider.media_by_ids([1])

    asyncio.run(both())
    assert len(waits) == 1 and 2 < waits[0] <= 3
