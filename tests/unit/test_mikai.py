import json
from datetime import UTC, datetime

import httpx
import pytest

from mvs_index.collection.errors import ProviderError
from mvs_index.db.source_models import TitleLocalizationOverride
from mvs_index.sources.base import FetchContext
from mvs_index.sources.domain import TrackedTitle
from mvs_index.sources.http import USER_AGENT, SourceHttpClient
from mvs_index.sources.localization import resolve_localization
from mvs_index.sources.mikai import API_HOST, CACHE_KEY, MikaiClient, MikaiProvider
from mvs_index.sources.mikai_domain import MikaiCached, parse_title

NOW = datetime(2027, 1, 2, tzinfo=UTC)
IDS = {"mikai": 2662, "slug": "van-pis", "al": 21}
CARD = {
    "ids": IDS,
    "titles": {"ua": "Ван Піс", "english": "ONE PIECE"},
    "description": "<p>Історія піратів.</p> https://player.example/embed/1",
    "images": {"poster": {"big": {"jpg": "https://images.mikai.me/p.jpg"}}},
    "scores": {"mikai": 9.3, "mikaiCount": 36, "hikka": 0, "hikkaCount": 0, "mal": 8.7},
    "views": 29240,
    "lists": {"watching": 186, "planned": 30, "total": 285},
    "releases": [
        {
            "id": "t_1:sub",
            "kind": "sub",
            "teams": [{"id": 1, "slug": "one", "name": "One"}],
            "episodesCount": 5,
        },
        {
            "id": "t_108:voice",
            "kind": "voice",
            "isCollab": True,
            "teams": [
                {"id": 108, "slug": "salovpalo", "name": "SaloVpalo", "avatar": {"x": "y"}},
                {"id": 2, "slug": "../bad", "name": "Two"},
            ],
            "episodesCount": 491,
            "lastEpisode": 1180.5,
            "updatedAt": "2026-10-09T12:29:31Z",
            "episodes": [{"sources": [{"embedUrl": "https://player.example/embed/2"}]}],
        },
        {"kind": "video", "teams": [{"id": 3, "name": "Three"}]},
        {"kind": "voice", "teams": []},
    ],
}


def provider(handler):
    http = SourceHttpClient(
        "mikai", {API_HOST}, interval_seconds=0, transport=httpx.MockTransport(handler)
    )
    return MikaiProvider(MikaiClient(http))


def tracked(local_id, anilist):
    return TrackedTitle(local_id, str(anilist), str(anilist), "Name", "Name")


def test_parser_keeps_only_localization_fields():
    title = parse_title(CARD, 2662, '"v1"')
    assert title.url == "https://mikai.me/anime/2662-van-pis"
    assert title.title_uk == "Ван Піс"
    assert title.description == "Історія піратів."
    assert [release["kind"] for release in title.releases] == ["voice", "sub"]
    voice = title.releases[0]
    assert voice["collaboration"] is True
    assert voice["last_episode"] == 1180.5
    assert voice["teams"] == [
        {"id": 108, "name": "SaloVpalo", "url": "https://mikai.me/team/salovpalo"},
        {"id": 2, "name": "Two", "url": None},
    ]
    stored = json.dumps(title.releases)
    assert "player" not in stored and "avatar" not in stored
    assert title.snapshot.views == 29240
    assert title.snapshot.list_users == 285
    assert title.snapshot.mikai.votes == 36
    assert title.snapshot.hikka is None
    assert parse_title({}, 1).snapshot.empty


async def test_provider_resolves_in_batch_and_fetches_only_matches():
    seen = []

    def handler(request):
        seen.append(request)
        assert request.headers["User-Agent"] == USER_AGENT
        if request.url.path.endswith("/resolve"):
            assert request.url.params["source"] == "al"
            assert request.url.params["ids"] == "21,22,23"
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {"21": IDS, "22": None, "23": {"mikai": 5, "al": 99}},
                },
            )
        assert request.url.path.endswith("/anime/2662")
        assert request.url.params["include"] == "releases"
        return httpx.Response(200, json={"ok": True, "result": CARD}, headers={"ETag": '"v1"'})

    results = await provider(handler).fetch(
        [tracked(1, 21), tracked(2, 22), tracked(3, 23)], FetchContext(NOW)
    )
    assert len(seen) == 2
    assert results[1].mikai.title.etag == '"v1"'
    assert results[2].mikai.title is None
    assert results[3].mikai.title is None


async def test_provider_revalidates_cached_cards():
    def handler(request):
        if request.url.path.endswith("/resolve"):
            return httpx.Response(200, json={"ok": True, "result": {"21": IDS}})
        assert request.headers["If-None-Match"] == '"v1"'
        return httpx.Response(304)

    context = FetchContext(NOW, {CACHE_KEY: {1: MikaiCached(2662, '"v1"')}})
    results = await provider(handler).fetch([tracked(1, 21)], context)
    assert results[1].mikai.unchanged


@pytest.mark.parametrize("body", [{"ok": False}, {"ok": True, "result": {}}])
async def test_unusable_resolution_fails(body):
    source = provider(lambda request: httpx.Response(200, json=body))
    with pytest.raises(ProviderError):
        await source.fetch([tracked(1, 21)], FetchContext(NOW))


async def test_announcement_is_attempted_once_and_tolerates_failure():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(429, headers={"Retry-After": "60"})

    source = provider(handler)
    assert await source.announce() is False
    assert await source.announce() is False
    assert len(seen) == 1
    body = json.loads(seen[0].content)
    assert seen[0].method == "POST"
    assert USER_AGENT.startswith(body["name"] + "/")
    assert body["task"] and body["purpose"]


def test_admin_edits_outrank_imported_text():
    imported = {
        "source": "mikai",
        "url": "https://mikai.me",
        "collected_at": NOW.isoformat(),
        "title_uk": "Імпорт",
        "short_description": "Опис з імпорту",
    }
    chosen = resolve_localization(None, imported, has_local_title=False)
    assert (chosen.title.value, chosen.description.source) == ("Імпорт", "mikai")
    assert resolve_localization(None, imported, has_local_title=True).title is None

    override = TitleLocalizationOverride(title_uk="Правка", description=" ", updated_at=NOW)
    chosen = resolve_localization(override, imported, has_local_title=True)
    assert (chosen.title.value, chosen.title.source) == ("Правка", "local")
    assert chosen.description.source == "mikai"
    override.description = "Виправлений опис"
    chosen = resolve_localization(override, imported, has_local_title=False)
    assert chosen.description.value == "Виправлений опис"
