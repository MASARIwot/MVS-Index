"""Decide whether an article may be sent to a model and displayed as a summary."""

from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import unquote, urlsplit

from mvs_index.collection.anime_news_sources import (
    ANIME_NEWSWIRE,
    ANN,
    COSMONAUTA_GEEK,
    YOMIMONO,
    SummaryPermission,
    anime_news_source,
)

MIN_ANN_ORIGINAL_WORDS = 100


def summary_source_allowed(
    source_name: str,
    url: str,
    license_name: str | None,
    *,
    ann_original_content: str = "",
    ann_collection_only: bool = False,
) -> bool:
    source = anime_news_source(source_name)
    if source not in (YOMIMONO, COSMONAUTA_GEEK, ANN):
        return False
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        if (
            parsed.scheme not in {"http", "https"}
            or host not in source.hosts
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 80, 443)
        ):
            return False
    except ValueError:
        return False
    if source.permission_for(url) == SummaryPermission.NOT_PERMITTED:
        return False
    if source == ANN:
        path = unquote(parsed.path)
        parts = path.split("/")
        return (
            path.startswith("/news/")
            and len(path) > len("/news/")
            and not any(part in {".", ".."} for part in parts)
            and "\\" not in path
            and (ann_collection_only or ann_original_content_valid(ann_original_content))
        )
    return license_name == "CC BY 4.0"


def ann_original_content_valid(content: str) -> bool:
    return len(content.split()) >= MIN_ANN_ORIGINAL_WORDS


def ann_section_allowed(
    articles: Iterable[tuple[str, str]],
    original_content: str,
) -> bool:
    """ANN must be a minority by article count and by text, alongside original content."""
    if not ann_original_content_valid(original_content):
        return False
    ann_count = other_count = ann_words = other_words = 0
    for source, content in articles:
        words = len(content.split())
        if source == ANN.name:
            ann_count += 1
            ann_words += words
        elif source in {YOMIMONO.name, COSMONAUTA_GEEK.name, ANIME_NEWSWIRE.name}:
            other_count += 1
            other_words += words
    other_words += len(original_content.split())
    total_words = ann_words + other_words
    return (
        other_count > 0 and ann_count * 2 < ann_count + other_count and ann_words * 2 < total_words
    )
