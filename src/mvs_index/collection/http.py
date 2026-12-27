from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx

from mvs_index.collection.errors import HttpRateLimitError, ProviderError, sanitize_text
from mvs_index.collection.posters import MAX_POSTER_BYTES, safe_anilist_cover_url

DEFAULT_TIMEOUT_SECONDS = 20.0
USER_AGENT = "MVS-Index/0.1 (daily collection; +https://github.com/MASARIwot/MVS-Index)"


class _HttpxLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                sanitize_text(str(arg)) if isinstance(arg, httpx.URL) else arg
                for arg in record.args
            )
        return True


logging.getLogger("httpx").addFilter(_HttpxLogFilter())


def _request_error(url: str, exc: httpx.HTTPError) -> ProviderError:
    message = f"request failed for {url}"
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 429:
            return HttpRateLimitError(message, exc.response.headers.get("Retry-After"))
        error = ProviderError(message)
        error.status_code = status
        return error
    return ProviderError(message)


class HttpxTextFetcher:
    """Small HTTP client for dated CSV and JSON sources."""

    def __init__(self, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._timeout_seconds = timeout_seconds

    async def get_text(self, url: str) -> str:
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            ) as client:
                response = await client.get(url)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _request_error(url, exc) from exc
        return response.text

    async def get_bytes(self, url: str) -> bytes:
        if safe_anilist_cover_url(url) is None:
            raise ProviderError("poster URL is not an AniList cover")
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                headers={"User-Agent": USER_AGENT, "Accept": "image/*"},
                follow_redirects=True,
            ) as client:
                response = await client.get(url)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _request_error(url, exc) from exc
        final_host = (urlparse(str(response.url)).hostname or "").lower()
        if final_host != "anilist.co" and not final_host.endswith(".anilist.co"):
            raise ProviderError("poster download left AniList")
        if len(response.content) > MAX_POSTER_BYTES:
            raise ProviderError("poster download is too large")
        return response.content

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
                follow_redirects=True,
            ) as client:
                response = await client.post(url, json=payload)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _request_error(url, exc) from exc
        return response.text
