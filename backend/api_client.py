"""Groq streaming chat completions client."""

import json
from typing import Iterator
import urllib.request

from backend.config import GROQ_API_URL


def open_chat_stream(
    messages: list[dict],
    model: str,
    api_key: str,
    max_tokens: int = 2048,
    temperature: float = 0.2,
):
    """Open a streaming SSE response from Groq chat completions."""
    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        GROQ_API_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "rag-app/1.0",
        },
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=60)


def iter_stream_tokens(upstream) -> Iterator[str]:
    """Yield incremental text tokens from an upstream SSE response."""
    while True:
        raw_line = upstream.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if data_str == "[DONE]":
            break
        try:
            chunk = json.loads(data_str)
            token = chunk.get("choices", [{}])[0].get("delta", {}).get("content", "")
        except (json.JSONDecodeError, IndexError, TypeError):
            continue
        if token:
            yield token
