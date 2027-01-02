"""Memory Defense for a live session: its messages are screened before anything of them is stored.

A retain is screened where it is stored, and the document a session is saved into goes through a
retain. The turns themselves did not: a secret in the conversation was readable, and searchable, in
the session while its document was clean. Here each new message is screened first, so the turns,
the watcher's state and the moments built from them only ever see what the policy leaves.
"""

import asyncio
import json
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from ...extensions.memory_defense import DefenseAction, DefenseDecision, DefensePolicy, MemoryDefenseExtension
from .models import SessionMessage, ToolCall

BLOCKED_PLACEHOLDER = "[BLOCKED by Memory Defense]"

# Messages screened at once. A detector may call a model, so not one by one; the pattern detectors
# hold the event loop, so not all at once either.
_CONCURRENT_MESSAGES = 4


class _Blocked(Exception):
    """A part of the message was blocked, so the message is."""


@dataclass
class SessionScreen:
    """One append's screening. ``decisions`` collects what was redacted or blocked."""

    extension: MemoryDefenseExtension
    policy: DefensePolicy
    bank_id: str
    document_id: str
    tags: list[str]
    decisions: list[DefenseDecision] = field(default_factory=list)

    async def messages(self, messages: list[SessionMessage]) -> list[SessionMessage]:
        """The messages as they may be stored, in order."""
        gate = asyncio.Semaphore(_CONCURRENT_MESSAGES)

        async def _one(m: SessionMessage) -> SessionMessage:
            async with gate:
                await asyncio.sleep(0)  # let other requests run between two messages
                return await self._message(m)

        tasks = [asyncio.create_task(_one(m)) for m in messages]
        try:
            return list(await asyncio.gather(*tasks))
        except BaseException:
            # The append fails with the first error, so the rest must not go on calling a model or
            # writing records for messages that are not stored.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

    async def text(self, text: str) -> str:
        """A piece of free text as it may be stored: empty when blocked."""
        try:
            return await self._screen(text)
        except _Blocked:
            return ""

    async def _message(self, m: SessionMessage) -> SessionMessage:
        if m.role == "system":  # makes no turn, and the watcher skips it: nothing of it is stored
            return m
        try:
            return m.model_copy(
                update={
                    "content": await self._content(m),
                    "tool_calls": [await self._tool_call(c) for c in m.tool_calls] if m.tool_calls else m.tool_calls,
                }
            )
        except _Blocked:
            # Kept as a turn without its words: the conversation stays in order, and the message,
            # sent again, is found by its id.
            return m.model_copy(
                update={
                    "content": BLOCKED_PLACEHOLDER,
                    "tool_calls": [_with_arguments(c, {}) for c in m.tool_calls] if m.tool_calls else m.tool_calls,
                }
            )

    async def _content(self, m: SessionMessage) -> Any:
        if isinstance(m.content, list):
            return [p.model_copy(update={"text": await self._screen(p.text)}) if p.text else p for p in m.content]
        return await self._screen(m.content) if m.content else m.content

    async def _tool_call(self, call: ToolCall) -> ToolCall:
        arguments = call.function.arguments
        if isinstance(arguments, dict):
            return _with_arguments(call, await _map_strings(arguments, self._screen))
        try:
            parsed = json.loads(arguments)
        except ValueError:
            return _with_arguments(call, await self._screen(arguments))
        # Value by value, so what is left is still the JSON the tool was called with.
        screened = await _map_strings(parsed, self._screen)
        return call if screened == parsed else _with_arguments(call, json.dumps(screened, ensure_ascii=False))

    async def _screen(self, text: str) -> str:
        if not text.strip():
            return text
        decision = await self.extension.screen(
            policy=self.policy,
            bank_id=self.bank_id,
            document_id=self.document_id,
            content=text,
            tags=self.tags,
        )
        if decision.action is DefenseAction.ALLOW:
            return text
        self.decisions.append(decision)
        if decision.action is DefenseAction.BLOCK:
            raise _Blocked
        return decision.redacted_content or text


def _with_arguments(call: ToolCall, arguments: str | dict[str, Any]) -> ToolCall:
    return call.model_copy(update={"function": call.function.model_copy(update={"arguments": arguments})})


async def _map_strings(value: Any, screen: Callable[[str], Coroutine[Any, Any, str]]) -> Any:
    """``value`` with every string in it, at any depth, passed through ``screen``. Keys are left as they are."""
    if isinstance(value, str):
        return await screen(value)
    if isinstance(value, list):
        return [await _map_strings(v, screen) for v in value]
    if isinstance(value, dict):
        return {k: await _map_strings(v, screen) for k, v in value.items()}
    return value
