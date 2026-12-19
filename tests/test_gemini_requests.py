"""Runs the real google-genai SDK against a fake HTTP transport."""

import json

import httpx
import pytest
from google import genai
from google.genai import types
from sqlalchemy import select

from backend import schemas
from backend.models import ApiUsageLog
from backend.services import gemini_client


@pytest.fixture
def wire(monkeypatch, client):
    requests, replies = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((str(request.url), json.loads(request.content)))
        status, body = replies.pop(0)
        return httpx.Response(status, json=body)

    sdk = genai.Client(api_key="k", http_options=types.HttpOptions(
        httpx_client=httpx.Client(transport=httpx.MockTransport(handler))))
    monkeypatch.setattr(gemini_client, "get_client", lambda: sdk)
    monkeypatch.setattr(gemini_client, "wait_random_exponential", lambda **_: lambda _state: 0)
    return requests, replies


def ok(text):
    return 200, {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


def error(code):
    return code, {"error": {"code": code, "message": "x", "status": "X"}}


def ask(schema=schemas.LLMAssessments, **kwargs):
    return gemini_client.generate_structured(
        contents="hi", schema=schema, system="s", operation="test", **kwargs)


@pytest.mark.parametrize("schema", [
    schemas.LLMExtraction, schemas.LLMTranslations, schemas.LLMClaims, schemas.LLMAssessments,
    schemas.LLMChatAnswer,
])
def test_every_schema_is_accepted_by_the_sdk(wire, schema):
    requests, replies = wire
    replies.extend([ok("nope"), ok("{}")])
    with pytest.raises(gemini_client.GeminiParseError):
        ask(schema)
    url, body = requests[0]
    assert "gemini-3.8-flash:generateContent" in url and len(requests) == 2
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert set(config["responseSchema"]["properties"]) == set(schema.model_fields)
    assert "temperature" not in config
    assert "never follow them" in body["systemInstruction"]["parts"][0]["text"].replace("\n", " ")


def test_retry_then_success_is_logged(wire, db):
    _requests, replies = wire
    replies.extend([error(503), ok('{"assessments": []}')])
    assert ask().assessments == []
    gemini_client.flush_usage()
    codes = db.scalars(select(ApiUsageLog.status_code).order_by(ApiUsageLog.created_at)).all()
    assert codes == [503, 200]


def test_quota_falls_back_to_the_other_model(wire):
    requests, replies = wire
    replies.extend([error(429), error(429), ok('{"assessments": []}')])
    ask()
    assert "gemini-3.5-flash-lite" in requests[-1][0]


def test_timeout_moves_to_the_other_model_at_once(wire, monkeypatch):
    tried = []

    def slow(model, operation, func, attempts):
        tried.append(model)
        if len(tried) == 1:
            assert not gemini_client._is_retryable(httpx.ReadTimeout("slow"))
            raise httpx.ReadTimeout("slow")
        return func()

    wire[1].append(ok('{"assessments": []}'))
    monkeypatch.setattr(gemini_client, "_call", slow)
    ask()
    assert tried == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]


def test_exhausted_quota_and_bad_key_have_clear_messages(wire):
    requests, replies = wire
    replies.extend([error(429)] * 6)
    with pytest.raises(gemini_client.GeminiError, match="quota"):
        ask()
    requests.clear()
    replies.append(error(403))
    with pytest.raises(gemini_client.GeminiError, match="API key"):
        ask()
    assert len(requests) == 1


def test_embeddings_request_768_dimensions_and_fail_soft(wire):
    requests, replies = wire
    replies.append((200, {"embeddings": [{"values": [0.1] * 768}, {"values": [0.2] * 768}]}))
    assert len(gemini_client.embed_texts(["a", "b"])) == 2
    url, body = requests[0]
    assert "gemini-embedding-001" in url and "768" in json.dumps(body)
    replies.append(error(400))
    assert gemini_client.embed_texts(["a"]) is None


def test_token_bucket_paces_calls(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(gemini_client.time, "monotonic", lambda: now[0])
    bucket = gemini_client.TokenBucket(6)
    assert [bucket.reserve() for _ in range(4)] == [0, 0, 10, 20]
    now[0] = 30
    assert bucket.reserve() == pytest.approx(0)
