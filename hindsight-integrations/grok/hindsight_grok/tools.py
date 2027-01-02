"""Grok function-calling tool definitions and dispatch to the Hindsight client.

Use this route when the application, not the model, should decide when memory
is read or written. The helper builds Responses API ``type: function`` tools
and runs matching ``function_call`` items against Hindsight.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from hindsight_client import Hindsight

from ._client import resolve_client
from .config import (
    DEFAULT_BUDGET,
    DEFAULT_MAX_TOKENS,
    DEFAULT_RECALL_TAGS_MATCH,
    Budget,
    TagsMatch,
    get_config,
)
from .errors import HindsightError

logger = logging.getLogger(__name__)

RETAIN_TOOL_NAME = "hindsight_retain"
RECALL_TOOL_NAME = "hindsight_recall"
REFLECT_TOOL_NAME = "hindsight_reflect"

FUNCTION_TOOL_NAMES: tuple[str, ...] = (RETAIN_TOOL_NAME, RECALL_TOOL_NAME, REFLECT_TOOL_NAME)

_NO_MEMORIES = "No relevant memories found."
_STORED = "Memory stored successfully."


def function_tool_definitions(
    *,
    include_retain: bool = True,
    include_recall: bool = True,
    include_reflect: bool = True,
) -> list[dict[str, Any]]:
    """Return Grok Responses API function tools for retain, recall, and reflect.

    Each item uses the flat Responses API shape::

        {"type": "function", "name": "...", "description": "...", "parameters": {...}}

    Args:
        include_retain: Include the retain (store) tool.
        include_recall: Include the recall (search) tool.
        include_reflect: Include the reflect (synthesize) tool.

    Returns:
        A list of tool dicts ready for the ``tools`` array.
    """
    tools: list[dict[str, Any]] = []
    if include_retain:
        tools.append(
            {
                "type": "function",
                "name": RETAIN_TOOL_NAME,
                "description": (
                    "Store information to long-term memory for later retrieval. "
                    "Use this to save important facts, user preferences, decisions, "
                    "or any information that should be remembered across conversations."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {
                            "type": "string",
                            "description": "The information to store in long-term memory.",
                        },
                        "context": {
                            "type": "string",
                            "description": "Optional category for the memory (default: general).",
                        },
                        "tags": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional tags for organizing and filtering this memory.",
                        },
                    },
                    "required": ["content"],
                    "additionalProperties": False,
                },
            }
        )
    if include_recall:
        tools.append(
            {
                "type": "function",
                "name": RECALL_TOOL_NAME,
                "description": (
                    "Search long-term memory for relevant information. "
                    "Use this to find previously stored facts, preferences, or context. "
                    "Returns a numbered list of matching memories."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "What to search for in memory.",
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            }
        )
    if include_reflect:
        tools.append(
            {
                "type": "function",
                "name": REFLECT_TOOL_NAME,
                "description": (
                    "Synthesize a thoughtful answer from long-term memories. "
                    "Use this when you need a coherent summary or reasoned response "
                    "about what you know, rather than raw memory facts."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "The question to reflect on using stored memories.",
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            }
        )
    return tools


def dispatch_tool_call(
    name: str,
    arguments: dict[str, Any] | str,
    *,
    bank_id: str,
    client: Hindsight | None = None,
    hindsight_api_url: str | None = None,
    api_key: str | None = None,
    budget: Budget | None = None,
    max_tokens: int | None = None,
    tags: list[str] | None = None,
    recall_tags: list[str] | None = None,
    recall_tags_match: TagsMatch | None = None,
) -> str:
    """Run one function call against Hindsight and return a string result.

    Args:
        name: Function name from the model (``hindsight_retain`` / ``_recall`` / ``_reflect``).
        arguments: Parsed argument dict, or a JSON string.
        bank_id: Memory bank to operate on.
        client: Pre-configured Hindsight client.
        hindsight_api_url: API URL used if no client is provided.
        api_key: API key used if no client is provided.
        budget: Recall/reflect budget override.
        max_tokens: Recall max-tokens override.
        tags: Default tags applied on retain.
        recall_tags: Tags to filter recall/reflect.
        recall_tags_match: Tag matching mode.

    Returns:
        A string suitable for ``function_call_output.output``.

    Raises:
        HindsightError: If the tool name is unknown, arguments are invalid, or
            the Hindsight call fails.
    """
    if not bank_id or not str(bank_id).strip():
        raise HindsightError("bank_id is required.")

    args = _parse_arguments(arguments)
    resolved = resolve_client(client, hindsight_api_url, api_key)
    config = get_config()

    effective_budget = budget if budget is not None else (config.budget if config else DEFAULT_BUDGET)
    effective_max_tokens = (
        max_tokens if max_tokens is not None else (config.max_tokens if config else DEFAULT_MAX_TOKENS)
    )
    effective_tags = tags if tags is not None else (config.tags if config else None)
    effective_recall_tags = recall_tags if recall_tags is not None else (config.recall_tags if config else None)
    effective_recall_tags_match = (
        recall_tags_match
        if recall_tags_match is not None
        else (config.recall_tags_match if config else DEFAULT_RECALL_TAGS_MATCH)
    )

    try:
        if name == RETAIN_TOOL_NAME:
            return _dispatch_retain(resolved, bank_id, args, effective_tags)
        if name == RECALL_TOOL_NAME:
            return _dispatch_recall(
                resolved,
                bank_id,
                args,
                budget=effective_budget,
                max_tokens=effective_max_tokens,
                recall_tags=effective_recall_tags,
                recall_tags_match=effective_recall_tags_match,
            )
        if name == REFLECT_TOOL_NAME:
            return _dispatch_reflect(
                resolved,
                bank_id,
                args,
                budget=effective_budget,
                max_tokens=effective_max_tokens,
                recall_tags=effective_recall_tags,
                recall_tags_match=effective_recall_tags_match,
            )
    except HindsightError:
        raise
    except Exception as e:
        logger.error("Hindsight tool %s failed: %s", name, e)
        raise HindsightError(f"{name} failed: {e}") from e

    raise HindsightError(f"Unknown function: {name}")


def function_call_outputs(
    response_output: list[Any],
    *,
    bank_id: str,
    client: Hindsight | None = None,
    hindsight_api_url: str | None = None,
    api_key: str | None = None,
    budget: Budget | None = None,
    max_tokens: int | None = None,
    tags: list[str] | None = None,
    recall_tags: list[str] | None = None,
    recall_tags_match: TagsMatch | None = None,
    allowed_names: list[str] | tuple[str, ...] | None = None,
) -> list[dict[str, str]]:
    """Dispatch every ``function_call`` item in a Responses API ``output`` list.

    Unknown names and handler errors are returned as JSON error strings in the
    tool output so the model can recover, matching the Grok function-calling
    guidance to treat names and arguments as untrusted.

    Args:
        response_output: ``response["output"]`` (or objects with the same fields).
        bank_id: Memory bank to operate on.
        allowed_names: Optional allowlist. Defaults to the three Hindsight tools.

    Returns:
        A list of ``{"type": "function_call_output", "call_id": ..., "output": ...}``.
    """
    allowed = set(allowed_names if allowed_names is not None else FUNCTION_TOOL_NAMES)
    outputs: list[dict[str, str]] = []
    for item in response_output:
        parsed = _as_mapping(item)
        if parsed.get("type") != "function_call":
            continue
        call_id = parsed.get("call_id")
        name = parsed.get("name")
        if not call_id or not name:
            continue
        if name not in allowed:
            payload = json.dumps({"error": f"Unknown function: {name}"})
        else:
            try:
                payload = dispatch_tool_call(
                    name,
                    parsed.get("arguments") or "{}",
                    bank_id=bank_id,
                    client=client,
                    hindsight_api_url=hindsight_api_url,
                    api_key=api_key,
                    budget=budget,
                    max_tokens=max_tokens,
                    tags=tags,
                    recall_tags=recall_tags,
                    recall_tags_match=recall_tags_match,
                )
            except HindsightError as e:
                payload = json.dumps({"error": str(e)})
        outputs.append({"type": "function_call_output", "call_id": str(call_id), "output": payload})
    return outputs


def extract_output_text(response: dict[str, Any]) -> str:
    """Best-effort extraction of assistant text from a Responses API payload."""
    if isinstance(response.get("output_text"), str) and response["output_text"]:
        return response["output_text"]
    chunks: list[str] = []
    for item in response.get("output") or []:
        parsed = _as_mapping(item)
        if parsed.get("type") != "message":
            continue
        content = parsed.get("content")
        if isinstance(content, str):
            chunks.append(content)
            continue
        if isinstance(content, list):
            for part in content:
                part_map = _as_mapping(part)
                text = part_map.get("text")
                if isinstance(text, str):
                    chunks.append(text)
    return "".join(chunks)


def _dispatch_retain(
    client: Hindsight,
    bank_id: str,
    args: dict[str, Any],
    default_tags: list[str] | None,
) -> str:
    content = args.get("content")
    if not isinstance(content, str) or not content.strip():
        raise HindsightError("hindsight_retain requires a non-empty string 'content'.")
    kwargs: dict[str, Any] = {"bank_id": bank_id, "content": content}
    context = args.get("context")
    if isinstance(context, str) and context:
        kwargs["context"] = context
    call_tags = args.get("tags")
    if isinstance(call_tags, list) and call_tags:
        kwargs["tags"] = [str(t) for t in call_tags]
    elif default_tags:
        kwargs["tags"] = default_tags
    client.retain(**kwargs)
    return _STORED


def _dispatch_recall(
    client: Hindsight,
    bank_id: str,
    args: dict[str, Any],
    *,
    budget: str,
    max_tokens: int,
    recall_tags: list[str] | None,
    recall_tags_match: str,
) -> str:
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise HindsightError("hindsight_recall requires a non-empty string 'query'.")
    kwargs: dict[str, Any] = {
        "bank_id": bank_id,
        "query": query,
        "budget": budget,
        "max_tokens": max_tokens,
    }
    if recall_tags:
        kwargs["tags"] = recall_tags
        kwargs["tags_match"] = recall_tags_match
    response = client.recall(**kwargs)
    results = getattr(response, "results", None) or []
    if not results:
        return _NO_MEMORIES
    lines = []
    for i, result in enumerate(results, 1):
        text = getattr(result, "text", None)
        lines.append(f"{i}. {text if text is not None else result}")
    return "\n".join(lines)


def _dispatch_reflect(
    client: Hindsight,
    bank_id: str,
    args: dict[str, Any],
    *,
    budget: str,
    max_tokens: int,
    recall_tags: list[str] | None,
    recall_tags_match: str,
) -> str:
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise HindsightError("hindsight_reflect requires a non-empty string 'query'.")
    kwargs: dict[str, Any] = {
        "bank_id": bank_id,
        "query": query,
        "budget": budget,
        "max_tokens": max_tokens,
    }
    if recall_tags:
        kwargs["tags"] = recall_tags
        kwargs["tags_match"] = recall_tags_match
    response = client.reflect(**kwargs)
    text = getattr(response, "text", None)
    if text:
        return str(text)
    return _NO_MEMORIES


def _parse_arguments(arguments: dict[str, Any] | str) -> dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    if arguments is None or arguments == "":
        return {}
    if not isinstance(arguments, str):
        raise HindsightError("Tool arguments must be a JSON object or a JSON string.")
    try:
        parsed = json.loads(arguments)
    except json.JSONDecodeError as e:
        raise HindsightError(f"Tool arguments are not valid JSON: {e}") from e
    if not isinstance(parsed, dict):
        raise HindsightError("Tool arguments must be a JSON object.")
    return parsed


def _as_mapping(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return item
    if hasattr(item, "model_dump"):
        dumped = item.model_dump()
        if isinstance(dumped, dict):
            return dumped
    result: dict[str, Any] = {}
    for key in ("type", "name", "arguments", "call_id", "content", "text"):
        if hasattr(item, key):
            result[key] = getattr(item, key)
    return result
