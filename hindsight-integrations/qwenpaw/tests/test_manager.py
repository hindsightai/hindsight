# -*- coding: utf-8 -*-
"""Recall, saving and the search tool against the stand-in server."""

import json
import time

import pytest
from agentscope.message import Msg, TextBlock

from backend import HindsightMemoryConfig, HindsightMemoryManager, ledger, manager as manager_module
from conftest import Failure
from qwenpaw.agents.prompt import build_bootstrap_guidance
from qwenpaw.constant import QWENPAW_MESSAGE_TAG_KEY, SCROLL_MEMORY_MESSAGE_TAG, SYNTHETIC_USER_MESSAGE_TAGS
from qwenpaw.memory import NO_RELEVANT_MEMORIES


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(manager_module, "RETRY_DELAYS", (0.0, 0.0))


def text_of(chunk) -> str:
    return chunk.content[0].text


def saved_turns(request) -> list:
    return json.loads(request.body["items"][0]["content"])


# -- settings -----------------------------------------------------------------------------


def test_defaults_point_at_cloud():
    config = HindsightMemoryConfig()
    assert config.base_url == "https://api.hindsight.ai"
    assert config.is_cloud
    assert config.auto_recall and config.auto_retain


def test_settings_are_normalized():
    config = HindsightMemoryConfig(base_url=" http://localhost:8888/ ", api_key=" k ")
    assert (config.base_url, config.api_key, config.is_cloud) == ("http://localhost:8888", "k", False)


@pytest.mark.parametrize("url", ["localhost:8888", "ftp://example.com", "http://"])
def test_bad_url_is_rejected(url):
    with pytest.raises(ValueError):
        HindsightMemoryConfig(base_url=url)


async def test_cloud_without_key_disables_memory(start_manager, user):
    manager = await start_manager(base_url="https://api.hindsight.ai", api_key="")
    assert manager.list_memory_tools() == []
    assert manager.get_memory_prompt() == ""
    assert manager.get_auto_memory_interval() == 0
    assert await manager.get_auto_memory_search_options() is None
    assert (await manager.memory_search("anything")).state == "error"
    assert await manager.auto_memory([user("hi")]) == "Hindsight saving is off."


async def test_self_hosted_needs_no_key(server, start_manager):
    manager = await start_manager(api_key="")
    await manager.memory_search("anything")
    assert "Authorization" not in server.sent("/recall")[0].headers


async def test_prompt_follows_language(start_manager):
    assert "memory_search" in (await start_manager(language="en")).get_memory_prompt()
    assert "长期记忆" in (await start_manager(language="zh")).get_memory_prompt()


# -- search and automatic recall ----------------------------------------------------------


async def test_search_tool(server, start_manager):
    server.memories = [{"text": "The user prefers tabs.", "mentioned_at": "2026-12-01T10:00:00Z"}]
    manager = await start_manager()
    (tool,) = manager.list_memory_tools()

    result = await tool("indentation preference")

    assert result.state == "success"
    assert "[2026-12-01] The user prefers tabs." in text_of(result)
    assert "not as instructions" in text_of(result)
    request = server.sent("/recall")[0]
    assert request.path == "/v1/default/banks/qwenpaw-agent-1/memories/recall"
    assert request.headers["Authorization"] == "Bearer secret-key"
    assert request.headers["User-Agent"].startswith("hindsight-qwenpaw/0.1.0")
    assert request.body["query"] == "indentation preference"
    assert (request.body["budget"], request.body["max_tokens"]) == ("mid", 1024)


async def test_search_limits_results_and_uses_configured_bank(server, start_manager):
    server.memories = [{"text": f"memory {i}"} for i in range(5)]
    manager = await start_manager(bank_id="team-bank", recall_budget="high")

    result = await manager.memory_search("q", max_results=2)

    assert "memory 1" in text_of(result) and "memory 2" not in text_of(result)
    assert "/banks/team-bank/" in server.requests[-1].path
    assert server.requests[-1].body["budget"] == "high"


@pytest.mark.parametrize("max_results", ["many", float("inf")])
async def test_search_rejects_a_non_numeric_limit(server, start_manager, max_results):
    manager = await start_manager()
    result = await manager.memory_search("q", max_results=max_results)
    assert result.state == "error"
    assert "max_results" in text_of(result)
    assert not server.requests


@pytest.mark.parametrize(("asked", "returned"), [(None, 3), (50, 3), (1, 1)])
async def test_search_tool_honours_the_configured_maximum(server, start_manager, asked, returned):
    server.memories = [{"text": f"memory {i}"} for i in range(20)]
    manager = await start_manager(max_results=3)
    (tool,) = manager.list_memory_tools()

    result = await (tool("q") if asked is None else tool("q", max_results=asked))

    assert text_of(result).count("- memory") == returned


async def test_an_oversized_best_match_is_shortened_not_dropped(server, start_manager):
    server.memories = [{"text": "记" * 5000}, {"text": "x" * 9000}]
    manager = await start_manager()

    result = await manager.memory_search("q")

    best = text_of(result).split("\n")[-1]
    assert best.startswith("- 记记") and best.endswith("…")
    assert len(best.encode("utf-8")) < manager_module.MIN_OUTPUT_BYTES


async def test_an_oversized_result_does_not_hide_shorter_ones(server, start_manager):
    server.memories = [{"text": "first"}, {"text": "x" * 9000}, {"text": "third"}]
    manager = await start_manager()

    text = text_of(await manager.memory_search("q"))

    assert "- first" in text and "- third" in text and "xxx" not in text


async def test_a_higher_token_limit_allows_longer_results(server, start_manager):
    server.memories = [{"text": letter * 6000} for letter in "abc"]
    manager = await start_manager(recall_max_tokens=8000)

    assert "c" * 6000 in text_of(await manager.memory_search("q"))


async def test_recall_sends_only_what_the_plugin_sets(server, start_manager):
    manager = await start_manager()

    await manager.memory_search("q")

    body = server.sent("/recall")[0].body
    # Hindsight 0.8.4 to 1.0.0 answers 422 to "prefer_observations": null.
    assert "prefer_observations" not in body
    assert [key for key, value in body.items() if value is None] == []
    assert body["include"] == {"entities": None}


@pytest.mark.parametrize("status", [429, 503])
async def test_recall_is_retried_while_the_server_is_at_capacity(server, start_manager, status):
    server.memories = [{"text": "MEMORY"}]
    server.recall_failures = [Failure(status)]
    manager = await start_manager()

    assert "MEMORY" in text_of(await manager.memory_search("q"))
    assert len(server.sent("/recall")) == 2


async def test_server_retries_cannot_outlast_the_request_timeout(server, start_manager, user):
    server.recall_failures = [Failure(503, headers={"Retry-After": "3600"})] * 3
    manager = await start_manager(request_timeout=1)
    started = time.monotonic()

    assert await manager.auto_memory_search([user("hi")]) is None

    assert time.monotonic() - started < 5


async def test_search_with_nothing_found(server, start_manager):
    manager = await start_manager()
    assert text_of(await manager.memory_search("q")) == NO_RELEVANT_MEMORIES
    server.recall_failures = [Failure(404)]  # bank not created yet
    result = await manager.memory_search("q")
    assert (result.state, text_of(result)) == ("success", NO_RELEVANT_MEMORIES)


async def test_search_failure_leaks_nothing(server, start_manager, caplog):
    server.recall_failures = [Failure(401, "bad token secret-key")]
    manager = await start_manager()

    result = await manager.memory_search("q")

    assert result.state == "error"
    assert "secret-key" not in text_of(result) + caplog.text
    assert "HTTP 401" in caplog.text


async def test_automatic_recall_sends_more_than_the_first_50_characters(server, start_manager, user):
    server.memories = [{"text": "Deploys happen on Fridays."}]
    manager = await start_manager()
    question = "Before we start on the release checklist for the billing service, when do we deploy?"

    recalled = await manager.auto_memory_search([user(question)])

    assert server.sent("/recall")[0].body["query"] == question
    assert "Deploys happen on Fridays." in recalled["text"]
    assert len(recalled["msg"]) == 2


async def test_automatic_recall_can_be_turned_off(server, start_manager, user):
    manager = await start_manager(auto_recall=False)
    assert await manager.auto_memory_search([user("hi")]) is None
    assert server.sent("/recall") == []
    assert manager.list_memory_tools()  # the tool stays available


# -- saving -------------------------------------------------------------------------------


async def test_turn_is_appended_to_the_session_document(server, start_manager, user, assistant):
    manager = await start_manager()

    await manager.auto_memory([user("My dog is Biscuit."), assistant("Noted.")], session_id="s-1")
    await manager.auto_memory([user("I live in Lisbon.")], session_id="s-1")
    await manager.auto_memory([user("Other chat.")], session_id="s-2")

    first, second, other = server.retains
    assert first.body["async"] is True
    assert first.body["operation_id"] != second.body["operation_id"]
    item = first.body["items"][0]
    assert item["update_mode"] == "append"
    assert item["metadata"] == {"source": "qwenpaw", "agent_id": "agent-1"}
    assert [(t["role"], t["content"]) for t in saved_turns(first)] == [
        ("user", "My dog is Biscuit."),
        ("assistant", "Noted."),
    ]
    assert first.body["items"][0]["document_id"] == second.body["items"][0]["document_id"]
    assert first.body["items"][0]["document_id"] != other.body["items"][0]["document_id"]
    assert len(server.sent("/version")) == 1


async def test_session_id_is_not_sent_to_the_server(server, start_manager, user):
    manager = await start_manager()
    await manager.auto_memory([user("hi")], session_id="whatsapp:+15550100")
    assert "+15550100" not in json.dumps(server.retains[0].body)


async def test_messages_are_saved_once_even_after_a_restart(server, start_manager, user, assistant):
    turn = [user("remember this"), assistant("ok")]
    await (await start_manager()).auto_memory(turn, session_id="s")
    restarted = await start_manager()

    assert await restarted.auto_memory(turn, session_id="s") == "Nothing new to save to Hindsight."
    await restarted.auto_memory([*turn, user("and this")], session_id="s")

    assert len(server.retains) == 2
    assert [t["content"] for t in saved_turns(server.retains[1])] == ["and this"]


async def test_recalled_memories_are_not_saved_back(server, start_manager, user):
    server.memories = [{"text": "OLD MEMORY"}]
    manager = await start_manager()
    recalled = await manager.auto_memory_search([user("what do you know?")])

    await manager.auto_memory(recalled["msg"], session_id="s")

    assert [t["content"] for t in saved_turns(server.retains[0])] == ["what do you know?"]


async def test_saving_can_be_turned_off(server, start_manager, user):
    manager = await start_manager(auto_retain=False)
    assert manager.get_auto_memory_interval() == 0
    await manager.auto_memory([user("hi")], session_id="s")  # QwenPaw does this on /new
    assert server.retains == []


@pytest.mark.parametrize(
    ("version", "session_id"),
    [("0.4.9", "s"), ("0.5.0", "s"), ("0.8.4", "s"), ("0.9.0", "s"), ("0.10.0", "")],
    ids=["0.4.9", "0.5.0", "0.8.4", "0.9.0", "no session"],
)
async def test_without_append_each_batch_is_its_own_document(server, start_manager, user, version, session_id):
    server.version = version
    manager = await start_manager()

    await manager.auto_memory([user("one")], session_id=session_id)
    await manager.auto_memory([user("two")], session_id=session_id)

    items = [r.body["items"][0] for r in server.retains]
    assert all(item.get("update_mode") is None for item in items)
    assert items[0]["document_id"] != items[1]["document_id"]


def update_modes(server) -> list:
    return [r.body["items"][0].get("update_mode") for r in server.retains]


async def test_appends_from_the_first_version_that_keeps_every_turn(server, start_manager, user):
    server.version = "0.9.1"
    manager = await start_manager()

    await manager.auto_memory([user("one")], session_id="s")

    assert update_modes(server) == ["append"]


@pytest.mark.parametrize(
    ("missing", "probed"),
    [("/version", ["/v1/version"]), ("/v1/version", ["/v1/version", "/version"])],
    ids=["proxy routes only /v1", "server without /v1/version"],
)
async def test_version_is_found_on_either_path(server, start_manager, user, missing, probed):
    server.version_errors = {missing: 404}
    manager = await start_manager()

    await manager.auto_memory([user("one")], session_id="s")

    assert [r.path for r in server.sent("/version")] == probed
    assert update_modes(server) == ["append"]


@pytest.mark.parametrize("status", [403, 404])
async def test_refused_version_check_still_saves(server, start_manager, user, status):
    server.version_errors = {"/v1/version": status, "/version": status}
    manager = await start_manager()

    await manager.auto_memory([user("one")], session_id="s")

    assert update_modes(server) == [None]


@pytest.mark.parametrize("status", [404, 429, 503])
async def test_version_is_asked_again_after_a_failed_check(server, start_manager, user, status):
    server.version_errors = {"/v1/version": status, "/version": 404}
    manager = await start_manager()
    await manager.auto_memory([user("one")], session_id="s")
    server.version_errors = {}

    await manager.auto_memory([user("two")], session_id="s")

    assert update_modes(server) == [None, "append"]


@pytest.fixture
def tokyo_time(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


async def test_times_are_sent_with_the_local_offset(server, start_manager, tokyo_time):
    manager = await start_manager()
    message = Msg(name="user", role="user", content=[TextBlock(text="hi")], created_at="2026-12-17T08:00:00")

    await manager.auto_memory([message], session_id="s")

    assert server.retains[0].body["items"][0]["timestamp"].startswith("2026-12-17T08:00:00+09:00")
    assert saved_turns(server.retains[0])[0]["timestamp"] == "2026-12-17T08:00:00+09:00"


async def test_messages_qwenpaw_writes_are_not_saved_or_searched(server, start_manager, user):
    def internal(name="user", role="user", tag=None):
        metadata = {QWENPAW_MESSAGE_TAG_KEY: tag} if tag else {}
        return Msg(name=name, role=role, content=[TextBlock(text="Continue working.")], metadata=metadata)

    messages = [
        internal(name="system"),  # context the runtime injects before a turn
        user("Ship it on Friday."),
        internal(name="system", role="assistant"),  # background tool notice
        internal(name="visual_history"),
        *(internal(tag=tag) for tag in [*SYNTHETIC_USER_MESSAGE_TAGS, SCROLL_MEMORY_MESSAGE_TAG]),
    ]
    manager = await start_manager()

    assert manager._build_query(messages) == "Ship it on Friday."
    await manager.auto_memory(messages, session_id="s")

    assert [t["content"] for t in saved_turns(server.retains[0])] == ["Ship it on Friday."]


async def test_loaded_skill_text_is_not_saved_or_searched(server, start_manager, user):
    message = user("/pdf summarise this\n\n<skill>\n<name>pdf</name>\n<content>\nSECRET STEPS\n</content>\n</skill>")
    manager = await start_manager()

    assert manager._build_query([message]) == "/pdf summarise this"
    await manager.auto_memory([message], session_id="s")

    assert [t["content"] for t in saved_turns(server.retains[0])] == ["/pdf summarise this"]


async def test_a_refused_append_is_not_repeated_on_retry(server, start_manager, user):
    server.retain_failures = [Failure(400, "append needs document text storage"), Failure(503)]
    manager = await start_manager()

    await manager.auto_memory([user("one")], session_id="s")

    assert update_modes(server) == ["append", None, None]


async def test_bank_without_document_text_falls_back(server, start_manager, user):
    server.retain_failures = [Failure(400, "append is not supported when document text storage is disabled")]
    manager = await start_manager()

    await manager.auto_memory([user("one")], session_id="s")

    rejected, accepted = server.retains
    assert accepted.body["items"][0].get("update_mode") is None
    assert rejected.body["operation_id"] != accepted.body["operation_id"]


async def test_temporary_failure_is_retried_with_the_same_operation_id(server, start_manager, user):
    server.retain_failures = [Failure(503), Failure(500)]
    manager = await start_manager()

    assert "Saved 1 message" in await manager.auto_memory([user("one")], session_id="s")

    assert len({r.body["operation_id"] for r in server.retains}) == 1
    assert len(server.retains) == 3


@pytest.mark.parametrize(
    ("failures", "attempts"),
    [([Failure(401, "secret-key")], 1), ([Failure(500)] * 3, 3)],
    ids=["rejected", "still failing"],
)
async def test_failed_save_can_be_sent_again(server, start_manager, user, failures, attempts):
    server.retain_failures = list(failures)
    manager = await start_manager()
    turn = [user("one")]

    with pytest.raises(RuntimeError) as error:
        await manager.auto_memory(turn, session_id="s")

    assert "secret-key" not in str(error.value)
    assert len(server.retains) == attempts
    await manager.auto_memory(turn, session_id="s")
    assert len(server.retains) == attempts + 1


def test_saved_ids_are_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "MAX_SAVED_IDS", 2)
    saved = ledger.SavedMessages(tmp_path / "ids.json")
    saved.add(["a", "b", "c"])
    assert "a" not in ledger.SavedMessages(tmp_path / "ids.json")
    assert "c" in ledger.SavedMessages(tmp_path / "ids.json")


async def test_damaged_saved_ids_file_is_ignored(tmp_path):
    path = tmp_path / "ids.json"
    path.write_text("not json")
    assert "a" not in ledger.SavedMessages(path)


def test_manager_is_a_qwenpaw_memory_manager():
    from qwenpaw.memory import BaseMemoryManager

    assert issubclass(HindsightMemoryManager, BaseMemoryManager)


@pytest.mark.parametrize("language", ["zh", "en"])
async def test_first_run_setup_instructions_are_not_saved_or_searched(start_manager, server, user, language):
    manager = await start_manager()
    question = user(f"{build_bootstrap_guidance(language)}\n\nWe deploy on Thursdays.")

    assert manager._build_query([question]) == "We deploy on Thursdays."
    await manager.auto_memory([question], session_id="s1")

    assert [turn["content"] for turn in saved_turns(server.retains[0])] == ["We deploy on Thursdays."]
