# -*- coding: utf-8 -*-
"""Remember which messages were already saved, across restarts.

Saves append to one Hindsight document per chat session, so sending a message twice would store it
twice. QwenPaw re-submits earlier messages on ``/new`` and ``/compact``, including after a restart.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Iterable
from pathlib import Path

MAX_SAVED_IDS = 5_000


class SavedMessages:
    """A bounded, persisted set of message ids."""

    def __init__(self, path: Path) -> None:
        self.path = path
        # Two chat sessions of one Agent can finish together, and each save runs in its own thread.
        self._lock = threading.Lock()
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            self._ids = OrderedDict.fromkeys(str(item) for item in stored)
        except (OSError, ValueError, TypeError):
            self._ids = OrderedDict()

    def __contains__(self, message_id: str) -> bool:
        return message_id in self._ids

    def add(self, message_ids: Iterable[str]) -> None:
        with self._lock:
            for message_id in message_ids:
                self._ids[message_id] = None
                self._ids.move_to_end(message_id)
            while len(self._ids) > MAX_SAVED_IDS:
                self._ids.popitem(last=False)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix=".saved-", dir=self.path.parent)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                    json.dump(list(self._ids), stream)
                os.replace(temporary, self.path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
