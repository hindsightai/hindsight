"""Memory Defense for what comes with a retain item besides its text: context, metadata, entities.

They are stored with the memory and read by extraction, like the text, so a secret in one of them
has to go the same way. Tags and the document id are left alone: a tag decides who may see the
memory and the id decides which document is replaced, so rewriting either would do something else
than remove a secret. One found there is logged.
"""

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ...extensions.memory_defense import DefenseAction, DefenseDecision, apply_redaction
from ..metadata_utils import drop_null_values

logger = logging.getLogger(__name__)

# Between two fields in the text that is screened. A control character, so a field rarely holds it.
_SEPARATOR = "\n\x1e\n"

Screen = Callable[[str], Awaitable[DefenseDecision]]


@dataclass
class ItemFields:
    """The screened fields of one item, in the shapes the item has them."""

    context: str | None
    metadata: dict[str, Any] | None
    entities: list[dict[str, Any]] | None

    @classmethod
    def of(cls, item: Mapping[str, Any]) -> "ItemFields":
        return cls(context=item.get("context"), metadata=item.get("metadata"), entities=item.get("entities"))

    def same_as(self, other: "ItemFields") -> bool:
        """Equal but for what ingress tidies: nulls, and entities with no name."""
        return (
            (self.context or "") == (other.context or "")
            and drop_null_values(self.metadata) == drop_null_values(other.metadata)
            and self._entity_names() == other._entity_names()
        )

    def _entity_names(self) -> list[str]:
        names = [e.get("text") or "" for e in self.entities or []]
        return [n for n in names if n.strip()]

    def put_into(self, item: dict[str, Any]) -> None:
        """Replace the item's fields. One it does not have is not added."""
        for key in ("context", "metadata", "entities"):
            if item.get(key):
                item[key] = getattr(self, key)


@dataclass
class FieldScreening:
    """A non-allow decision, and the fields as they may be stored (None when blocked)."""

    decision: DefenseDecision
    fields: ItemFields | None


@dataclass
class _Entry:
    """One value and the name it goes by. The name is screened with it: ``password: hunter2``
    is a credential, ``hunter2`` is not known to be one."""

    name: str
    value: str

    @property
    def text(self) -> str:
        return f"{self.name}: {self.value}"

    def read_back(self, screened: str) -> None:
        """Take name and value from their text after redaction, which may have replaced either."""
        if screened == self.text:
            return
        if screened.startswith(f"{self.name}: "):
            self.value = screened[len(self.name) + 2 :]
        elif screened.endswith(f": {self.value}"):
            self.name = screened[: -len(self.value) - 2]
        else:  # one match over both
            self.value = screened


@dataclass(frozen=True)
class _Named:
    """A value and the name it goes by, as they may be stored."""

    name: str
    value: Any


async def screen_fields(fields: ItemFields, screen: Screen) -> FieldScreening | None:
    """Screen the fields, or None when there is nothing to change.

    All of them in one call, because a detector may be a model call, and because each call that
    matches is reported.
    """
    entries: list[_Entry] = []
    rebuilt = _rebuilder(fields, entries)
    if not entries:
        return None
    decision = await screen(_SEPARATOR.join(e.text for e in entries))
    if decision.action is DefenseAction.ALLOW:
        return None
    if decision.action is DefenseAction.BLOCK:
        return FieldScreening(decision=decision, fields=None)
    parts = (decision.redacted_content or "").split(_SEPARATOR)
    if len(parts) != len(entries) or any(_SEPARATOR in e.text for e in entries):
        # A match ran over a separator, or a field holds one. One by one, then.
        parts = []
        for entry in entries:
            alone = await screen(entry.text)
            if alone.action is DefenseAction.BLOCK:
                return FieldScreening(decision=alone, fields=None)
            redacted = alone.action is DefenseAction.REDACT and alone.redacted_content
            parts.append(redacted or entry.text)
    for entry, part in zip(entries, parts, strict=True):
        entry.read_back(part)
    return FieldScreening(decision=decision, fields=rebuilt())


def _rebuilder(fields: ItemFields, entries: list[_Entry]) -> Callable[[], ItemFields]:
    """List the fields' values in ``entries``; the result puts them back as they are by then."""

    def _take(name: str, value: Any) -> Callable[[], _Named]:
        if isinstance(value, dict):
            children = [_take(str(k), v) for k, v in value.items()]
            return lambda: _Named(name, {n.name: n.value for n in (c() for c in children)})
        if isinstance(value, list):
            children = [_take(name, v) for v in value]
            return lambda: _Named(name, [c().value for c in children])
        if value is None or isinstance(value, bool) or not str(value).strip():
            return lambda: _Named(name, value)
        original = str(value)
        entry = _Entry(name=name, value=original)
        entries.append(entry)
        # Unchanged, it keeps its type: a number stays a number.
        return lambda: _Named(entry.name, value if entry.value == original else entry.value)

    context = _take("context", fields.context)
    metadata = _take("metadata", fields.metadata)
    names = [_take("entity", e.get("text")) for e in fields.entities or []]

    def _rebuild() -> ItemFields:
        entities = fields.entities
        if entities:
            # Dropped, not redacted: an entity called [REDACTED:...] would link every memory that
            # ever lost one.
            entities = [e for e, name in zip(entities, names, strict=True) if name() == _Named("entity", e.get("text"))]
        return ItemFields(context=context().value, metadata=metadata().value, entities=entities)

    return _rebuild


def warn_about_identifiers(bank_id: str, document_id: str | None, tags: list[str]) -> None:
    """Log that a tag or the document id holds something the patterns know. Never the value."""
    for what, values in (("document id", [document_id or ""]), ("tag", tags)):
        labels = sorted({label for v in values for label in apply_redaction(v).matched_types})
        if labels:
            logger.warning(
                "Memory Defense: a %s in bank %s looks like %s. It is stored as sent: tags and document ids "
                "are never rewritten.",
                what,
                bank_id,
                ", ".join(labels),
            )
