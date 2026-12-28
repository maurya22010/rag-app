---
name: code-review
description: Reviews code changes in DocRAG for bugs, security issues, XSS risks, secret leaks, frontend provider leaks, and project convention violations. Use when reviewing diffs, PRs, or changed files before committing or pushing.
---

# Code Review

Review changed files in DocRAG systematically before committing or pushing.

## Steps

1. **Inspect changes**
   - Run `git status` and `git diff` (or read the modified files directly if not in a git repository).

2. **Check security & privacy**
   - Confirm no hardcoded API keys, tokens, `.env`, or `data/rag_store.db` files are included or staged.
   - Verify frontend rendering escapes raw HTML before injecting Markdown (no XSS via `innerHTML`).
   - Verify backend handlers preserve security headers, origin validation, 5 MB upload limits, filename sanitization, rate limiting, and PII redaction (`backend/validation.py`).

3. **Check frontend rules**
   - Verify no backend AI provider names (e.g., Groq, Gemini) or internal env var names appear in `index.html`, `style.css`, `js/`, or JSON/SSE error responses sent to the browser.
   - Confirm status, empty-state, and error messages are clear and user-friendly.

4. **Check RAG & runtime correctness**
   - Ensure document extraction, chunking, SQLite persistence, BM25 + semantic hybrid retrieval, SSE streaming, Deep Thinking toggle, and citation badges still work properly.
   - Check edge cases such as empty inputs, unsupported files, upload failures, and aborted streams.

5. **Run quick verification**
   - Syntax-check Python files:

     ```powershell
     python -m py_compile app.py backend/api_client.py backend/config.py backend/handler.py backend/rag_engine.py backend/validation.py
     ```

   - Carefully inspect modified JS files for syntax and runtime errors.

6. **Report findings**
   - Group findings by severity (**Critical**, **Warning**, **Suggestion**) with file paths and line numbers.
   - Suggest concise, targeted fixes and summarize whether the changes are safe to commit and push.
