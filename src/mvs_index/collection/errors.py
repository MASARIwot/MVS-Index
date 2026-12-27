from __future__ import annotations

import html
import logging
import re
from collections.abc import Iterable
from datetime import date
from urllib.parse import quote, quote_plus

logger = logging.getLogger(__name__)

REDACTED = "[redacted]"
_QUERY = re.compile(r"(?:\?|%3f|%253f|\\u003f|#)[^\r\n]*", re.IGNORECASE)
_USERINFO = re.compile(r"([a-z][a-z0-9+.-]*://)[^\s/]*@", re.IGNORECASE)
_HEADER = re.compile(
    r"\b((?:proxy-)?authorization|(?:set-)?cookie)\b[\"']?\s*[:=][^\r\n]*",
    re.IGNORECASE,
)
_CREDENTIAL = re.compile(
    r"""(?P<prefix>["']?[\w-]*(?:api[_-]?key|apikey|token|secret|password|passwd|crumb|key)"""
    r"""["']?\s*[:=]\s*)"""
    r"""(?P<value>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;&]+)""",
    re.IGNORECASE | re.VERBOSE,
)
_AUTH_SCHEME = re.compile(r"\b(Bearer|Basic)\s+[^\s,;]+", re.IGNORECASE)


class ProviderError(RuntimeError):
    """A provider failed or returned an unusable payload."""

    logged: bool = False
    safe_description: str | None = None
    status_code: int | None = None
    retry_after: str | None = None
    rate_reset: str | None = None


class NewsLicenseError(ProviderError):
    """A news feed no longer declares the license required for reuse."""


class HttpRateLimitError(ProviderError):
    """A provider responded with HTTP 429."""

    def __init__(self, message: str, retry_after: str | None) -> None:
        super().__init__(message)
        self.status_code = 429
        self.retry_after = retry_after


class AniListCooldownError(ProviderError):
    """AniList requests are paused because of a rate limit."""


def sanitize_text(text: str, secrets: Iterable[str] = ()) -> str:
    """Remove credentials, URL queries, and fragments from a log message."""
    values = {
        value
        for secret in secrets
        if secret
        for value in (secret, quote(secret, safe=""), quote_plus(secret, safe=""))
    }
    ordered = sorted(values, key=len, reverse=True)
    for value in ordered:
        text = text.replace(value, REDACTED)
    text = html.unescape(text)
    for value in ordered:
        text = text.replace(value, REDACTED)
    text = _USERINFO.sub(rf"\1{REDACTED}@", text)
    text = _QUERY.sub(REDACTED, text)
    text = _HEADER.sub(rf"\1: {REDACTED}", text)
    text = _AUTH_SCHEME.sub(rf"\1 {REDACTED}", text)
    text = _CREDENTIAL.sub(lambda match: f"{match.group('prefix')}{REDACTED}", text)
    return " ".join(text.split())


def describe_error(exc: BaseException, secrets: Iterable[str] = ()) -> str:
    if isinstance(exc, ProviderError) and exc.safe_description is not None:
        return sanitize_text(exc.safe_description, secrets)
    secrets = tuple(secrets)
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        message = sanitize_text(str(current), secrets)
        name = type(current).__name__
        part = f"{name}: {message}" if message else name
        if part not in parts:
            parts.append(part)
        if current.__cause__ is not None:
            current = current.__cause__
        elif not current.__suppress_context__:
            current = current.__context__
        else:
            current = None
    return " | ".join(parts)[:1000]


def log_provider_failure(
    symbol: str,
    start: date,
    end: date,
    provider: str,
    exc: BaseException,
) -> None:
    logger.warning(
        "price collection failed ticker=%s start=%s end=%s provider=%s error=%s",
        symbol,
        start.isoformat(),
        end.isoformat(),
        provider,
        describe_error(exc),
    )
