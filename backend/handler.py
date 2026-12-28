"""HTTP & SSE request handler for the Python RAG application."""

import base64
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler
import json
import threading
import time
import urllib.error
from urllib.parse import parse_qs, urlparse

from backend.api_client import iter_stream_tokens, open_chat_stream
from backend.config import (
    BASE_DIR,
    MAX_REQUEST_BYTES,
    MAX_UPLOAD_BYTES,
    PROMPT_CACHE_MAX_ENTRIES,
    PROMPT_CACHE_TTL_SECONDS,
    RATE_LIMIT_MAX_REQUESTS,
    RATE_LIMIT_WINDOW_SECONDS,
    SYSTEM_PROMPT,
    get_settings,
)
from backend.prompt_cache import PromptCache
from backend.rag_engine import RagStore
from backend.validation import redact_sensitive_text, sanitize_filename, validate_question

JS_CONTENT_TYPE = "application/javascript; charset=utf-8"
NOT_FOUND_ERROR = "Not found"

STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/js/main.js": ("js/main.js", JS_CONTENT_TYPE),
    "/js/markdown.js": ("js/markdown.js", JS_CONTENT_TYPE),
}

CSP_POLICY = (
    "default-src 'self'; "
    "style-src 'self'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)

_rag_store = RagStore()
_prompt_cache = PromptCache(
    ttl_seconds=PROMPT_CACHE_TTL_SECONDS,
    max_entries=PROMPT_CACHE_MAX_ENTRIES,
)
_rate_lock = threading.Lock()
_request_timestamps: dict[str, deque[float]] = defaultdict(deque)


def _is_rate_limited(client_ip: str) -> bool:
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _rate_lock:
        timestamps = _request_timestamps[client_ip]
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()
        if len(timestamps) >= RATE_LIMIT_MAX_REQUESTS:
            return True
        timestamps.append(now)
        return False


class RagHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send_security_headers(self, include_csp: bool = False) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if include_csp:
            self.send_header("Content-Security-Policy", CSP_POLICY)

    def send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _is_valid_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        parsed = urlparse(origin)
        host = self.headers.get("Host", "")
        return parsed.scheme in ("http", "https") and parsed.netloc == host

    def _read_json_body(self, max_bytes: int) -> tuple[dict | None, tuple[int, str] | None]:
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("application/json"):
            return None, (415, "Unsupported media type. Expected application/json.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None, (400, "Invalid Content-Length header.")
        if length <= 0:
            return None, (400, "Request body cannot be empty.")
        if length > max_bytes:
            return None, (413, "Request payload is too large.")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, (400, "Invalid JSON payload.")
        if not isinstance(body, dict):
            return None, (400, "JSON body must be an object.")
        return body, None

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/docs":
            self.send_json(200, {"documents": _rag_store.list_documents()})
            return

        if parsed.path not in STATIC_FILES:
            self.send_json(404, {"error": NOT_FOUND_ERROR})
            return

        relative_path, content_type = STATIC_FILES[parsed.path]
        file_path = BASE_DIR / relative_path
        if not file_path.exists():
            self.send_json(404, {"error": f"{relative_path} not found"})
            return

        content = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_security_headers(include_csp=content_type.startswith("text/html"))
        self.end_headers()
        self.wfile.write(content)

    def do_DELETE(self) -> None:
        if not self._is_valid_origin():
            self.send_json(403, {"error": "Forbidden origin."})
            return
        parsed = urlparse(self.path)
        if parsed.path != "/api/docs":
            self.send_json(404, {"error": NOT_FOUND_ERROR})
            return
        params = parse_qs(parsed.query)
        name = params.get("name", [None])[0]
        if name:
            _rag_store.remove_document(name)
        else:
            _rag_store.clear()
        _prompt_cache.clear()
        self.send_json(200, {"documents": _rag_store.list_documents()})

    def do_POST(self) -> None:
        if not self._is_valid_origin():
            self.send_json(403, {"error": "Forbidden origin."})
            return

        client_ip = self.client_address[0] if self.client_address else "unknown"
        if _is_rate_limited(client_ip):
            self.send_json(429, {"error": "Too many requests. Please wait a moment."})
            return

        route = urlparse(self.path).path
        if route == "/api/upload":
            self._handle_upload()
        elif route == "/api/chat":
            self._handle_chat()
        else:
            self.send_json(404, {"error": NOT_FOUND_ERROR})

    def _handle_upload(self) -> None:
        max_b64_request = int(MAX_UPLOAD_BYTES * 1.4) + 4096
        body, err = self._read_json_body(max_b64_request)
        if err or body is None:
            status, msg = err or (400, "Invalid upload")
            self.send_json(status, {"error": msg})
            return

        filename = body.get("filename")
        content_b64 = body.get("contentBase64")
        if not isinstance(filename, str) or not filename.strip() or not isinstance(content_b64, str):
            self.send_json(400, {"error": "Missing filename or file content."})
            return

        try:
            raw_bytes = base64.b64decode(content_b64, validate=True)
        except ValueError:
            self.send_json(400, {"error": "Invalid base64 file data."})
            return

        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            self.send_json(413, {"error": "File exceeds 5 MB limit."})
            return

        try:
            doc_info = _rag_store.add_document(sanitize_filename(filename), raw_bytes)
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
            return

        _prompt_cache.clear()
        self.send_json(200, {"uploaded": doc_info, "documents": _rag_store.list_documents()})

    def _send_sse_headers(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_security_headers()
        self.end_headers()

    def _send_sse_event(self, payload: dict) -> None:
        self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode("utf-8"))
        self.wfile.flush()

    def _send_chat_error(self, stream_started: bool, status_code: int, message: str) -> None:
        if stream_started:
            self._send_sse_event({"error": message})
        else:
            self.send_json(status_code, {"error": message})

    def _send_cached_chat(self, cached_text: str, cached_sources: list[dict[str, object]]) -> None:
        try:
            self._send_sse_headers()
            self._send_sse_event({"sources": cached_sources})
            self._send_sse_event({"cache_hit": True})
            self._send_sse_event({"token": cached_text})
            self._send_sse_event({"done": True})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _parse_chat_request(self) -> tuple[str, bool, list[dict]] | None:
        body, err = self._read_json_body(MAX_REQUEST_BYTES)
        if err or body is None:
            status, msg = err or (400, "Invalid request")
            self.send_json(status, {"error": msg})
            return None

        question = body.get("question")
        if not isinstance(question, str) or not question.strip():
            self.send_json(400, {"error": "Please enter a question."})
            return None
        question = question.strip()
        validation_error = validate_question(question)
        if validation_error:
            self.send_json(400, {"error": validation_error})
            return None

        docs = _rag_store.list_documents()
        if not docs:
            self.send_json(400, {"error": "Please upload at least one document first."})
            return None
        return question, bool(body.get("thinking", False)), docs

    def _build_chat_messages(self, question: str, thinking_enabled: bool) -> tuple[list[dict], list[dict[str, object]]]:
        thinking_instruction = (
            "\n\nExternal Thinking Mode: First, reason step-by-step inside <thinking>...</thinking> tags "
            "by checking the retrieved chunks carefully. Then provide your clear, grounded final answer outside the tags."
            if thinking_enabled
            else ""
        )
        chunks = _rag_store.retrieve(question)
        context_blocks = redact_sensitive_text(
            "\n\n---\n\n".join(
                f"[Source: {c.doc_name} | Chunk #{c.chunk_index}]\n{c.text}" for c in chunks
            )
        )
        system_message = (
            f"{SYSTEM_PROMPT}{thinking_instruction}\n\n"
            f"<retrieved_context>\n{context_blocks}\n</retrieved_context>"
        )
        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": question},
        ]
        sources: list[dict[str, object]] = [{"doc": c.doc_name, "chunk": c.chunk_index} for c in chunks]
        return messages, sources

    def _stream_chat_response(
        self,
        messages: list[dict],
        sources: list[dict[str, object]],
        cache_key: str,
        settings,
    ) -> None:
        stream_started = False
        collected_tokens: list[str] = []
        try:
            with open_chat_stream(
                messages,
                settings.model,
                settings.api_key,
                max_tokens=settings.max_tokens,
                temperature=settings.temperature,
            ) as upstream:
                self._send_sse_headers()
                stream_started = True
                self._send_sse_event({"sources": sources})

                for token in iter_stream_tokens(upstream):
                    collected_tokens.append(token)
                    self._send_sse_event({"token": token})

                if collected_tokens:
                    _prompt_cache.set(cache_key, "".join(collected_tokens), sources)
                self._send_sse_event({"done": True})
        except urllib.error.HTTPError as exc:
            msg = (
                "Authentication failed. Please check the server configuration."
                if exc.code == 401
                else "Unable to generate a response right now. Please try again."
            )
            self._send_chat_error(stream_started, exc.code, msg)
        except urllib.error.URLError:
            self._send_chat_error(
                stream_started,
                502,
                "Could not reach the AI service. Please check your internet connection and try again.",
            )
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle_chat(self) -> None:
        settings = get_settings()
        if not settings.api_key:
            self.send_json(500, {"error": "The AI service is not configured. Please check the server settings."})
            return

        parsed = self._parse_chat_request()
        if parsed is None:
            return
        question, thinking_enabled, docs = parsed

        docs_signature = sorted((d["name"], d["chunks"]) for d in docs)
        cache_key = _prompt_cache.build_key(
            model=settings.model,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            thinking_enabled=thinking_enabled,
            docs_signature=docs_signature,
            question=question,
        )
        cached = _prompt_cache.get(cache_key)
        if cached is not None:
            self._send_cached_chat(*cached)
            return

        messages, sources = self._build_chat_messages(question, thinking_enabled)
        self._stream_chat_response(messages, sources, cache_key, settings)