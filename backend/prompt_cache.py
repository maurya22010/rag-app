"""Thread-safe in-memory TTL prompt cache for repeated RAG queries."""

from collections import OrderedDict
import hashlib
import json
import threading
import time


class PromptCache:
    """Caches grounded responses keyed by prompt prefix, settings, and question."""

    def __init__(self, ttl_seconds: int = 300, max_entries: int = 64) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, tuple[float, str, list[dict[str, object]]]] = OrderedDict()

    @staticmethod
    def build_key(
        model: str,
        temperature: float,
        max_tokens: int,
        thinking_enabled: bool,
        docs_signature: list[tuple[str, int]],
        question: str,
    ) -> str:
        payload = json.dumps(
            {
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "thinking": thinking_enabled,
                "docs": docs_signature,
                "question": " ".join(question.lower().split()),
            },
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def get(self, key: str) -> tuple[str, list[dict[str, object]]] | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, response_text, sources = entry
            if now >= expires_at:
                del self._entries[key]
                return None
            # Refresh TTL and LRU order on cache hit
            self._entries.move_to_end(key)
            self._entries[key] = (now + self._ttl_seconds, response_text, sources)
            return response_text, sources

    def set(self, key: str, response_text: str, sources: list[dict[str, object]]) -> None:
        if not response_text:
            return
        now = time.monotonic()
        with self._lock:
            self._entries[key] = (now + self._ttl_seconds, response_text, sources)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
