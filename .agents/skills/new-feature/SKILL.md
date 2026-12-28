---
name: new-feature
description: Plans, implements, and verifies a new feature in DocRAG following project architecture and conventions. Use when adding new UI features, API endpoints, retrieval capabilities, or workflow enhancements.
---

# New Feature

Design, implement, and verify a new feature in DocRAG with minimal, clean changes.

## Steps

1. **Clarify scope & acceptance criteria**
   - Restate what the feature should do, affected user flows, and any edge cases before editing code.
   - Ask briefly if key requirements are ambiguous.

2. **Check existing patterns & rules**
   - Read the relevant files first (`index.html`, `style.css`, `js/main.js`, `js/markdown.js`, `backend/handler.py`, `backend/rag_engine.py`, `backend/config.py`, `backend/validation.py`).
   - Follow `GEMINI.md`: zero external dependencies by default, no backend AI provider names (e.g., Groq, Gemini) or internal env vars in frontend files or API error responses, XSS escaping, PII redaction, and source grounding.

3. **Plan minimal edits**
   - Keep backend logic in `backend/` and UI logic in `js/` / `index.html` / `style.css`.
   - Reuse existing helpers (e.g., `send_json`, `validate_question`, `redact_sensitive_text`, `escapeHtml`, `renderRichContent`) instead of duplicating logic.

4. **Implement the feature**
   - Make focused, readable edits matching the repository's existing style.
   - Handle invalid inputs, empty states, loading states, and errors gracefully with clear user-facing messages.

5. **Verify the change**
   - Syntax-check Python files:

     ```powershell
     python -m py_compile app.py backend/api_client.py backend/config.py backend/handler.py backend/rag_engine.py backend/validation.py
     ```

   - Check that no provider names or internal env vars leaked into `index.html`, `style.css`, `js/`, or JSON/SSE error messages.
   - Confirm UI/API behavior matches the requested feature.

6. **Summarize**
   - Report files changed, what was added, verification performed, and any follow-up steps (such as restarting `python app.py` or refreshing the browser).
