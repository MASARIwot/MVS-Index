import json
from pathlib import Path

import pytest

from mvs_index.collection.anilist import (
    CHART_QUERY,
    IDS_QUERY,
    POPULARITY_SORT,
    TRENDING_SORT,
    AniListChartProvider,
    media_from_payload,
)
from mvs_index.collection.errors import ProviderError
from tests.unit.fakes import FakePoster

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_trending_fixture_keeps_current_metrics_only() -> None:
    payload = (FIXTURES / "anilist_trending.json").read_text(encoding="utf-8")
    media = media_from_payload(payload)
    assert [item.media_id for item in media] == [21, 16498]
    assert media[0].name_en == "One Piece"
    assert media[0].trending == 184
    assert media[0].popularity == 512340
    assert "trends" not in CHART_QUERY
    assert "trends" not in IDS_QUERY
    assert "coverImage" in CHART_QUERY
    assert "coverImage" in IDS_QUERY
    assert media[0].cover_url is None


def test_incomplete_anilist_rows_are_skipped() -> None:
    payload = json.dumps(
        {
            "data": {
                "Page": {
                    "media": [
                        {"id": 1, "title": {"english": "No metrics"}},
                        {
                            "id": 2,
                            "title": {"romaji": "Kept"},
                            "trending": 3,
                            "popularity": 4,
                        },
                    ]
                }
            }
        }
    )
    media = media_from_payload(payload)
    assert len(media) == 1
    assert media[0].name_en == "Kept"


def test_anilist_graphql_errors_are_rejected() -> None:
    with pytest.raises(ProviderError):
        media_from_payload('{"errors":[{"message":"denied"}],"data":null}')


@pytest.mark.asyncio
async def test_anilist_provider_asks_for_current_charts_only() -> None:
    poster = FakePoster(
        {
            TRENDING_SORT: (FIXTURES / "anilist_trending.json").read_text(encoding="utf-8"),
            POPULARITY_SORT: (FIXTURES / "anilist_popularity.json").read_text(encoding="utf-8"),
            "ids": (FIXTURES / "anilist_by_id.json").read_text(encoding="utf-8"),
        }
    )
    provider = AniListChartProvider(poster)
    trending = await provider.chart(TRENDING_SORT)
    popularity = await provider.chart(POPULARITY_SORT)
    by_id = await provider.media_by_ids([1])
    assert trending[0].media_id == 21
    assert popularity[1].name_en == "Death Note"
    assert by_id[0].name_en == "Cowboy Bebop"
    queries = [call[1]["query"] for call in poster.calls]
    assert all("trends" not in str(query) for query in queries)
    assert poster.calls[0][1]["variables"] == {
        "page": 1,
        "perPage": 10,
        "sort": [TRENDING_SORT],
    }
    assert poster.calls[2][1]["variables"] == {"ids": [1], "perPage": 1}


@pytest.mark.asyncio
async def test_anilist_provider_rejects_unknown_sort() -> None:
    provider = AniListChartProvider(FakePoster({}))
    with pytest.raises(ProviderError):
        await provider.chart("START_DATE_DESC")
