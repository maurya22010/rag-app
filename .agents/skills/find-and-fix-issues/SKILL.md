---
name: find-and-fix-issues
description: Diagnoses, fixes, and verifies bugs, errors, security issues, and UI or backend defects in DocRAG. Use when debugging failures, tracking down regressions, or fixing reported issues and bugs.
---

# Find and Fix Issues / Bugs

Systematically locate root causes, apply minimal fixes, and verify bugs are resolved in DocRAG.

## Steps

1. **Reproduce & gather context**
   - Identify the symptom (error message, broken UI behavior, wrong retrieval results, failed upload, or SSE streaming issue).
   - Inspect relevant code, `git status` / `git diff`, and any logs or stack traces.

2. **Trace the root cause**
   - Follow the failing path end-to-end (UI event → `fetch` in `js/main.js` → route in `backend/handler.py` → `backend/rag_engine.py` / `backend/api_client.py` / `backend/validation.py` → response/render in `js/markdown.js`).
   - Check common DocRAG pitfalls: unescaped HTML/XSS, malformed Markdown regexes, missing input validation, SQLite/chunking edge cases, SSE parsing/abort handling, and exposed provider names in error messages.

3. **Apply a minimal, targeted fix**
   - Fix the root cause directly instead of adding workarounds.
   - Avoid unrelated refactors or new dependencies.
   - Keep `GEMINI.md` rules intact (security headers, PII redaction, zero provider leaks in the frontend, grounding/citations).

4. **Check for related issues**
   - Scan nearby lines or similar code paths for the same bug pattern before finishing.

5. **Verify the fix**
   - Syntax-check Python files:

     ```powershell
     python -m py_compile app.py backend/api_client.py backend/config.py backend/handler.py backend/rag_engine.py backend/validation.py
     ```

   - Confirm the original issue is resolved and no regressions were introduced.

6. **Report findings**
   - Summarize the **root cause**, the **fix applied** (with file links and line numbers), and **verification results**.
