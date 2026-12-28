---
name: code-push
description: Safely verifies, commits, and pushes DocRAG code changes to the remote git repository. Use when the user asks to commit, push, publish, or ship changes.
---

# Code Push

Safely prepare, commit, and push changes in DocRAG without leaking secrets or breaking the application.

## Steps

1. **Inspect repository state**
   - Run `git status`, `git branch --show-current`, and `git diff --stat` to confirm the active branch and modified files.

2. **Run safety checks before staging**
   - Never stage `.env`, API keys, `__pycache__/`, `*.pyc`, or `data/rag_store.db`.
   - Confirm no backend AI provider names (e.g., Groq, Gemini) or internal env var names leaked into frontend files (`index.html`, `style.css`, `js/`) or user-facing API error responses.

3. **Run quick verification**
   - Syntax-check Python files:

     ```powershell
     python -m py_compile app.py backend/api_client.py backend/config.py backend/handler.py backend/rag_engine.py backend/validation.py
     ```

4. **Stage & review the staged diff**
   - Stage only the intended files with `git add <file1> <file2> ...`.
   - Review `git diff --cached` to ensure no debug code, secrets, or unintended edits are included.

5. **Commit**
   - Write a clear, concise commit message summarizing the change:

     ```powershell
     git commit -m "Remove provider names from frontend UI"
     ```

6. **Push**
   - Push to the current tracking branch with `git push` (or `git push -u origin <branch>` if no upstream is set).
   - Never force-push (`--force`) or push directly to protected branches unless the user explicitly asks.

7. **Report result**
   - Share the branch name, commit hash and message, and push status.
