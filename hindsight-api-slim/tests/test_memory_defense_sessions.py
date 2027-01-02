"""A session's messages go through the bank's Memory Defense policy before they are stored.

The turns, the watcher's state and the session's moments are all built from the messages, and none
of them passes through a retain.
"""

import asyncio
import json
import uuid

import pytest

from hindsight_api.engine.sessions.models import SessionAppendRequest, SessionMessage, SessionOptions, SessionState
from hindsight_api.engine.sessions.screening import BLOCKED_PLACEHOLDER
from hindsight_api.extensions.memory_defense import apply_redaction
from tests.conftest import enable_audit_default

SECRET = "ghp_" + "A" * 36
MARKER = "[REDACTED:github_token]"


async def _bank(api_client, action: str | None) -> str:
    bank = f"md-sess-{uuid.uuid4().hex[:8]}"
    await api_client.put(f"/v1/default/banks/{bank}", json={})
    if action:
        policy = {"enabled": True, "rules": [{"on": "sensitive_data", "action": action}]}
        r = await api_client.patch(f"/v1/default/banks/{bank}/config", json={"updates": {"memory_defense": policy}})
        assert r.status_code == 200, r.text
    return bank


def _conversation() -> list[SessionMessage]:
    """A secret in each place a message can carry one."""
    edit = {"file_path": ".env", "edits": [{"new_string": f"TOKEN={SECRET}\nDEBUG=1"}]}
    return [
        SessionMessage(id="u1", role="user", content=f"deploy with\n{SECRET}"),
        SessionMessage(
            id="a1",
            role="assistant",
            content=[{"type": "text", "text": f"Writing {SECRET} to .env"}],
            tool_calls=[
                {"id": "c1", "function": {"name": "Edit", "arguments": json.dumps(edit)}},
                {"id": "c2", "function": {"name": "Bash", "arguments": {"command": f"export T={SECRET}"}}},
            ],
        ),
        SessionMessage(id="t1", role="tool", tool_call_id="c1", content=json.dumps({"out": f"ok\n{SECRET}"})),
    ]


async def _stored_everywhere(memory, bank: str) -> str:
    """Every row the append wrote, as text."""
    async with memory._pool.acquire() as conn:
        rows = [
            r["j"]
            for table in ("sessions", "session_turns", "session_moments")
            for r in await conn.fetch(f"SELECT row_to_json(t)::text AS j FROM {table} t WHERE bank_id = $1", bank)
        ]
    return "\n".join(rows)


async def _turns(api_client, bank: str) -> list[dict]:
    r = await api_client.get(f"/v1/default/banks/{bank}/sessions/s/turns")
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def _append(memory, request_context, bank: str, messages: list[SessionMessage], **kwargs):
    # No document and no check: what is left is what the append itself stores.
    request = SessionAppendRequest(
        messages=messages, session=SessionOptions(document=False, thoughts=kwargs.pop("thoughts", False)), **kwargs
    )
    return await memory.sessions.append(bank, "s", request, request_context=request_context)


@pytest.fixture
def no_checks(memory, monkeypatch):
    async def _not_queued(*args, **kwargs):
        return None

    monkeypatch.setattr(memory.sessions, "_queue_sync", _not_queued)


async def test_secrets_are_redacted_wherever_a_message_carries_them(api_client, memory, request_context, no_checks):
    bank = await _bank(api_client, "redact")
    await _append(
        memory,
        request_context,
        bank,
        _conversation(),
        thoughts=True,
        state=SessionState(thought_query=f"rules about {SECRET}"),
    )

    stored = await _stored_everywhere(memory, bank)
    assert "watch_state" in stored and SECRET not in stored
    user, assistant, tool = await _turns(api_client, bank)
    assert user["content"] == f"deploy with\n{MARKER}"
    assert assistant["content"] == f"Writing {MARKER} to .env"
    edit, command = (c["function"]["arguments"] for c in assistant["tool_calls"])
    # Still the JSON the tool was called with.
    assert json.loads(edit) == {"file_path": ".env", "edits": [{"new_string": f"TOKEN={MARKER}\nDEBUG=1"}]}
    assert command == {"command": f"export T={MARKER}"}
    assert json.loads(tool["content"]) == {"out": f"ok\n{MARKER}"}


async def test_without_a_policy_messages_are_stored_as_sent(api_client, memory, request_context, no_checks):
    bank = await _bank(api_client, None)
    await _append(memory, request_context, bank, _conversation())
    assert (await _turns(api_client, bank))[0]["content"] == f"deploy with\n{SECRET}"


async def test_a_clean_message_is_stored_exactly_as_sent(api_client, memory, request_context, no_checks):
    bank = await _bank(api_client, "redact")
    arguments = '{ "command":"ls",   "n": 1.0 }'
    call = {"id": "c", "function": {"name": "Bash", "arguments": arguments}}
    await _append(
        memory, request_context, bank, [SessionMessage(id="a", role="assistant", content="Listing.", tool_calls=[call])]
    )
    (turn,) = await _turns(api_client, bank)
    assert turn["content"] == "Listing." and turn["tool_calls"][0]["function"]["arguments"] == arguments


async def test_a_blocked_message_keeps_its_place_but_not_its_words(api_client, memory, request_context, no_checks):
    bank = await _bank(api_client, "block")
    messages = [*_conversation(), SessionMessage(id="u2", role="user", content="thanks")]
    await _append(memory, request_context, bank, messages, state=SessionState(thought_query=f"about {SECRET}"))

    assert SECRET not in await _stored_everywhere(memory, bank)
    turns = await _turns(api_client, bank)
    assert [t["content"] for t in turns] == [BLOCKED_PLACEHOLDER] * 3 + ["thanks"]
    assert [c["function"]["name"] for c in turns[1]["tool_calls"]] == ["Edit", "Bash"]


async def test_a_retried_append_is_not_screened_or_reported_again(
    api_client, memory, request_context, no_checks, monkeypatch
):
    bank = await _bank(api_client, "redact")
    screened: list[str] = []
    screen = memory._memory_defense.screen

    async def _counted(**kwargs):
        screened.append(kwargs["content"])
        return await screen(**kwargs)

    monkeypatch.setattr(memory._memory_defense, "screen", _counted)
    first = SessionMessage(id="1", role="user", content=f"use {SECRET}")
    await _append(memory, request_context, bank, [first])
    await _append(memory, request_context, bank, [first, SessionMessage(id="2", role="user", content="and go")])
    assert screened == [f"use {SECRET}", "and go"]
    assert len(await _turns(api_client, bank)) == 2


async def test_nothing_is_stored_when_screening_fails(api_client, memory, request_context, no_checks, monkeypatch):
    bank = await _bank(api_client, "redact")

    async def _down(**kwargs):
        raise RuntimeError("detector is down")

    monkeypatch.setattr(memory._memory_defense, "screen", _down)
    with pytest.raises(RuntimeError, match="detector is down"):
        await _append(memory, request_context, bank, _conversation())
    assert await _stored_everywhere(memory, bank) == ""


async def test_the_first_failure_stops_the_other_screenings(
    api_client, memory, request_context, no_checks, monkeypatch
):
    bank = await _bank(api_client, "redact")
    started: list[str] = []
    finished: list[str] = []
    both_started = asyncio.Event()

    async def _one_fails(**kwargs):
        started.append(kwargs["content"])
        if kwargs["content"] == "fails":
            await both_started.wait()
            raise RuntimeError("detector is down")
        both_started.set()
        await asyncio.sleep(0.2)
        finished.append(kwargs["content"])

    monkeypatch.setattr(memory._memory_defense, "screen", _one_fails)
    messages = [
        SessionMessage(id=str(i), role="user", content=text)
        for i, text in enumerate(["fails", "slow 1", "slow 2", "slow 3", "waiting 1", "waiting 2"])
    ]
    with pytest.raises(RuntimeError, match="detector is down"):
        await _append(memory, request_context, bank, messages)
    await asyncio.sleep(0.5)
    assert "slow 1" in started and finished == []


async def test_tool_arguments_that_are_not_json_are_screened_as_text(api_client, memory, request_context, no_checks):
    bank = await _bank(api_client, "redact")
    call = {"id": "c", "function": {"name": "Bash", "arguments": f"export T={SECRET} {{"}}
    await _append(
        memory, request_context, bank, [SessionMessage(id="a", role="assistant", content="Go.", tool_calls=[call])]
    )
    assert SECRET not in await _stored_everywhere(memory, bank)
    (turn,) = await _turns(api_client, bank)
    assert turn["tool_calls"][0]["function"]["arguments"] == f"export T={MARKER} {{"


async def test_a_system_message_is_not_screened_because_none_of_it_is_stored(
    api_client, memory, request_context, no_checks
):
    bank = await _bank(api_client, "redact")
    messages = [
        SessionMessage(id="s", role="system", content=f"the key is {SECRET}"),
        SessionMessage(id="u", role="user", content="hello"),
    ]
    await _append(memory, request_context, bank, messages, thoughts=True)
    stored = await _stored_everywhere(memory, bank)
    assert "hello" in stored and SECRET not in stored
    assert [t["content"] for t in await _turns(api_client, bank)] == ["hello"]


async def test_a_redaction_is_audited_without_the_secret(api_client, memory, request_context, no_checks):
    memory._audit_logger._enabled = True
    enable_audit_default(memory, True)
    try:
        bank = await _bank(api_client, "redact")
        await _append(memory, request_context, bank, [SessionMessage(id="1", role="user", content=f"use {SECRET}")])
        rows: list[str] = []
        for _ in range(30):
            async with memory._pool.acquire() as conn:
                rows = [
                    r["j"]
                    for r in await conn.fetch(
                        "SELECT row_to_json(a)::text AS j FROM audit_log a "
                        "WHERE bank_id = $1 AND action = 'memory_defense'",
                        bank,
                    )
                ]
            if rows:
                break
            await asyncio.sleep(0.1)
        assert len(rows) == 1 and "github_token" in rows[0] and "session:s" in rows[0] and SECRET not in rows[0]
    finally:
        memory._audit_logger._enabled = False
        enable_audit_default(memory, False)


@pytest.mark.parametrize("escape", ["\n", "\t", "\r"])
def test_a_key_after_an_escaped_line_break_is_found(escape):
    """A conversation is retained as JSON, where the break before a key is a backslash and a letter."""
    text = json.dumps([{"role": "user", "content": f"my key:{escape}{SECRET}{escape}thanks"}])
    result = apply_redaction(text)
    assert json.loads(result.content) == [{"role": "user", "content": f"my key:{escape}{MARKER}{escape}thanks"}]
    assert result.hits == [{"detector": "github_token", "preview": "ghp_...AAAA"}]


def test_text_with_escapes_and_no_secret_is_unchanged():
    text = r"C:\new\temp \n\t\r " + "\x01 \\\x01 \\n"
    assert apply_redaction(text).content == text
