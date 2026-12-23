from pathlib import Path

import pytest

from mvs_index.collection.posters import (
    PosterCollector,
    PosterLibrary,
    cover_url_from_image,
    image_extension,
    safe_anilist_cover_url,
)
from tests.unit.fakes import FakeBytesFetcher

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9"
COVER_URL = "https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx21-ELSYx3yMPcKM.jpg"


def test_only_anilist_https_covers_are_kept() -> None:
    assert safe_anilist_cover_url(COVER_URL) == COVER_URL
    assert safe_anilist_cover_url("http://s4.anilist.co/cover.jpg") is None
    assert safe_anilist_cover_url("https://example.com/cover.jpg") is None
    assert cover_url_from_image({"large": COVER_URL, "medium": "https://example.com/x.jpg"}) == COVER_URL
    assert cover_url_from_image({"large": "https://cdn.example/cover.jpg"}) is None


def test_poster_library_keeps_real_image_files_only(tmp_path: Path) -> None:
    library = PosterLibrary(tmp_path)
    assert image_extension(JPEG_BYTES) == "jpg"
    assert library.save("21", JPEG_BYTES) == "/posters/21.jpg"
    assert library.visible_url("/posters/21.jpg") == "/posters/21.jpg"
    assert library.visible_url("/posters/99.jpg") is None
    assert library.existing_file("../21.jpg") is None
    assert library.save("21", b"not-an-image") is None
    (tmp_path / "21.jpg").unlink()
    assert library.visible_url("/posters/21.jpg") is None


@pytest.mark.asyncio
async def test_poster_collector_downloads_once_and_does_not_invent_a_cover(tmp_path: Path) -> None:
    library = PosterLibrary(tmp_path)
    fetcher = FakeBytesFetcher({COVER_URL: JPEG_BYTES})
    collector = PosterCollector(library, fetcher)

    first = await collector.store("21", COVER_URL)
    second = await collector.store("21", COVER_URL)
    missing = await collector.store("99", None)
    rejected = await collector.store("7", "https://example.com/cover.jpg")

    assert first == "/posters/21.jpg"
    assert second == "/posters/21.jpg"
    assert missing is None
    assert rejected is None
    assert fetcher.urls == [COVER_URL]
    assert (tmp_path / "21.jpg").is_file()
    assert not (tmp_path / "99.jpg").exists()
    assert not (tmp_path / "7.jpg").exists()
