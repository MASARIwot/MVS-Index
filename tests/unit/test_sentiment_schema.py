from decimal import Decimal

import pytest

from mvs_index.analysis.sentiment import (
    SentimentPayloadError,
    clip_headline,
    parse_sentiment_object,
)


def test_schema_payload_keeps_score_and_reason() -> None:
    sentiment = parse_sentiment_object('{"score": 0.4, "reason": "Positive product news."}')
    assert sentiment.score == Decimal("0.4000")
    assert sentiment.reason == "Positive product news."


def test_score_outside_range_is_rejected() -> None:
    with pytest.raises(SentimentPayloadError):
        parse_sentiment_object('{"score": 1.5, "reason": "Too high."}')
    with pytest.raises(SentimentPayloadError):
        parse_sentiment_object('{"score": -1.01, "reason": "Too low."}')


def test_extra_fields_and_empty_reason_are_rejected() -> None:
    with pytest.raises(SentimentPayloadError):
        parse_sentiment_object('{"score": 0.1, "reason": "Ok", "label": "up"}')
    with pytest.raises(SentimentPayloadError):
        parse_sentiment_object('{"score": 0.1, "reason": "   "}')


def test_non_json_is_rejected() -> None:
    with pytest.raises(SentimentPayloadError):
        parse_sentiment_object("score=0.2")


def test_headline_clip_bounds_prompt_length() -> None:
    clipped = clip_headline("x" * 800)
    assert len(clipped) == 500
