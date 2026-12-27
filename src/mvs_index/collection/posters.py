from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import BytesFetcher

PUBLIC_PREFIX = "/posters/"
MAX_POSTER_BYTES = 2_000_000
_EXTERNAL_ID = re.compile(r"^[1-9][0-9]*$")
_FILENAME = re.compile(r"^[1-9][0-9]*\.(jpg|jpeg|png|webp)$")
_FALLBACK = re.compile(
    r"^(tmdb|tvmaze)-([1-9][0-9]*)-(tv|movie|show)-([1-9][0-9]*)-([1-9][0-9]*)"
    r"\.(jpg|jpeg|png|webp)$"
)
_JPEG = b"\xff\xd8\xff"
_PNG = b"\x89PNG\r\n\x1a\n"
_MEDIA_TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


def safe_anilist_cover_url(value: object) -> str | None:
    """Keep a cover URL only when AniList itself published that https address."""
    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url:
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return None
    if host != "anilist.co" and not host.endswith(".anilist.co"):
        return None
    return url


def cover_url_from_image(cover: object) -> str | None:
    if not isinstance(cover, dict):
        return None
    for key in ("extraLarge", "large", "medium"):
        url = safe_anilist_cover_url(cover.get(key))
        if url is not None:
            return url
    return None


def image_extension(data: bytes) -> str | None:
    if data.startswith(_JPEG):
        return "jpg"
    if data.startswith(_PNG):
        return "png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    return None


@dataclass(frozen=True)
class FallbackPoster:
    source: str
    title_id: int
    kind: str
    external_id: str
    expires_at: int

    @property
    def url(self) -> str:
        if self.source == "tmdb":
            return f"https://www.themoviedb.org/{self.kind}/{self.external_id}"
        return f"https://www.tvmaze.com/shows/{self.external_id}"


def fallback_poster(path: str | None) -> FallbackPoster | None:
    if not path:
        return None
    filename = path.removeprefix(PUBLIC_PREFIX)
    match = _FALLBACK.fullmatch(filename)
    if match is None:
        return None
    source, title_id, kind, external_id, expires, _ = match.groups()
    if (source == "tmdb" and kind not in ("tv", "movie")) or (
        source == "tvmaze" and kind != "show"
    ):
        return None
    return FallbackPoster(source, int(title_id), kind, external_id, int(expires))


class PosterLibrary:
    """Poster files on disk. The public path is the link stored in the database."""

    def __init__(
        self,
        root: Path,
        fallback_sources: frozenset[str] = frozenset({"tvmaze"}),
    ) -> None:
        self._root = root
        self._fallback_sources = fallback_sources

    @property
    def root(self) -> Path:
        return self._root

    def ensure_root(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    def file_for_name(self, filename: str) -> Path | None:
        if not _FILENAME.fullmatch(filename):
            fallback = fallback_poster(filename) if not filename.startswith("/") else None
            if (
                fallback is None
                or fallback.source not in self._fallback_sources
                or fallback.expires_at <= time.time()
            ):
                return None
        path = (self._root / filename).resolve()
        if path.parent != self._root.resolve():
            return None
        return path

    def existing_file(self, filename: str) -> Path | None:
        path = self.file_for_name(filename)
        if path is None or not path.is_file():
            return None
        return path

    def media_type_for(self, filename: str) -> str | None:
        path = self.file_for_name(filename)
        if path is None:
            return None
        return _MEDIA_TYPES[path.suffix.lstrip(".")]

    def visible_url(self, poster_path: str | None) -> str | None:
        """Return the stored link only when that poster file is on disk."""
        if not poster_path or not poster_path.startswith(PUBLIC_PREFIX):
            return None
        filename = poster_path[len(PUBLIC_PREFIX) :]
        if self.existing_file(filename) is None:
            return None
        if poster_path != f"{PUBLIC_PREFIX}{filename}":
            return None
        return poster_path

    def existing_public_path(self, external_id: str) -> str | None:
        if not _EXTERNAL_ID.fullmatch(external_id):
            return None
        for extension in ("jpg", "jpeg", "png", "webp"):
            public_path = f"{PUBLIC_PREFIX}{external_id}.{extension}"
            if self.visible_url(public_path) is not None:
                return public_path
        return None

    def save(self, external_id: str, data: bytes) -> str | None:
        extension = image_extension(data)
        if extension is None or not data or len(data) > MAX_POSTER_BYTES:
            return None
        if not _EXTERNAL_ID.fullmatch(external_id):
            return None
        filename = f"{external_id}.{extension}"
        target = self.file_for_name(filename)
        if target is None:
            return None
        self.ensure_root()
        temporary = target.with_name(f"{filename}.tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
        return f"{PUBLIC_PREFIX}{filename}"

    def save_fallback(
        self,
        *,
        source: str,
        title_id: int,
        kind: str,
        external_id: str,
        expires_at: datetime,
        data: bytes,
    ) -> str | None:
        extension = image_extension(data)
        if extension is None or not data or len(data) > MAX_POSTER_BYTES:
            return None
        filename = (
            f"{source}-{title_id}-{kind}-{external_id}-{int(expires_at.timestamp())}.{extension}"
        )
        target = self.file_for_name(filename)
        if target is None:
            return None
        self.ensure_root()
        temporary = target.with_name(f"{filename}.tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
        return f"{PUBLIC_PREFIX}{filename}"

    def delete_fallback(self, poster_path: str | None) -> None:
        if not poster_path or not poster_path.startswith(PUBLIC_PREFIX):
            return
        filename = poster_path[len(PUBLIC_PREFIX) :]
        if fallback_poster(filename) is None:
            return
        path = (self._root / filename).resolve()
        if path.parent == self._root.resolve():
            path.unlink(missing_ok=True)

    def fallback_files(self) -> list[str]:
        if not self._root.is_dir():
            return []
        return [
            f"{PUBLIC_PREFIX}{path.name}"
            for path in self._root.iterdir()
            if path.is_file() and fallback_poster(path.name) is not None
        ]


class PosterCollector:
    """Downloads a real AniList cover once and keeps the file on disk."""

    def __init__(self, library: PosterLibrary, fetcher: BytesFetcher) -> None:
        self._library = library
        self._fetcher = fetcher

    def existing(self, external_id: str, stored_path: str | None = None) -> str | None:
        """Prefer the poster recorded for the title, then a stored file for its AniList id."""
        stored = (
            None
            if fallback_poster(stored_path) is not None
            else self._library.visible_url(stored_path)
        )
        if stored is not None:
            return stored
        return self._library.existing_public_path(external_id)

    async def store(self, external_id: str, cover_url: str | None) -> str | None:
        existing = self._library.existing_public_path(external_id)
        if existing is not None:
            return existing
        safe_url = safe_anilist_cover_url(cover_url)
        if safe_url is None:
            return None
        try:
            data = await self._fetcher.get_bytes(safe_url)
        except ProviderError:
            return None
        return self._library.save(external_id, data)
