"""
simple_file.py — File-based memory backend for AigentKit

Persists conversation history to a JSON file. Loaded on startup,
saved after every turn. Not called by the LLM — invoked directly
by the agent core.
"""

import json
import logging
import os

logger = logging.getLogger("aigentkit.agent")

REGISTRY = {
    "name": "simple_file",
    "description": (
        "Persists conversation history to a JSON file. "
        "Loads history on startup and saves after every turn."
    ),
    "input_schema": None,
    "tags": ["memory", "persistence"],
}

_DEFAULT_PATH = os.path.expanduser("~/AigentKit/logs/memory.json")


class SimpleFileMemory:
    """File-based conversation history backend."""

    def __init__(self, path: str | None = None, max_turns: int = 50):
        self._path = path or _DEFAULT_PATH
        self._max_turns = max_turns
        self._history: list[dict] = self.load()

    def load(self) -> list:
        """Read history from JSON file. Returns [] if missing or corrupt."""
        if not os.path.exists(self._path):
            return []
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
            logger.warning("Memory file has unexpected format, starting fresh.")
            return []
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not load memory file %s: %s", self._path, exc)
            return []

    def save(self, history: list) -> None:
        """Persist the last max_turns messages to disk."""
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            trimmed = history[-self._max_turns:]
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(trimmed, f, indent=2, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001
            logger.error("Could not save memory file %s: %s", self._path, exc)

    def clear(self) -> None:
        """Wipe the file and reset to an empty history."""
        self._history = []
        try:
            if os.path.exists(self._path):
                with open(self._path, "w", encoding="utf-8") as f:
                    json.dump([], f)
        except Exception as exc:  # noqa: BLE001
            logger.error("Could not clear memory file %s: %s", self._path, exc)


def run(input=None):  # noqa: A002
    return "simple_file memory backend"
