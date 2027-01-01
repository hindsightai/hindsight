"""Unit tests for Grok remote-MCP tool construction."""

import pytest

from hindsight_grok import (
    DEFAULT_ALLOWED_TOOLS,
    HindsightError,
    build_mcp_tool,
    configure,
    mcp_server_url,
    normalize_authorization_token,
)
from hindsight_grok.mcp import DESTRUCTIVE_MCP_TOOLS


def test_normalize_strips_bearer_prefix():
    assert normalize_authorization_token("Bearer hsk_abc") == "hsk_abc"
    assert normalize_authorization_token("bearer hsk_abc") == "hsk_abc"
    assert normalize_authorization_token("  hsk_abc  ") == "hsk_abc"


def test_normalize_rejects_empty():
    with pytest.raises(HindsightError, match="empty"):
        normalize_authorization_token("Bearer ")


def test_mcp_server_url_single_bank_trailing_slash():
    assert mcp_server_url("user-123") == "https://api.hindsight.ai/mcp/user-123/"


def test_mcp_server_url_without_trailing_slash():
    assert mcp_server_url("user-123", trailing_slash=False) == "https://api.hindsight.ai/mcp/user-123"


def test_mcp_server_url_strips_api_base_slash():
    url = mcp_server_url("alice", hindsight_api_url="http://localhost:8888/")
    assert url == "http://localhost:8888/mcp/alice/"


def test_mcp_server_url_encodes_unsafe_characters():
    url = mcp_server_url("team a")
    assert url == "https://api.hindsight.ai/mcp/team%20a/"


def test_mcp_server_url_keeps_colon_bank_ids():
    url = mcp_server_url("grok-bot::sales-researcher")
    assert url == "https://api.hindsight.ai/mcp/grok-bot::sales-researcher/"


@pytest.mark.parametrize("bank_id", ["", "  ", "a/b", ".", ".."])
def test_mcp_server_url_rejects_bad_bank(bank_id):
    with pytest.raises(HindsightError):
        mcp_server_url(bank_id)


def test_build_mcp_tool_default_shape():
    tool = build_mcp_tool(bank_id="user-123", api_key="hsk_secret")
    assert tool["type"] == "mcp"
    assert tool["server_url"] == "https://api.hindsight.ai/mcp/user-123/"
    assert tool["server_label"] == "hindsight"
    assert tool["allowed_tools"] == ["retain", "recall", "reflect"]
    assert tool["authorization"] == "hsk_secret"
    assert "headers" not in tool
    assert "Bearer" not in tool["authorization"]
    for destructive in DESTRUCTIVE_MCP_TOOLS:
        assert destructive not in tool["allowed_tools"]


def test_build_mcp_tool_strips_bearer_from_api_key():
    tool = build_mcp_tool(bank_id="user-123", api_key="Bearer hsk_secret")
    assert tool["authorization"] == "hsk_secret"


def test_build_mcp_tool_headers_style():
    tool = build_mcp_tool(
        bank_id="user-123",
        api_key="hsk_secret",
        authorization_style="headers",
    )
    assert "authorization" not in tool
    assert tool["headers"]["Authorization"] == "Bearer hsk_secret"


def test_build_mcp_tool_custom_allowed_tools():
    tool = build_mcp_tool(
        bank_id="user-123",
        api_key="hsk_secret",
        allowed_tools=["recall", "reflect"],
    )
    assert tool["allowed_tools"] == ["recall", "reflect"]


def test_build_mcp_tool_rejects_empty_allowed_tools():
    with pytest.raises(HindsightError, match="allowed_tools"):
        build_mcp_tool(bank_id="user-123", api_key="hsk_secret", allowed_tools=[])


def test_build_mcp_tool_requires_api_key(monkeypatch):
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)
    with pytest.raises(HindsightError, match="API key"):
        build_mcp_tool(bank_id="user-123")


def test_build_mcp_tool_reads_env_key(monkeypatch):
    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_from_env")
    tool = build_mcp_tool(bank_id="user-123")
    assert tool["authorization"] == "hsk_from_env"


def test_build_mcp_tool_uses_configure():
    configure(api_key="hsk_cfg", hindsight_api_url="http://localhost:8888")
    tool = build_mcp_tool(bank_id="bank-a")
    assert tool["authorization"] == "hsk_cfg"
    assert tool["server_url"] == "http://localhost:8888/mcp/bank-a/"


def test_build_mcp_tool_server_url_override_keeps_caller_slash():
    tool = build_mcp_tool(
        bank_id="user-123",
        api_key="hsk_secret",
        server_url="https://api.hindsight.ai/mcp/user-123",
    )
    assert tool["server_url"] == "https://api.hindsight.ai/mcp/user-123"


def test_default_allowed_tools_are_memory_ops_only():
    assert DEFAULT_ALLOWED_TOOLS == ("retain", "recall", "reflect")
