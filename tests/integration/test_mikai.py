import copy
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete, func, select, text
from tests.integration.test_anilist_schedule import MutableClock
from tests.integration.test_mentions import _reset_mentions
from tests.unit.test_mikai import CARD, IDS

from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import Title, TitleDetails
from mvs_index.db.source_models import (
    MikaiRecord,
    MikaiStats,
    SourceClientRegistration,
    SourceCollection,
    SourceStatus,
    TitleLocalizationOverride,
)
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.mikai import API_HOST, MikaiClient, MikaiProvider
from mvs_index.sources.runner import SupplementalRunner

pytestmark = pytest.mark.integration


class Harness:
    def __init__(self, tmp_path):
        self.factory = get_session_factory()
        self.posters = PosterLibrary(tmp_path)
        self.clock = MutableClock(datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0))
        self.card = copy.deepcopy(CARD)
        self.etag = '"v1"'
        self.known = True
        self.limited = False
        self.announcements = 0

    def handle(self, request):
        path = request.url.path
        if path.endswith("/client"):
            self.announcements += 1
            return httpx.Response(201, json={"ok": True, "result": {"userAgent": "x"}})
        if self.limited:
            return httpx.Response(429, headers={"Retry-After": "7200"})
        if path.endswith("/resolve"):
            ids = request.url.params["ids"].split(",")
            result = {key: IDS if key == "21" and self.known else None for key in ids}
            return httpx.Response(200, json={"ok": True, "result": result})
        if request.headers.get("If-None-Match") == self.etag:
            return httpx.Response(304)
        return httpx.Response(
            200, json={"ok": True, "result": self.card}, headers={"ETag": self.etag}
        )

    async def run(self, days=0):
        self.clock.value += timedelta(days=days)
        http = SourceHttpClient(
            "mikai", {API_HOST}, interval_seconds=0, transport=httpx.MockTransport(self.handle)
        )
        runner = SupplementalRunner(
            self.factory,
            [MikaiProvider(MikaiClient(http))],
            self.posters,
            clock=self.clock,
            jitter=False,
        )
        return (await runner.run())["mikai"]

    async def add(self, anilist, name_uk="One Piece"):
        async with self.factory() as session:
            title = Title(
                kind="anime", name_en="One Piece", name_uk=name_uk, external_id=str(anilist)
            )
            session.add(title)
            await session.flush()
            session.add(
                TitleDetails(
                    title_id=title.id,
                    anilist_id=anilist,
                    description="Primary AniList description",
                    genres=[],
                    studios=[],
                    next_refresh_at=self.clock.now(),
                )
            )
            await session.commit()
            return title.id

    async def count(self, model):
        async with self.factory() as session:
            return await session.scalar(select(func.count()).select_from(model))


@pytest.fixture
async def h(api_client, tmp_path):
    factory = get_session_factory()

    async def reset():
        async with factory() as session:
            await _reset_mentions(session)
            await session.execute(delete(SourceStatus))
            await session.execute(text("DELETE FROM ts_entities"))
            await session.execute(text("DELETE FROM ts_runs"))
            await session.execute(delete(SourceClientRegistration))
            await session.commit()

    await reset()
    yield Harness(tmp_path)
    await reset()


async def test_backfills_stores_separately_and_serves(h, api_client):
    matched = await h.add(21)
    missing = await h.add(22)
    assert await h.run() == "collected:2"
    assert await h.run() == "skipped"
    assert await h.count(Title) == 2

    async with h.factory() as session:
        assert (await session.get(Title, matched)).name_uk == "One Piece"
        details = await session.get(TitleDetails, matched)
        assert details.description == "Primary AniList description"
        assert (await session.get(SourceCollection, (matched, "mikai"))).status == "stored"
        assert (await session.get(SourceCollection, (missing, "mikai"))).status == "missing"

    payload = (await api_client.get(f"/api/v1/titles/{matched}")).json()
    assert payload["name_uk"] == "Ван Піс"
    assert payload["details"]["description"] == "Історія піратів."
    assert payload["details"]["description_lang"] == "uk"
    assert payload["supplemental"]["provenance"]["name_uk"]["source"] == "mikai"
    assert payload["supplemental"]["popularity"] == []
    assert payload["popularity"] is None
    mikai = payload["supplemental"]["mikai"]
    assert mikai["attribution"] == {"text": "Дані: mikai.me", "url": "https://mikai.me"}
    assert mikai["replaced_description"]["text"] == "Primary AniList description"
    assert mikai["releases"][0]["teams"][0]["name"] == "SaloVpalo"
    assert mikai["stats"][0]["views"] == 29240
    assert mikai["stats"][0]["mikai_score"] == 9.3
    assert "player.example" not in str(payload)

    other = (await api_client.get(f"/api/v1/titles/{missing}")).json()
    assert other["supplemental"]["mikai"] is None
    assert other["details"]["description"] == "Primary AniList description"


async def test_refresh_extends_series_and_keeps_admin_edits(h, api_client):
    title_id = await h.add(21)
    await h.run()
    async with h.factory() as session:
        session.add(
            TitleLocalizationOverride(
                title_id=title_id,
                title_uk="Правка адміна",
                description="Опис адміна",
                updated_at=h.clock.now(),
            )
        )
        await session.commit()

    assert await h.run(days=1) == "collected:1"  # 304 carries the values forward.
    h.etag = '"v2"'
    h.card["views"] = 30000
    assert await h.run(days=1) == "collected:1"
    assert h.announcements == 1

    payload = (await api_client.get(f"/api/v1/titles/{title_id}")).json()
    assert payload["name_uk"] == "Правка адміна"
    assert payload["details"]["description"] == "Опис адміна"
    assert payload["supplemental"]["provenance"]["description"]["source"] == "local"
    assert [point["views"] for point in payload["supplemental"]["mikai"]["stats"]] == [
        29240,
        29240,
        30000,
    ]


async def test_local_title_failures_and_removal(h, api_client):
    title_id = await h.add(21, name_uk="Локальна назва")
    await h.run()
    assert await h.run() == "skipped"
    h.limited = True
    assert await h.run(days=1) == "failed"
    assert await h.run() == "cooldown"
    payload = (await api_client.get(f"/api/v1/titles/{title_id}")).json()
    assert payload["name_uk"] == "Локальна назва"
    assert payload["supplemental"]["mikai"]["title_uk"] == "Ван Піс"

    h.limited = False
    h.known = False
    assert await h.run(days=1) == "collected:1"
    assert await h.count(MikaiRecord) == 0
    assert await h.count(MikaiStats) == 1
