# DocRAG — Project Instructions

## Overview

DocRAG is a lightweight, zero-dependency Python (`ThreadingHTTPServer`) + Vanilla JS Retrieval Augmented Generation (RAG) web application for querying uploaded documents with grounded answers, real-time SSE streaming, and source citations.

## Project Structure

```text
rag-app/
├── app.py                              # Server entrypoint (ThreadingHTTPServer)
├── index.html                          # UI layout and metadata
├── style.css                           # Dark theme and responsive layout
├── favicon.svg                         # App icon
├── README.md                           # Setup and usage documentation
├── GEMINI.md                           # Project rules and conventions
├── .env.example                        # Environment variable template
├── .agents/
│   └── skills/
│       ├── code-review/SKILL.md        # Code review skill
│       ├── code-push/SKILL.md          # Safe commit and push skill
│       ├── new-feature/SKILL.md        # New feature workflow skill
│       └── find-and-fix-issues/SKILL.md # Bug finding and fixing skill
├── backend/
│   ├── api_client.py                   # Streaming LLM HTTP client and SSE parser
│   ├── config.py                       # Env loading, limits, DB path, system prompt
│   ├── handler.py                      # HTTP/SSE routes, security headers, rate limiting
│   ├── rag_engine.py                   # Extraction, chunking, embeddings, SQLite, hybrid search
│   └── validation.py                   # Safety checks, filename sanitization, PII redaction
└── js/
    ├── main.js                         # Upload, streaming, source badges, Copy button
    └── markdown.js                     # HTML-escaped Markdown, table, and code renderer
```

## Running & Verifying

- **Start server**:

  ```powershell
  python app.py
  ```

  Runs at `http://127.0.0.1:8000` by default.

- **Syntax check Python files** (PowerShell-safe):

  ```powershell
  python -m py_compile app.py backend/api_client.py backend/config.py backend/handler.py backend/rag_engine.py backend/validation.py
  ```

## Skills

Workspace skills live in `.agents/skills/`:

| Skill | Path | Purpose |
| :--- | :--- | :--- |
| `code-review` | `.agents/skills/code-review/SKILL.md` | Review changes for bugs, security/XSS issues, secret leaks, frontend provider leaks, and convention violations. |
| `code-push` | `.agents/skills/code-push/SKILL.md` | Safely verify, stage, commit, and push changes without leaking secrets or database files. |
| `new-feature` | `.agents/skills/new-feature/SKILL.md` | Plan, implement, and verify new features following DocRAG architecture and conventions. |
| `find-and-fix-issues` | `.agents/skills/find-and-fix-issues/SKILL.md` | Diagnose root causes, apply minimal fixes, and verify bugs/issues are resolved. |

## Rules & Conventions

- **Zero external dependencies by default**: Prefer Python's standard library and Vanilla JS. Do not introduce frameworks or build steps unless explicitly asked.
- **No provider names in the frontend**: Never expose backend AI provider names (e.g., Groq, Gemini) or internal env var names (e.g., `GROQ_API_KEY`) in `index.html`, `style.css`, `js/`, or JSON/SSE error messages returned to the browser. Always show clear, user-friendly messages.
- **Security & privacy**:
  - Escape untrusted HTML before rendering Markdown in `js/markdown.js` and `js/main.js` to prevent XSS.
  - Keep security headers, origin validation, the 5 MB upload cap, and per-IP rate limiting intact in `backend/handler.py`.
  - Never commit `.env`, API keys, `__pycache__/`, or `data/rag_store.db`.
  - Redact sensitive PII via `backend/validation.py` before sending retrieved context to the model.
- **Anti-hallucination & grounding**: Preserve source citations (`doc #chunk`), low default temperature (`0.2`), and the prompt rule to clearly state when uploaded documents do not contain an answer.
- **Minimal, focused changes**: Match the existing code style and avoid unrelated refactors.
