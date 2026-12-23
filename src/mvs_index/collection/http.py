from __future__ import annotations

import httpx

from mvs_index.collection.errors import ProviderError

DEFAULT_TIMEOUT_SECONDS = 20.0
USER_AGENT = "MVS-Index/0.1 (daily collection; +https://github.com/MASARIwot/MVS-Index)"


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
            raise ProviderError(f"request failed for {url}") from exc
        return response.text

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
            raise ProviderError(f"request failed for {url}") from exc
        return response.text
