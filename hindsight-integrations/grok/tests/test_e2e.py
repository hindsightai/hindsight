"""Optional live checks against Grok and Hindsight.

Skipped unless both ``XAI_API_KEY`` and ``HINDSIGHT_API_KEY`` are set. These
tests are the real-LLM bucket (``requires_real_llm``): excluded from
deterministic CI via ``-m "not requires_real_llm"``.
"""

from __future__ import annotations

import os
import uuid

import pytest

from hindsight_grok import (
    build_mcp_tool,
    build_responses_request,
    create_response,
    extract_output_text,
    function_call_outputs,
    function_tool_definitions,
)

pytestmark = pytest.mark.requires_real_llm

_HAS_KEYS = bool(os.getenv("XAI_API_KEY") and os.getenv("HINDSIGHT_API_KEY"))
requires_keys = pytest.mark.skipif(
    not _HAS_KEYS,
    reason="XAI_API_KEY and HINDSIGHT_API_KEY must both be set for live Grok + Hindsight checks",
)


@requires_keys
def test_live_remote_mcp_recall():
    bank_id = os.getenv("HINDSIGHT_BANK_ID", f"grok-e2e-{uuid.uuid4().hex[:8]}")
    tool = build_mcp_tool(bank_id=bank_id)
    payload = build_responses_request(
        input="Reply with the single word pong. Do not call any tools.",
        tools=[tool],
    )
    response = create_response(payload)
    assert response.get("id")
    # A successful MCP handshake is enough: the model may or may not call tools
    # for this prompt. Failure to connect surfaces as an API error instead.
    assert "output" in response or extract_output_text(response)


@requires_keys
def test_live_function_calling_round_trip():
    from hindsight_client import Hindsight

    bank_id = os.getenv("HINDSIGHT_BANK_ID", f"grok-e2e-{uuid.uuid4().hex[:8]}")
    client = Hindsight(
        base_url=os.getenv("HINDSIGHT_API_URL", "https://api.hindsight.ai"),
        api_key=os.environ["HINDSIGHT_API_KEY"],
    )
    tools = function_tool_definitions()
    first = create_response(
        build_responses_request(
            input="Call hindsight_retain with content 'Grok e2e prefers tea'. Then stop.",
            tools=tools,
        )
    )
    outputs = function_call_outputs(first.get("output") or [], bank_id=bank_id, client=client)
    assert outputs, "model did not emit a function_call"
    second = create_response(
        build_responses_request(
            input=outputs,
            tools=tools,
            previous_response_id=first.get("id"),
        )
    )
    assert second.get("id")
