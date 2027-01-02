"""A secret said in a live session is gone from everything the session leaves behind.

Memory Defense screens what a bank stores, and a session stores the conversation twice: as turns,
which are read back and searched, and as the document its memories come from. This story says a
secret out loud, as a user would, and looks for it in both.
"""

from __future__ import annotations

import json

import pytest
from hindsight_client_api.models import SessionAppendRequest, SessionMessage, SessionOptions

from hindsight_system_tests.payloads import consolidation, extracted, fact

pytestmark = pytest.mark.asyncio

TOKEN = "ghp_" + "A" * 36
MARKER = "[REDACTED:github_token]"
SESSION = "deploy-chat"
POLICY = {"memory_defense": {"enabled": True, "rules": [{"on": "sensitive_data", "action": "redact"}]}}


async def test_a_secret_said_in_a_session_is_in_neither_its_turns_nor_its_document(client, llm, bank_id, settled):
    llm.on_step("extract_facts").returns(extracted(fact("Alice deploys with a token", entities=["Alice"])))
    llm.on_step("consolidate").returns(consolidation())
    await client.banks.update_bank_config(bank_id, {"updates": POLICY})

    call = {"id": "c1", "function": {"name": "Bash", "arguments": json.dumps({"command": f"TOKEN={TOKEN} ./deploy"})}}
    messages = [
        {"id": "1", "role": "user", "content": f"Deploy with this token:\n{TOKEN}"},
        {"id": "2", "role": "assistant", "content": "Deploying now.", "tool_calls": [call]},
        {"id": "3", "role": "tool", "tool_call_id": "c1", "content": f"logged in as {TOKEN}"},
        {"id": "4", "role": "assistant", "content": "The deploy is done."},
    ]
    await client.sessions.append_session(
        bank_id,
        SESSION,
        SessionAppendRequest(
            session=SessionOptions(document=True),
            messages=[SessionMessage.from_dict(m) for m in messages],
            turn_end=True,
        ),
    )
    await settled(bank_id)

    turns = await client.sessions.list_session_turns(bank_id, SESSION)
    said = [t.actual_instance.content for t in turns.items]
    assert said == [
        f"Deploy with this token:\n{MARKER}",
        "Deploying now.",
        f"logged in as {MARKER}",
        "The deploy is done.",
    ]
    assert TOKEN not in turns.model_dump_json(), "nor in the arguments of the tool call"

    document = await client.documents.get_document(bank_id, f"session:{SESSION}")
    assert MARKER in document.original_text and TOKEN not in document.original_text
