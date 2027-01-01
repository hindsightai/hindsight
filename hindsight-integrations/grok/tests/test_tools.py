"""Unit tests for Grok function-calling definitions and Hindsight dispatch."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from hindsight_grok import (
    HindsightError,
    dispatch_tool_call,
    extract_output_text,
    function_call_outputs,
    function_tool_definitions,
)
from hindsight_grok.tools import RECALL_TOOL_NAME, REFLECT_TOOL_NAME, RETAIN_TOOL_NAME


def _mock_client():
    client = MagicMock()
    client.retain = MagicMock()
    client.recall = MagicMock()
    client.reflect = MagicMock()
    return client


def _recall_response(texts):
    return SimpleNamespace(results=[SimpleNamespace(text=t) for t in texts])


def test_function_tool_definitions_responses_api_shape():
    tools = function_tool_definitions()
    assert [t["name"] for t in tools] == [RETAIN_TOOL_NAME, RECALL_TOOL_NAME, REFLECT_TOOL_NAME]
    for tool in tools:
        assert tool["type"] == "function"
        assert "description" in tool
        assert tool["parameters"]["type"] == "object"
        assert "function" not in tool  # not the Chat Completions nested shape


def test_function_tool_definitions_can_omit_retain():
    tools = function_tool_definitions(include_retain=False)
    assert [t["name"] for t in tools] == [RECALL_TOOL_NAME, REFLECT_TOOL_NAME]


def test_dispatch_retain_calls_client():
    client = _mock_client()
    result = dispatch_tool_call(
        RETAIN_TOOL_NAME,
        {"content": "Prefers dark mode", "tags": ["ui"]},
        bank_id="user-123",
        client=client,
    )
    assert result == "Memory stored successfully."
    client.retain.assert_called_once_with(bank_id="user-123", content="Prefers dark mode", tags=["ui"])


def test_dispatch_retain_accepts_json_string():
    client = _mock_client()
    dispatch_tool_call(
        RETAIN_TOOL_NAME,
        '{"content": "Likes tea"}',
        bank_id="user-123",
        client=client,
    )
    client.retain.assert_called_once_with(bank_id="user-123", content="Likes tea")


def test_dispatch_recall_formats_results():
    client = _mock_client()
    client.recall.return_value = _recall_response(["Prefers dark mode", "Likes tea"])
    result = dispatch_tool_call(
        RECALL_TOOL_NAME,
        {"query": "preferences"},
        bank_id="user-123",
        client=client,
        budget="low",
        max_tokens=512,
    )
    assert result == "1. Prefers dark mode\n2. Likes tea"
    client.recall.assert_called_once_with(
        bank_id="user-123",
        query="preferences",
        budget="low",
        max_tokens=512,
    )


def test_dispatch_recall_empty():
    client = _mock_client()
    client.recall.return_value = _recall_response([])
    result = dispatch_tool_call(RECALL_TOOL_NAME, {"query": "nothing"}, bank_id="user-123", client=client)
    assert result == "No relevant memories found."


def test_dispatch_reflect_returns_text():
    client = _mock_client()
    client.reflect.return_value = SimpleNamespace(text="They prefer dark mode.")
    result = dispatch_tool_call(
        REFLECT_TOOL_NAME,
        {"query": "UI taste?"},
        bank_id="user-123",
        client=client,
    )
    assert result == "They prefer dark mode."
    client.reflect.assert_called_once()
    assert client.reflect.call_args.kwargs["bank_id"] == "user-123"
    assert client.reflect.call_args.kwargs["query"] == "UI taste?"


def test_dispatch_unknown_tool():
    with pytest.raises(HindsightError, match="Unknown function"):
        dispatch_tool_call("delete_bank", {}, bank_id="user-123", client=_mock_client())


def test_dispatch_rejects_bad_json():
    with pytest.raises(HindsightError, match="not valid JSON"):
        dispatch_tool_call(RECALL_TOOL_NAME, "{", bank_id="user-123", client=_mock_client())


def test_dispatch_retain_requires_content():
    with pytest.raises(HindsightError, match="content"):
        dispatch_tool_call(RETAIN_TOOL_NAME, {}, bank_id="user-123", client=_mock_client())


def test_function_call_outputs_dispatches_and_skips_messages():
    client = _mock_client()
    client.recall.return_value = _recall_response(["Prefers dark mode"])
    output = [
        {"type": "message", "content": [{"type": "output_text", "text": "thinking"}]},
        {
            "type": "function_call",
            "call_id": "call_1",
            "name": RECALL_TOOL_NAME,
            "arguments": '{"query": "ui"}',
        },
    ]
    results = function_call_outputs(output, bank_id="user-123", client=client)
    assert results == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": "1. Prefers dark mode",
        }
    ]


def test_function_call_outputs_unknown_name_returns_error_json():
    results = function_call_outputs(
        [{"type": "function_call", "call_id": "call_x", "name": "delete_bank", "arguments": "{}"}],
        bank_id="user-123",
        client=_mock_client(),
    )
    assert results[0]["call_id"] == "call_x"
    assert "Unknown function" in results[0]["output"]


def test_function_call_outputs_handler_error_returns_error_json():
    client = _mock_client()
    client.retain.side_effect = RuntimeError("boom")
    results = function_call_outputs(
        [
            {
                "type": "function_call",
                "call_id": "call_r",
                "name": RETAIN_TOOL_NAME,
                "arguments": '{"content": "x"}',
            }
        ],
        bank_id="user-123",
        client=client,
    )
    assert "hindsight_retain failed" in results[0]["output"]


def test_extract_output_text_from_message_parts():
    text = extract_output_text(
        {
            "output": [
                {"type": "function_call", "name": RECALL_TOOL_NAME},
                {"type": "message", "content": [{"type": "output_text", "text": "Hello"}]},
            ]
        }
    )
    assert text == "Hello"
