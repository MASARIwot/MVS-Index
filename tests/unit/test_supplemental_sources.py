from datetime import UTC, datetime, timedelta

import httpx
import pytest

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.posters import PosterLibrary
from mvs_index.db.models import Title
from mvs_index.db.source_models import TitleExternalId
from mvs_index.sources.domain import instant, published_date
from mvs_index.sources.factory import poster_library, supplemental_providers
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.identifiers import IdentifierResolver
from tests.unit.test_posters import JPEG_BYTES


def test_optional_providers_require_configured_keys(settings, tmp_path):
    disabled = settings.model_copy(
        update={
            "poster_dir": str(tmp_path),
            "animeschedule_api_key": " ",
            "tmdb_api_key": "",
        }
    )
    names = [
        provider.name for provider in supplemental_providers(disabled, poster_library(disabled))
    ]
    assert names == ["fribb", "wikidata", "ann", "shoboi", "tvmaze", "madb", "jawikipedia", "mikai"]

    enabled = disabled.model_copy(
        update={"animeschedule_api_key": "schedule-key", "tmdb_api_key": "tmdb-key"}
    )
    names = [provider.name for provider in supplemental_providers(enabled, poster_library(enabled))]
    assert {"animeschedule", "animeschedule_episodes", "tmdb"} <= set(names)
    assert "schedule-key" not in repr(enabled)
    assert "tmdb-key" not in repr(enabled)


async def test_each_client_waits_after_its_previous_response():
    current = [0.0]
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        current[0] += seconds

    def handle(request):
        current[0] += 0.5
        return httpx.Response(200, json={})

    def client(name):
        return SourceHttpClient(
            name,
            {"example.org"},
            interval_seconds=1,
            transport=httpx.MockTransport(handle),
            sleep=sleep,
            monotonic=lambda: current[0],
        )

    first = client("first")
    second = client("second")
    await first.get("https://example.org/a")
    await second.get("https://example.org/a")
    assert waits == []
    await first.get("https://example.org/b")
    assert waits == [0.5]
    with pytest.raises(ProviderError):
        await first.get("https://other.example/a")


async def test_http_errors_do_not_expose_credentials():
    def handle(request):
        raise httpx.ConnectError(f"failed {request.url}", request=request)

    client = SourceHttpClient(
        "tmdb",
        {"api.themoviedb.org"},
        api_host="api.themoviedb.org",
        auth_params={"api_key": "private-test-value"},
        transport=httpx.MockTransport(handle),
    )
    with pytest.raises(ProviderError) as error:
        await client.get("https://api.themoviedb.org/3/tv/1")
    assert "private-test-value" not in str(error.value)
    assert error.value.__suppress_context__


def mapping(title_id, provider, value):
    return TitleExternalId(
        title_id=title_id,
        mapping_source="fribb",
        provider=provider,
        anchor=str(title_id),
        status="resolved",
        external_id=value,
        candidates=[value],
        extra={},
        collected_at=datetime.now(UTC),
    )


def test_shared_season_identifiers_remain_unresolved():
    titles = [
        Title(id=1, kind="anime", name_en="A", name_uk="A", external_id="1"),
        Title(id=2, kind="anime", name_en="B", name_uk="B", external_id="2"),
    ]
    rows = [
        mapping(1, "ann", "10"),
        mapping(2, "ann", "10"),
        mapping(1, "tmdb_tv", "20"),
        mapping(2, "tmdb_tv", "20"),
    ]
    resolved = IdentifierResolver().resolve(titles, rows, datetime.now(UTC))
    assert resolved[1]["ann"].status == "ambiguous"
    assert resolved[2]["ann"].status == "ambiguous"
    assert resolved[1]["tmdb_tv"].value == "20"
    assert resolved[2]["tmdb_tv"].value == "20"


def test_fallback_poster_visibility_respects_expiry_and_configuration(tmp_path):
    library = PosterLibrary(tmp_path, frozenset({"tmdb"}))
    now = datetime.now(UTC)
    path = library.save_fallback(
        source="tmdb",
        title_id=1,
        kind="movie",
        external_id="128",
        expires_at=now + timedelta(days=1),
        data=JPEG_BYTES,
    )
    assert path and library.visible_url(path) == path
    assert PosterLibrary(tmp_path).visible_url(path) is None
    expired = library.save_fallback(
        source="tmdb",
        title_id=1,
        kind="movie",
        external_id="128",
        expires_at=now - timedelta(seconds=1),
        data=JPEG_BYTES,
    )
    assert expired is None


def test_only_published_dates_and_times_are_kept():
    assert published_date("2026") == "2026"
    assert published_date("2026-02") == "2026-02"
    assert published_date("2026-02-30") is None
    assert instant("2026-02-01") is None
    assert instant("0001-01-01T00:00:00Z") is None
    assert instant("2026-02-01T12:00:00Z") == datetime(2026, 2, 1, 12, tzinfo=UTC)
