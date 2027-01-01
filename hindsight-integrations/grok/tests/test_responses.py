"""Unit tests for Grok Responses API request building and mocked HTTP."""

from __future__ import annotations

import io
import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from hindsight_grok import (
    HindsightError,
    build_mcp_tool,
    build_responses_request,
    create_response,
    function_tool_definitions,
    responses_url,
)


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], status: int = 200):
        self._payload = payload
        self.status = status

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_responses_url_default():
    assert responses_url() == "https://api.grok.com/v1/responses"


def test_build_responses_request_mcp_shape():
    tool = build_mcp_tool(bank_id="user-123", api_key="hsk_secret")
    payload = build_responses_request(
        input=[{"role": "user", "content": "What do you remember about me?"}],
        tools=[tool],
        model="grok-4.7",
    )
    assert payload["model"] == "grok-4.7"
    assert payload["tools"][0]["type"] == "mcp"
    assert payload["tools"][0]["server_url"] == "https://api.hindsight.ai/mcp/user-123/"
    assert payload["tools"][0]["authorization"] == "hsk_secret"
    assert payload["tools"][0]["allowed_tools"] == ["retain", "recall", "reflect"]
    assert "previous_response_id" not in payload


def test_build_responses_request_function_shape():
    payload = build_responses_request(
        input="Remember that I like tea",
        tools=function_tool_definitions(),
        previous_response_id="resp_123",
    )
    assert payload["previous_response_id"] == "resp_123"
    assert all(t["type"] == "function" for t in payload["tools"])


def test_create_response_posts_json_with_bearer(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai_test_key")
    captured: dict[str, Any] = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["timeout"] = timeout
        captured["headers"] = {k.lower(): v for k, v in request.header_items()}
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeResponse({"id": "resp_1", "output": []})

    payload = build_responses_request(input="hi", tools=function_tool_definitions(include_retain=False))
    result = create_response(payload, urlopen=fake_urlopen, timeout=9.0)

    assert result["id"] == "resp_1"
    assert captured["url"] == "https://api.grok.com/v1/responses"
    assert captured["method"] == "POST"
    assert captured["timeout"] == 9.0
    assert captured["headers"]["authorization"] == "Bearer xai_test_key"
    assert captured["headers"]["content-type"] == "application/json"
    assert captured["body"]["tools"][0]["type"] == "function"


def test_create_response_requires_key(monkeypatch):
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    with pytest.raises(HindsightError, match="Grok API key"):
        create_response({"model": "grok-4.7", "input": "hi"}, urlopen=MagicMock())


def test_create_response_http_error(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai_test_key")

    class _HTTPError(Exception):
        pass

    import urllib.error

    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"bad key"}'),
        )

    with pytest.raises(HindsightError, match="HTTP 401"):
        create_response({"model": "grok-4.7", "input": "hi"}, urlopen=fake_urlopen)


def test_create_response_invalid_json(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai_test_key")

    class _Bad:
        def read(self):
            return b"not-json"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with pytest.raises(HindsightError, match="invalid JSON"):
        create_response({"model": "grok-4.7", "input": "hi"}, urlopen=lambda *a, **k: _Bad())
