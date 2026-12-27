import json
import shutil
import subprocess
from pathlib import Path

import pytest

from mvs_index.collection.anilist_details import AniListDetailsProvider, parse_details
from mvs_index.companies.anilist_studios import StoredAniListStudio, StudioTitle, title_studios
from mvs_index.companies.suggestions import MappingSuggester
from mvs_index.db.models import Ticker


def edge(studio_id, name, *, main=False, animation=False):
    return {
        "isMain": main,
        "node": {"id": studio_id, "name": name, "isAnimationStudio": animation},
    }


async def test_one_request_collects_and_separates_all_studios() -> None:
    class Poster:
        def __init__(self):
            self.calls = []

        async def post_json(self, url, payload):
            self.calls.append(payload)
            return json.dumps(
                {
                    "data": {
                        "Page": {
                            "media": [
                                {
                                    "id": 100,
                                    "studios": {
                                        "edges": [
                                            edge(1, "Duplicate main"),
                                            edge(1, "Main", main=True, animation=True),
                                            edge(2, "  KADOKAWA  "),
                                            edge(2, "KADOKAWA duplicate"),
                                            edge(3, "KADOKAWA", main=True),
                                            edge(4, "Secondary animation", animation=True),
                                            edge(0, "Invalid"),
                                            edge(True, "Boolean"),
                                            edge(5, " "),
                                            None,
                                            {"node": None},
                                        ]
                                    },
                                }
                            ]
                        }
                    }
                }
            )

    poster = Poster()
    result = await AniListDetailsProvider(poster).details([100])
    assert len(poster.calls) == 1
    query = poster.calls[0]["query"]
    assert "studios {" in query
    assert "isMain: true" not in query
    assert result[100].studios == ((1, "Main"),)
    assert result[100].other_studios == (
        (2, "KADOKAWA"),
        (3, "KADOKAWA"),
        (4, "Secondary animation"),
    )


@pytest.mark.parametrize("studios", [None, {}, {"edges": None}, []])
def test_missing_studios_produce_empty_lists(studios) -> None:
    parsed = parse_details({"id": 1, "studios": studios})
    assert parsed is not None
    assert parsed.studios == ()
    assert parsed.other_studios == ()


def ticker(symbol: str, name: str, ukrainian: str | None = None) -> Ticker:
    return Ticker(
        symbol=symbol,
        name_en=name,
        name_uk=ukrainian or name,
        exchange="TEST",
        currency="USD",
    )


def studio(studio_id: int, name: str) -> StoredAniListStudio:
    return StoredAniListStudio(
        studio_id,
        name,
        (StudioTitle(id=1, kind="anime", name_en="Title", name_uk="Тайтл"),),
    )


def test_suggestions_match_names_and_label_possible_subsidiaries() -> None:
    companies = [
        ticker("9468.T", "KADOKAWA"),
        ticker("6758.T", "Sony Group"),
        ticker("7832.T", "Bandai Namco"),
        ticker("9602.T", "Toho", "Тохо"),
        ticker("DIS", "Disney"),
    ]
    studios = [
        studio(1, "Kadokawa Corporation"),
        studio(2, "Aniplex"),
        studio(3, "Bandai Namco Pictures"),
        studio(4, "Tohofilms"),
        studio(5, "Тохо"),
        studio(6, "Walt Disney Pictures"),
        studio(7, "Unrelated studio"),
    ]
    suggestions = MappingSuggester().suggest(studios, companies)
    assert {(item.anilist_studio_id, item.symbol, item.reason) for item in suggestions} == {
        (1, "9468.T", "exact"),
        (2, "6758.T", "related"),
        (3, "7832.T", "similar"),
        (5, "9602.T", "exact"),
        (6, "DIS", "similar"),
    }
    assert all(item.title_count == 1 for item in suggestions)

    remaining = MappingSuggester().suggest(studios, companies, {(2, "6758.T")})
    assert 2 not in {item.anilist_studio_id for item in remaining}
    assert MappingSuggester().suggest(studios, []) == []


def test_stored_studios_are_unique_by_id_and_main_studios_take_priority() -> None:
    assert title_studios(
        [{"anilist_id": 1, "name": "Main"}],
        [
            {"anilist_id": 1, "name": "Main"},
            {"anilist_id": 2, "name": "Main"},
            {"anilist_id": 2, "name": "Duplicate"},
            {"anilist_id": None, "name": "Invalid"},
        ],
    ) == {1: ("Main", True), 2: ("Main", False)}


def test_studio_pages_render_stored_titles_safely() -> None:
    node = shutil.which("node")
    assert node
    result = subprocess.run(
        [node, str(Path(__file__).with_name("studio_page_helpers.js"))],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
