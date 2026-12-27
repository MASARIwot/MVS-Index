import json
import shutil
import subprocess
from pathlib import Path

import pytest

from mvs_index.collection.anilist_details import (
    AniListDetailsProvider,
    anilist_id,
    parse_details,
    short_description,
)
from mvs_index.collection.errors import ProviderError


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "<p>A <b>quiet</b> journey &amp; a new friend.</p><br>Second line.",
            "A quiet journey & a new friend. Second line.",
        ),
        (
            "Meet **Alice** and _Bob_ in [this world](https://example.com). ~!They win.!~",
            "Meet Alice and Bob in this world.",
        ),
        ("Visible.<script>alert(1)</script><style>p{color:red}</style>", "Visible."),
        ("A story.<br><br>(Source: Crunchyroll)", "A story."),
        ("&lt;img src=x onerror=alert(1)&gt;", "<img src=x onerror=alert(1)>"),
        ("<br>  ", None),
        (None, None),
        (42, None),
    ],
)
def test_description_is_plain_text(source, expected) -> None:
    assert short_description(source) == expected


def test_long_description_is_shortened() -> None:
    text = short_description("A traveler visits another town. " * 40)
    assert text is not None
    assert len(text) <= 400
    assert text.endswith("town.")

    words = short_description("traveler " * 100)
    assert words is not None
    assert len(words) <= 400
    assert words.endswith("traveler…")

    continuous = short_description("a" * 500)
    assert continuous is not None and len(continuous) == 400


def test_parser_keeps_main_animation_studios_and_season_relations() -> None:
    details = parse_details(
        {
            "id": 10,
            "description": None,
            "genres": ["Drama", None, "", "Drama", "Fantasy"],
            "averageScore": 0,
            "studios": {
                "edges": [
                    {"isMain": True, "node": {"id": 1, "name": "Main", "isAnimationStudio": True}},
                    {"isMain": True, "node": {"id": 1, "name": "Main", "isAnimationStudio": True}},
                    {
                        "isMain": False,
                        "node": {"id": 2, "name": "Secondary", "isAnimationStudio": True},
                    },
                    {
                        "isMain": True,
                        "node": {"id": 3, "name": "Producer", "isAnimationStudio": False},
                    },
                    None,
                ]
            },
            "relations": {
                "edges": [
                    relation("PREQUEL", 9, english="Previous"),
                    relation("SEQUEL", 11, romaji="Next"),
                    relation("SEQUEL", 11, romaji="Next"),
                    relation("ADAPTATION", 12, english="Adaptation"),
                    relation("SIDE_STORY", 13, english="Side story"),
                    relation("SEQUEL", 14, english="Manga", media_type="MANGA"),
                    relation("SEQUEL", 15, english="Adult", adult=True),
                    relation("SEQUEL", 10, english="Itself"),
                    relation("SEQUEL", 16),
                ]
            },
            "format": "UNKNOWN",
            "episodes": 0,
        }
    )
    assert details is not None
    assert details.description is None
    assert details.genres == ("Drama", "Fantasy")
    assert details.average_score == 0
    assert details.studios == ((1, "Main"),)
    assert details.relations == (("PREQUEL", 9, "Previous"), ("SEQUEL", 11, "Next"))
    assert details.format is None
    assert details.episodes is None


def relation(
    kind: str,
    media_id: int,
    *,
    english: str | None = None,
    romaji: str | None = None,
    media_type: str = "ANIME",
    adult: bool = False,
) -> dict:
    return {
        "relationType": kind,
        "node": {
            "id": media_id,
            "type": media_type,
            "isAdult": adult,
            "title": {"english": english, "romaji": romaji},
        },
    }


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("21", 21),
        (None, None),
        ("", None),
        ("0", None),
        ("-1", None),
        ("title-page-1", None),
        ("²", None),
        ("2147483648", None),
        ("9" * 64, None),
    ],
)
def test_only_valid_anilist_ids_are_collected(value, expected) -> None:
    assert anilist_id(value) == expected


class Poster:
    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls = 0

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        self.calls += 1
        return self.payload


@pytest.mark.parametrize(
    "payload",
    [
        "invalid",
        "[]",
        json.dumps({"errors": [{"message": "failed"}], "data": {"Page": {"media": []}}}),
        json.dumps({"data": {"Page": None}}),
    ],
)
async def test_provider_rejects_unusable_responses(payload: str) -> None:
    with pytest.raises(ProviderError):
        await AniListDetailsProvider(Poster(payload)).details([1])


async def test_provider_ignores_unrequested_titles_and_skips_empty_requests() -> None:
    poster = Poster(json.dumps({"data": {"Page": {"media": [{"id": 1}, {"id": 2}, None]}}}))
    provider = AniListDetailsProvider(poster)
    assert await provider.details([]) == {}
    assert poster.calls == 0
    assert list(await provider.details([1])) == [1]


def test_title_details_render_only_stored_values() -> None:
    node = shutil.which("node")
    assert node, "node is required to check title details rendering"
    result = subprocess.run(
        [node, str(Path(__file__).with_name("title_details_helpers.js"))],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "title details helpers ok" in result.stdout
