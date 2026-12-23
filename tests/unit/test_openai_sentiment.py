import json
from decimal import Decimal
from pathlib import Path

import pytest

from mvs_index.analysis.factory import live_sentiment_provider
from mvs_index.analysis.http import SentimentRequestError
from mvs_index.analysis.openai_sentiment import OPENAI_CHAT_URL, OpenAiSentimentProvider
from mvs_index.analysis.sentiment import SENTIMENT_JSON_SCHEMA, SentimentPayloadError
from mvs_index.settings import Settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class FakePoster:
    def __init__(self, body: str, fail: bool = False) -> None:
        self.body = body
        self.fail = fail
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def post_json(self, url: str, payload: dict[str, object]) -> str:
        self.calls.append((url, payload))
        if self.fail:
            raise SentimentRequestError("sentiment model request failed")
        return self.body


@pytest.mark.asyncio
async def test_openai_provider_sends_json_schema_and_reads_fixture() -> None:
    poster = FakePoster((FIXTURES / "openai_sentiment.json").read_text(encoding="utf-8"))
    provider = OpenAiSentimentProvider(poster, model="gpt-4o-mini")
    sentiment = await provider.score("Nintendo announces a new console", "7974.T")
    assert sentiment.score == Decimal("0.4000")
    assert sentiment.reason == "Positive product news."
    assert poster.calls[0][0] == OPENAI_CHAT_URL
    payload = poster.calls[0][1]
    assert payload["model"] == "gpt-4o-mini"
    response_format = payload["response_format"]
    assert isinstance(response_format, dict)
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"] == SENTIMENT_JSON_SCHEMA
    messages = payload["messages"]
    assert isinstance(messages, list)
    user = messages[1]
    assert isinstance(user, dict)
    assert "Nintendo announces a new console" in str(user["content"])
    assert "7974.T" in str(user["content"])


@pytest.mark.asyncio
async def test_openai_provider_rejects_out_of_schema_content() -> None:
    body = {
        "choices": [
            {"message": {"content": json.dumps({"score": 3, "reason": "Not in range"})}}
        ]
    }
    provider = OpenAiSentimentProvider(FakePoster(json.dumps(body)), model="gpt-4o-mini")
    with pytest.raises(SentimentPayloadError):
        await provider.score("A headline", "NFLX")


@pytest.mark.asyncio
async def test_openai_provider_wraps_request_failures() -> None:
    provider = OpenAiSentimentProvider(FakePoster("{}", fail=True), model="gpt-4o-mini")
    with pytest.raises(SentimentRequestError):
        await provider.score("A headline", "NFLX")


def test_missing_key_disables_live_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://mvs_index:unused@localhost:5432/mvs_index")
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-not-for-production")
    monkeypatch.setenv("ADMIN_GATEWAY_TOKEN", "test-admin-gateway-token")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "unused-hash")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    provider = live_sentiment_provider(Settings())
    assert provider.enabled is False
    assert provider.name == "disabled"
