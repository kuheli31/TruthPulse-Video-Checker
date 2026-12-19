import httpx
import pytest

from backend.services import search_connectors as sc


@pytest.mark.parametrize("body, calls", [
    ('{"errors": ["The API key is malformed"]}', 1),
    ('{"errors": ["The query has a syntax error"]}', 2),
])
def test_only_a_rejected_key_pauses_a_connector(monkeypatch, body, calls):
    monkeypatch.setattr(sc, "_paused_until", {})
    seen = []

    def connector(query):
        seen.append(query)
        request = httpx.Request("GET", "https://gnews.io/api/v4/search")
        response = httpx.Response(400, text=body, request=request)
        raise httpx.HTTPStatusError("bad request", request=request, response=response)

    assert sc._run("gnews", connector, "a") == []
    assert sc._run("gnews", connector, "b") == []
    assert len(seen) == calls
