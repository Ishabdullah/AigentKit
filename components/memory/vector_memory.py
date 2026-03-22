"""
vector_memory.py — Semantic vector memory backend for AigentKit

Stores conversation turns as embeddings in SQLite and retrieves the most
relevant past context for each new query via cosine similarity.
Not called by the LLM — invoked directly by the agent core.
"""

import json
import os
import sqlite3
import struct
from datetime import datetime

REGISTRY = {
    "name": "vector_memory",
    "description": (
        "Semantic memory using embeddings. "
        "Stores conversation turns as vectors "
        "and retrieves the most relevant past "
        "context for each new query."
    ),
    "input_schema": None,
    "tags": ["memory", "vector", "semantic"],
}

_DEFAULT_DB_PATH = os.path.expanduser("~/AigentKit/logs/vector_memory.db")
_DEFAULT_EMBED_URL = "http://localhost:8081/v1/embeddings"


class VectorMemory:
    """Semantic vector memory backend using SQLite and local embeddings."""

    def __init__(
        self,
        embed_url: str | None = None,
        db_path: str | None = None,
        top_k: int = 5,
    ):
        self.embed_url = embed_url or _DEFAULT_EMBED_URL
        self.db_path = db_path or _DEFAULT_DB_PATH
        self.top_k = top_k

        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    role      TEXT,
                    content   TEXT,
                    embedding BLOB,
                    timestamp TEXT
                )
                """
            )
            conn.commit()
            conn.close()
        except Exception as exc:  # noqa: BLE001
            print(f"[vector_memory] DB init error: {exc}")

        self._saved_hashes = self._load_saved_hashes()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _load_saved_hashes(self) -> set:
        """Load hashes of all already-stored memory contents."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT content FROM memories")
            rows = cursor.fetchall()
            conn.close()
            return {hash(content) for (content,) in rows}
        except Exception as exc:  # noqa: BLE001
            print(f"[vector_memory] Hash load error: {exc}")
            return set()

    def _embed(self, text: str) -> list | None:
        """POST text to the embedding service; return list of floats or None."""
        import urllib.request

        payload = json.dumps({"input": text, "model": "nomic"}).encode("utf-8")
        req = urllib.request.Request(
            self.embed_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            return body["data"][0]["embedding"]
        except Exception as exc:  # noqa: BLE001
            print(f"[vector_memory] Embedding error: {exc}")
            return None

    def _vec_to_blob(self, vec: list) -> bytes:
        return struct.pack(f"{len(vec)}f", *vec)

    def _blob_to_vec(self, blob: bytes) -> list:
        n = len(blob) // 4
        return list(struct.unpack(f"{n}f", blob))

    def _cosine_similarity(self, a: list, b: list) -> float:
        if not a or not b:
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        mag_a = sum(x * x for x in a) ** 0.5
        mag_b = sum(x * x for x in b) ** 0.5
        if mag_a == 0.0 or mag_b == 0.0:
            return 0.0
        return dot / (mag_a * mag_b)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def save(self, history: list) -> None:
        """Embed and store any new user/assistant messages from history."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            for msg in history:
                role = msg.get("role")
                if role not in ("user", "assistant"):
                    continue
                if "tool_calls" in msg:
                    continue
                content = msg.get("content") or ""
                h = hash(role + content)
                if h in self._saved_hashes:
                    continue
                embedding = self._embed(content)
                blob = self._vec_to_blob(embedding) if embedding else None
                timestamp = datetime.utcnow().isoformat()
                cursor.execute(
                    "INSERT INTO memories (role, content, embedding, timestamp) "
                    "VALUES (?, ?, ?, ?)",
                    (role, content, blob, timestamp),
                )
                self._saved_hashes.add(h)

            conn.commit()
            conn.close()
        except Exception as exc:  # noqa: BLE001
            print(f"[vector_memory] Save error: {exc}")

    def load(self) -> list:
        """Return empty list — vector memory uses get_relevant() instead."""
        return []

    def get_relevant(self, query: str) -> list:
        """Return the top_k most semantically similar memories for query."""
        query_vec = self._embed(query)
        if query_vec is None:
            return []

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT role, content, embedding FROM memories "
                "ORDER BY id DESC LIMIT 200"
            )
            rows = cursor.fetchall()
            conn.close()
        except Exception as exc:  # noqa: BLE001
            print(f"[vector_memory] get_relevant DB error: {exc}")
            return []

        scored = []
        for role, content, blob in rows:
            if blob is None:
                continue
            vec = self._blob_to_vec(blob)
            sim = self._cosine_similarity(query_vec, vec)
            scored.append({"role": role, "content": content, "similarity": sim})

        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[: self.top_k]

    def clear(self) -> None:
        """Delete all stored memories."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute("DELETE FROM memories")
            conn.commit()
            conn.close()
        except Exception as exc:  # noqa: BLE001
            print(f"[vector_memory] Clear error: {exc}")

    def summary(self) -> str:
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM memories")
            count = cursor.fetchone()[0]
            conn.close()
            return f"{count} memories stored"
        except Exception as exc:  # noqa: BLE001
            print(f"[vector_memory] Summary error: {exc}")
            return "0 memories stored"


def run(input=None):  # noqa: A002
    return "vector_memory backend"
