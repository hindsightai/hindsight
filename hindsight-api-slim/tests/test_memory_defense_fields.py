"""Memory Defense covers what comes with an item, not only its text: context, metadata, entities."""

import json
import logging
import uuid

import pytest

from hindsight_api.engine.retain.field_screening import ItemFields, screen_fields
from hindsight_api.engine.retain.payload_screening import (
    BLOCKED_PLACEHOLDER,
    ScreenedFields,
    scrub_contents,
)
from hindsight_api.extensions.memory_defense import DefenseAction, DefenseDecision, apply_redaction

SECRET = "ghp_" + "A" * 36
MARKER = "[REDACTED:github_token]"


class Detector:
    """The built-in patterns, plus one that needs the name to know a password."""

    def __init__(self, action: DefenseAction = DefenseAction.REDACT) -> None:
        self.action = action
        self.calls: list[str] = []

    async def __call__(self, text: str) -> DefenseDecision:
        self.calls.append(text)
        found = apply_redaction(text).content.replace("password: hunter2", "password: [REDACTED:password]")
        if found == text:
            return DefenseDecision(action=DefenseAction.ALLOW)
        return DefenseDecision(action=self.action, redacted_content=found)


def _fields(**kwargs) -> ItemFields:
    return ItemFields(**{"context": None, "metadata": None, "entities": None, **kwargs})


async def test_each_field_is_redacted_in_one_call_and_the_rest_is_kept():
    detector = Detector()
    result = await screen_fields(
        _fields(
            context=f"deploy chat, {SECRET}",
            metadata={"token": SECRET, "channel": "ops", "count": 3, "nested": {"list": ["a", f"x {SECRET}"]}},
            entities=[{"text": "Alice", "type": "PERSON"}, {"text": SECRET}],
        ),
        detector,
    )
    assert result.fields == ItemFields(
        context=f"deploy chat, {MARKER}",
        metadata={"token": MARKER, "channel": "ops", "count": 3, "nested": {"list": ["a", f"x {MARKER}"]}},
        entities=[{"text": "Alice", "type": "PERSON"}],
    )
    assert len(detector.calls) == 1


async def test_a_value_is_read_with_its_name():
    result = await screen_fields(_fields(metadata={"password": "hunter2", "note": "hunter2"}), Detector())
    assert result.fields.metadata == {"password": "[REDACTED:password]", "note": "hunter2"}


async def test_a_secret_used_as_a_name_goes_too():
    result = await screen_fields(_fields(metadata={SECRET: "the key"}), Detector())
    assert result.fields.metadata == {MARKER: "the key"}


async def test_a_match_over_name_and_value_leaves_only_the_marker():
    async def _all(text: str) -> DefenseDecision:
        return DefenseDecision(action=DefenseAction.REDACT, redacted_content="[REDACTED:x]")

    result = await screen_fields(_fields(metadata={"password": "hunter2"}), _all)
    assert result.fields.metadata == {"password": "[REDACTED:x]"}


@pytest.mark.parametrize("extra", ["a\n\x1e\nb", "plain"])
async def test_fields_are_screened_one_by_one_when_they_cannot_be_told_apart(extra):
    async def _joins(text: str) -> DefenseDecision:
        found = apply_redaction(text).content.replace("\n\x1e\nother", " other")
        action = DefenseAction.ALLOW if found == text else DefenseAction.REDACT
        return DefenseDecision(action=action, redacted_content=found)

    result = await screen_fields(_fields(metadata={"extra": extra, "token": SECRET, "other": "kept"}), _joins)
    assert result.fields.metadata == {"extra": extra, "token": MARKER, "other": "kept"}


async def test_nothing_to_screen_and_nothing_found():
    detector = Detector()
    assert await screen_fields(_fields(context=" ", metadata={"ok": True, "none": None}), detector) is None
    assert detector.calls == []
    assert await screen_fields(_fields(metadata={"id": "42"}), detector) is None


# --- the stored operation payload -----------------------------------------------------


def test_payload_fields_are_replaced_though_ingress_tidied_them():
    items = [{"content": "a", "metadata": {"t": SECRET, "n": None}, "entities": [{"text": SECRET, "type": None}]}]
    screened = ScreenedFields(
        original=_fields(metadata={"t": SECRET}, entities=[{"text": SECRET, "type": ""}]),
        redacted=_fields(metadata={"t": MARKER}, entities=[]),
    )
    assert scrub_contents(items, [screened])
    assert items == [{"content": "a", "metadata": {"t": MARKER}, "entities": []}]


def test_payload_of_an_item_blocked_for_its_fields_keeps_none_of_it():
    items = [{"content": "a", "context": SECRET}, {"content": "b", "context": "fine"}]
    assert scrub_contents(items, [ScreenedFields(original=_fields(context=SECRET), redacted=None)])
    assert items[0]["content"] == BLOCKED_PLACEHOLDER and SECRET not in json.dumps(items)
    assert items[1] == {"content": "b", "context": "fine"}


def test_fields_that_cannot_be_placed_are_withheld():
    items = [{"content": "a", "context": SECRET}]
    assert scrub_contents(items, [ScreenedFields(original=_fields(context="?"), redacted=_fields(context="!"))])
    assert SECRET not in json.dumps(items)


# --- through the API ------------------------------------------------------------------


async def _bank(api_client, action: str) -> str:
    bank = f"md-fields-{uuid.uuid4().hex[:8]}"
    await api_client.put(f"/v1/default/banks/{bank}", json={})
    policy = {"enabled": True, "rules": [{"on": "sensitive_data", "action": action}]}
    # chunks: no model is needed, and every stored field is still written.
    updates = {"memory_defense": policy, "retain_extraction_mode": "chunks"}
    r = await api_client.patch(f"/v1/default/banks/{bank}/config", json={"updates": updates})
    assert r.status_code == 200, r.text
    return bank


def _item(**kwargs) -> dict:
    return {
        "content": "Alice moved the deploy to Friday.",
        "document_id": "d",
        "context": f"chat where {SECRET} was pasted",
        "metadata": {"token": SECRET, "channel": "ops"},
        "entities": [{"text": "Alice"}, {"text": SECRET}],
        **kwargs,
    }


async def _everything_stored(memory, bank: str) -> str:
    """Every row of every table that names the bank, as text.

    Raw SQL on purpose: the read API shows only the copies it knows about, and the point is
    that no other copy (a job's payload, an audit entry, a table added later) has the secret.
    """
    async with memory._pool.acquire() as conn:
        tables = await conn.fetch(
            "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t "
            "USING (table_schema, table_name) WHERE c.table_schema = current_schema() AND c.column_name = 'bank_id' "
            "AND t.table_type = 'BASE TABLE'"
        )
        rows = []
        for t in tables:
            name = t["table_name"]
            found = await conn.fetch(f'SELECT row_to_json(x)::text AS j FROM "{name}" x WHERE bank_id::text = $1', bank)
            rows += [f"{name}: {r['j']}" for r in found]
    return "\n".join(rows)


@pytest.mark.parametrize("is_async", [False, True])
async def test_nothing_stored_holds_the_secret(api_client, memory, is_async):
    bank = await _bank(api_client, "redact")
    r = await api_client.post(f"/v1/default/banks/{bank}/memories", json={"items": [_item()], "async": is_async})
    assert r.status_code == 200, r.text
    stored = await _everything_stored(memory, bank)
    assert [line for line in stored.splitlines() if SECRET in line] == []

    document = (await api_client.get(f"/v1/default/banks/{bank}/documents/d")).json()
    assert document["document_metadata"] == {"token": MARKER, "channel": "ops"}
    units = (await api_client.get(f"/v1/default/banks/{bank}/memories/list")).json()["items"]
    contexts = [u["context"] for u in units if u["fact_type"] != "observation"]
    assert contexts and set(contexts) == {f"chat where {MARKER} was pasted"}


async def test_a_secret_in_metadata_blocks_the_item(api_client, memory):
    bank = await _bank(api_client, "block")
    clean = {"content": "Lunch is at noon.", "metadata": {"channel": "ops"}}
    dirty = {"content": "Alice moved.", "metadata": {"token": SECRET}}
    r = await api_client.post(f"/v1/default/banks/{bank}/memories", json={"items": [clean, dirty]})
    assert r.status_code == 200, r.text
    stored = await _everything_stored(memory, bank)
    assert "Lunch is at noon." in stored and "Alice moved." not in stored and SECRET not in stored

    r = await api_client.post(f"/v1/default/banks/{bank}/memories", json={"items": [dirty]})
    assert r.status_code == 422, r.text


async def test_a_secret_in_a_tag_is_logged_and_the_tag_is_kept(api_client, memory, caplog):
    bank = await _bank(api_client, "redact")
    item = {"content": "Alice moved.", "document_id": "d", "tags": [SECRET]}
    with caplog.at_level(logging.WARNING):
        r = await api_client.post(f"/v1/default/banks/{bank}/memories", json={"items": [item]})
    assert r.status_code == 200, r.text
    warnings = [m for m in caplog.messages if "a tag in bank" in m]
    assert warnings and "github_token" in warnings[0] and SECRET not in warnings[0]
    assert (await api_client.get(f"/v1/default/banks/{bank}/documents/d")).json()["tags"] == [SECRET]
