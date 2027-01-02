"""Independent sequential rate limiting for each supplemental provider."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

# Importing the existing HTTP module installs its query-string log redaction.
from mvs_index.collection import http as _existing_http  # noqa: F401
from mvs_index.collection.clock import Clock, SystemClock
from mvs_index.collection.errors import HttpRateLimitError, ProviderError

USER_AGENT = "MVS-Index/0.1 (+https://github.com/MASARIwot/MVS-Index)"

Params = Mapping[str, str | int] | Sequence[tuple[str, str | int]]


def _rate_reset(response: httpx.Response) -> str | None:
    if response.headers.get("X-RateLimit-Remaining") == "0":
        return response.headers.get("X-RateLimit-Reset")
    return None


@dataclass(frozen=True)
class ConditionalResponse:
    data: bytes | None
    etag: str | None = None
    not_modified: bool = False


class _Redirect(Exception):
    def __init__(self, location: str) -> None:
        super().__init__("redirect")
        self.location = location


class SourceHttpClient:
    """One provider's transport. Credentials are sent only to that provider's API host."""

    def __init__(
        self,
        provider: str,
        allowed_hosts: set[str],
        *,
        interval_seconds: float = 1.0,
        api_host: str | None = None,
        headers: Mapping[str, str] | None = None,
        auth_params: Mapping[str, str] | None = None,
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Clock | None = None,
        user_agent: str = USER_AGENT,
    ) -> None:
        self._user_agent = user_agent
        self.provider = provider
        self._allowed_hosts = frozenset(allowed_hosts)
        self._interval = interval_seconds
        self._api_host = api_host
        self._headers = dict(headers or {})
        self._auth_params = dict(auth_params or {})
        self._timeout = timeout_seconds
        self._transport = transport
        self._sleep = sleep
        self._monotonic = monotonic
        self._clock = clock or SystemClock()
        self._last_finished: float | None = None
        self._lock: asyncio.Lock | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def _current_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            self._lock = asyncio.Lock()
            self._loop = loop
        return self._lock

    async def request(
        self,
        url: str,
        *,
        params: Params | None = None,
        form: Mapping[str, str] | None = None,
        accept: str | None = None,
        max_bytes: int = 20_000_000,
        allow_404: bool = False,
        follow_redirects: bool = False,
        body: Mapping[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> bytes | None:
        for attempt in range(4):
            try:
                response = await self._request(
                    url,
                    params=params,
                    form=form,
                    body=body,
                    timeout_seconds=timeout_seconds,
                    accept=accept,
                    max_bytes=max_bytes,
                    allow_404=allow_404,
                    follow_redirects=follow_redirects,
                )
                return response.data
            except _Redirect as redirect:
                if attempt == 3:
                    raise ProviderError(f"{self.provider}: too many redirects") from None
                url = urljoin(url, redirect.location)
                params = None
        raise ProviderError(f"{self.provider}: too many redirects")

    async def conditional(
        self,
        url: str,
        *,
        etag: str | None = None,
        params: Params | None = None,
        accept: str | None = None,
        allow_404: bool = False,
    ) -> ConditionalResponse:
        """GET a resource, reusing a stored ETag when the caller has one."""
        return await self._request(
            url,
            params=params,
            form=None,
            accept=accept,
            max_bytes=20_000_000,
            allow_404=allow_404,
            follow_redirects=False,
            etag=etag,
        )

    async def _request(
        self,
        url: str,
        *,
        params: Params | None,
        form: Mapping[str, str] | None,
        accept: str | None,
        max_bytes: int,
        allow_404: bool,
        follow_redirects: bool,
        body: Mapping[str, Any] | None = None,
        timeout_seconds: float | None = None,
        etag: str | None = None,
    ) -> ConditionalResponse:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if (
            parsed.scheme != "https"
            or host not in self._allowed_hosts
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            raise ProviderError(f"{self.provider}: request host is not allowed")

        headers = {"User-Agent": self._user_agent}
        if accept:
            headers["Accept"] = accept
        if etag:
            headers["If-None-Match"] = etag
        posting = form is not None or body is not None
        query: list[tuple[str, str | int]]
        if params is None:
            query = []
        elif isinstance(params, Mapping):
            query = list(params.items())
        else:
            query = list(params)
        if host == self._api_host:
            headers.update(self._headers)
            query.extend(self._auth_params.items())

        async with self._current_lock():
            if self._last_finished is not None:
                remaining = self._interval - (self._monotonic() - self._last_finished)
                if remaining > 0:
                    await self._sleep(remaining)
            try:
                async with (
                    httpx.AsyncClient(
                        timeout=timeout_seconds or self._timeout,
                        follow_redirects=False,
                        transport=self._transport,
                    ) as client,
                    client.stream(
                        "POST" if posting else "GET",
                        url,
                        params=query or None,
                        data=dict(form) if form is not None else None,
                        json=dict(body) if body is not None else None,
                        headers=headers,
                    ) as response,
                ):
                    status = response.status_code
                    if (
                        follow_redirects
                        and not posting
                        and status in (301, 302, 303, 307, 308)
                        and response.headers.get("Location")
                    ):
                        raise _Redirect(response.headers["Location"])
                    if status == 404 and allow_404:
                        return ConditionalResponse(None)
                    if status == 304 and etag:
                        return ConditionalResponse(None, etag, not_modified=True)
                    if status == 429:
                        limited = HttpRateLimitError(
                            f"{self.provider}: HTTP 429",
                            response.headers.get("Retry-After"),
                        )
                        limited.rate_reset = _rate_reset(response)
                        raise limited
                    if not 200 <= status < 300:
                        error = ProviderError(f"{self.provider}: HTTP {status}")
                        error.status_code = status
                        if status == 503 and response.headers.get("Retry-After"):
                            raise HttpRateLimitError(
                                f"{self.provider}: HTTP 503",
                                response.headers.get("Retry-After"),
                            )
                        if status == 403:
                            error.retry_after = response.headers.get("Retry-After")
                            error.rate_reset = _rate_reset(response)
                        raise error
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise ProviderError(f"{self.provider}: response is too large")
                        chunks.append(chunk)
                    return ConditionalResponse(b"".join(chunks), response.headers.get("ETag"))
            except (httpx.HTTPError, httpx.InvalidURL):
                raise ProviderError(f"{self.provider}: request failed") from None
            finally:
                self._last_finished = self._monotonic()

    async def get(self, url: str, **kwargs: Any) -> bytes:
        data = await self.request(url, **kwargs)
        if data is None:
            raise ProviderError(f"{self.provider}: empty response")
        return data

    async def json(self, url: str, **kwargs: Any) -> Any:
        data = await self.request(url, **kwargs)
        if data is None:
            return None
        return self.decode(data)

    def decode(self, data: bytes) -> Any:
        try:
            return json.loads(data)
        except (ValueError, UnicodeDecodeError):
            raise ProviderError(f"{self.provider}: invalid JSON") from None
