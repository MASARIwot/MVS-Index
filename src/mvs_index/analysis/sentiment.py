from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

SCORE_MIN = Decimal(-1)
SCORE_MAX = Decimal(1)
REASON_MAX_LENGTH = 240
HEADLINE_PROMPT_MAX_LENGTH = 500
PROMPT_VERSION = "headline-v1"

SENTIMENT_JSON_SCHEMA: dict[str, object] = {
    "name": "headline_sentiment",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "score": {"type": "number", "minimum": -1, "maximum": 1},
            "reason": {"type": "string", "maxLength": REASON_MAX_LENGTH},
        },
        "required": ["score", "reason"],
        "additionalProperties": False,
    },
}


class SentimentPayloadError(ValueError):
    """The model response is not a usable headline sentiment object."""


@dataclass(frozen=True)
class HeadlineSentiment:
    """One schema-constrained headline score. Score stays in [-1, 1]."""

    score: Decimal
    reason: str


class SentimentProvider(Protocol):
    """Scores one stored headline. Callers depend on this, not a vendor SDK."""

    name: str
    model: str
    prompt_version: str
    enabled: bool

    async def score(self, headline: str, symbol: str) -> HeadlineSentiment:
        """Return a schema-constrained score for one headline."""


def clip_headline(headline: str) -> str:
    text = headline.strip()
    if len(text) <= HEADLINE_PROMPT_MAX_LENGTH:
        return text
    return text[:HEADLINE_PROMPT_MAX_LENGTH]


def parse_sentiment_object(payload: str) -> HeadlineSentiment:
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise SentimentPayloadError("sentiment payload is not JSON") from exc
    return sentiment_from_mapping(body)


def sentiment_from_mapping(body: Any) -> HeadlineSentiment:
    if not isinstance(body, dict):
        raise SentimentPayloadError("sentiment payload is not an object")
    extra = set(body) - {"score", "reason"}
    if extra:
        raise SentimentPayloadError("sentiment payload has extra fields")
    score = _score(body.get("score"))
    reason = _reason(body.get("reason"))
    return HeadlineSentiment(score=score, reason=reason)


def _score(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise SentimentPayloadError("sentiment score is missing")
    try:
        score = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise SentimentPayloadError("sentiment score is not a number") from exc
    if not score.is_finite() or score < SCORE_MIN or score > SCORE_MAX:
        raise SentimentPayloadError("sentiment score is outside [-1, 1]")
    return score.quantize(Decimal("0.0001"))


def _reason(value: Any) -> str:
    if not isinstance(value, str):
        raise SentimentPayloadError("sentiment reason is missing")
    reason = " ".join(value.split())
    if not reason:
        raise SentimentPayloadError("sentiment reason is empty")
    return reason[:REASON_MAX_LENGTH]
