import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from mvs_index.calendar.episodes import visible_window
from mvs_index.collection.anilist_episodes import AniListEpisodeProvider
from mvs_index.collection.errors import ProviderError

NOW = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[2]


def episode_row(anilist_id=1, *, episode=1, hours=2, media_id=219548):
    return {
        "id": anilist_id,
        "airingAt": int((NOW + timedelta(hours=hours)).timestamp()),
        "episode": episode,
        "mediaId": media_id,
        "media": {
            "id": media_id,
            "type": "ANIME",
            "status": "RELEASING",
            "isAdult": False,
            "title": {"english": None, "romaji": "Spirit Circle"},
        },
    }


def page(rows, has_next=False, total=5000):
    return json.dumps(
        {
            "data": {
                "Page": {
                    "pageInfo": {"hasNextPage": has_next, "total": total},
                    "airingSchedules": rows,
                }
            }
        }
    )


class Poster:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def post_json(self, url, payload):
        self.calls.append((url, payload))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


async def test_follows_pages_and_keeps_simultaneous_episodes():
    first = episode_row(1, episode=1)
    second = episode_row(2, episode=2)
    poster = Poster([page([first], True, 5000), page([first, second], False, 2)])
    result = await AniListEpisodeProvider(poster).upcoming(NOW)

    assert [item.anilist_id for item in result] == [1, 2]
    assert [item.episode for item in result] == [1, 2]
    assert result[0].airing_at == result[1].airing_at == NOW + timedelta(hours=2)
    assert result[0].title == "Spirit Circle"
    assert [call[1]["variables"]["page"] for call in poster.calls] == [1, 2]
    variables = poster.calls[0][1]["variables"]
    assert variables["from"] == int(NOW.timestamp())
    assert variables["to"] == int((NOW + timedelta(days=9)).timestamp())


async def test_excludes_outside_window_adult_cancelled_and_untitled_rows():
    adult = episode_row(3)
    adult["media"]["isAdult"] = True
    cancelled = episode_row(4)
    cancelled["media"]["status"] = "CANCELLED"
    untitled = episode_row(5)
    untitled["media"]["title"] = {"english": None, "romaji": None}
    english = episode_row(6)
    english["media"]["title"]["english"] = "Published English"
    poster = Poster(
        [
            page(
                [
                    episode_row(1, hours=-1),
                    episode_row(2, hours=24 * 9),
                    adult,
                    cancelled,
                    untitled,
                    english,
                ]
            )
        ]
    )
    result = await AniListEpisodeProvider(poster).upcoming(NOW)
    assert [(item.anilist_id, item.title) for item in result] == [(6, "Published English")]


@pytest.mark.parametrize(
    "field,value",
    [
        ("airingAt", None),
        ("airingAt", "2026-12-27"),
        ("episode", None),
        ("episode", True),
        ("episode", -1),
        ("id", None),
        ("mediaId", 0),
    ],
)
async def test_incomplete_airing_fails_collection(field, value):
    row = episode_row()
    row[field] = value
    with pytest.raises(ProviderError):
        await AniListEpisodeProvider(Poster([page([row])])).upcoming(NOW)


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "[]",
        '{"errors":[{"message":"failed"}]}',
        '{"data":{"Page":null}}',
        '{"data":{"Page":{"airingSchedules":[],"pageInfo":{}}}}',
    ],
)
async def test_unusable_payload_fails_collection(payload):
    with pytest.raises(ProviderError):
        await AniListEpisodeProvider(Poster([payload])).upcoming(NOW)


async def test_page_limit_fails_instead_of_returning_partial_schedule():
    poster = Poster([page([episode_row()], True) for _ in range(10)])
    with pytest.raises(ProviderError, match="page limit"):
        await AniListEpisodeProvider(poster).upcoming(NOW)
    assert len(poster.calls) == 10


def test_visible_window_uses_oslo_days_across_dst():
    now = datetime(2027, 3, 27, 23, 30, tzinfo=UTC)  # 28 March, 00:30 in Oslo
    start, end = visible_window(now)
    assert start == now
    # Seven Oslo days end on 4 April at midnight, which is summer time.
    assert end == datetime(2027, 4, 3, 22, 0, tzinfo=UTC)


def test_episode_schedule_browser_helpers():
    node = shutil.which("node")
    assert node, "node is required to check episode schedule helpers"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/episode_schedule_helpers.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "episode schedule helpers ok" in result.stdout


@pytest.mark.parametrize(
    "cover,expected",
    [
        (
            {
                "extraLarge": "https://s4.anilist.co/extra.jpg",
                "large": "https://s4.anilist.co/large.jpg",
            },
            "https://s4.anilist.co/extra.jpg",
        ),
        (
            {"extraLarge": None, "large": "https://s4.anilist.co/large.png"},
            "https://s4.anilist.co/large.png",
        ),
        ({"medium": "https://s4.anilist.co/medium.jpg"}, "https://s4.anilist.co/medium.jpg"),
        (
            {"extraLarge": "https://[bad", "large": "https://s4.anilist.co/large.jpg"},
            "https://s4.anilist.co/large.jpg",
        ),
        (
            {
                "extraLarge": "https://s4.anilist.co/file/anilistcdn/media/anime/cover/medium/default.jpg",
                "large": "https://s4.anilist.co/file/anilistcdn/media/anime/cover/medium/default.jpg",
                "medium": "https://s4.anilist.co/file/anilistcdn/media/anime/cover/small/default.jpg",
            },
            None,
        ),
        ({"large": "https://example.com/cover.jpg"}, None),
        (None, None),
        ("invalid", None),
    ],
)
async def test_episode_collection_reads_published_covers(cover, expected):
    row = episode_row()
    row["media"]["coverImage"] = cover
    poster = Poster([page([row])])
    result = await AniListEpisodeProvider(poster).upcoming(NOW)
    assert result[0].cover_url == expected
    assert "coverImage { extraLarge large medium }" in poster.calls[0][1]["query"]


def test_episode_schedule_renders_ukrainian_counts():
    node = shutil.which("node")
    assert node, "node is required to check episode schedule counts"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/episode_schedule_counts.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "episode schedule counts ok" in result.stdout
