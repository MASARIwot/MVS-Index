from __future__ import annotations

import httpx

DEFAULT_TIMEOUT_SECONDS = 20.0
USER_AGENT = "MVS-Index/0.1 (headline sentiment; +https://github.com/MASARIwot/MVS-Index)"


class SentimentRequestError(RuntimeError):
    """The model HTTP call failed. The message never includes the API key."""


class HttpxAuthorizedJsonPoster:
    """POST JSON with a bearer token. Tests inject a fake instead of this client."""

    def __init__(self, api_key: str, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
            ) as client:
                response = await client.post(url, json=payload)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SentimentRequestError("sentiment model request failed") from exc
        return response.text
