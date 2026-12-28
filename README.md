# DocRAG

A lightweight, zero-dependency Python + Vanilla JS **Retrieval Augmented Generation (RAG)** web application powered by the Groq API and Gemini embeddings. Upload any document and ask grounded questions with real-time SSE streaming, source chunk citations, and persistent hybrid search.

## Features

- **Any-Document Extraction**: Supports `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.json`, `.html`, and code files using Python's standard library (plus `pypdf`/`PyPDF2` if installed).
- **Batch Neural Embeddings + Offline Fallback**: Generates 3072-dim embeddings in batches (up to 100 chunks per call) via Gemini `batchEmbedContents` (`gemini-embedding-001`) when `GEMINI_API_KEY` is set, or falls back to local 256-dim n-gram vectors offline.
- **Persistent SQLite Storage**: Saves chunks and embedding vectors in `data/rag_store.db` so uploaded documents survive server restarts.
- **Hybrid Search (BM25 + Semantic + RRF)**: Searches an Okapi BM25 lexical index (`k1=1.5`, `b=0.75`) and a Cosine Similarity vector index in parallel, then fuses rankings using Reciprocal Rank Fusion (`rrf_k=60`).
- **Rich UI & Copy**: Streams answers via SSE with Markdown/table/code rendering, an optional **Deep Thinking** toggle, source chunk pills (`doc #chunk`), groundedness badge, and a **Copy** button (`text/html` + clean `text/plain`).
- **Responsible AI & Security Controls**:
  - Question safety filtering and automatic PII redaction (SSNs, payment card numbers) in `backend/validation.py`
  - Security headers (`Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`)
  - Origin validation, 5 MB upload cap, and per-IP rate limiting

## Core RAG Pipeline

1. **Extract**: Pulls readable text from uploaded files.
2. **Chunk**: Splits text into overlapping chunks (`CHUNK_SIZE=700`, `CHUNK_OVERLAP=120`).
3. **Embed & Store**: Generates embedding vectors in batches (`_embed_texts()`) and stores chunks + vectors in SQLite (`data/rag_store.db`).
4. **Hybrid Retrieve**: Ranks chunks with parallel BM25 + Cosine Similarity indexes, merges rankings with Reciprocal Rank Fusion (`rrf_k=60`), and selects the top-K (`TOP_K_CHUNKS=4`) chunks.
5. **Generate**: Redacts sensitive PII, injects `<retrieved_context>`, and streams the grounded answer from Groq (`POST /api/chat`).

## Project Structure

```text
.
├── app.py                              # Server entrypoint (ThreadingHTTPServer)
├── favicon.svg                         # DocRAG tab icon
├── index.html                          # DocRAG UI & metadata
├── style.css                           # Dark theme & responsive layout
├── .env.example                        # Environment variable template
├── GEMINI.md                           # Project rules and conventions
├── .agents/
│   └── skills/
│       ├── code-review/SKILL.md        # Code review skill
│       ├── code-push/SKILL.md          # Safe commit and push skill
│       ├── new-feature/SKILL.md        # New feature workflow skill
│       └── find-and-fix-issues/SKILL.md # Bug finding and fixing skill
├── backend/
│   ├── api_client.py                   # Groq streaming HTTP client & SSE token parser
│   ├── config.py                       # Settings, limits, DB path, and Responsible AI rules
│   ├── handler.py                      # HTTP/SSE handler, upload/chat routes, security headers
│   ├── rag_engine.py                   # Extraction, chunking, batch embeddings, SQLite + BM25/Hybrid retrieval
│   └── validation.py                   # Question safety checks & PII redaction
└── js/
    ├── main.js                         # Upload, SSE streaming, source badges, rich Copy
    └── markdown.js                     # HTML-escaped Markdown & table renderer
```

## Setup & Running

1. **Configure environment variables**

   Copy `.env.example` to `.env` and add your API keys:

   ```powershell
   Copy-Item .env.example .env
   ```

   Edit `.env`:

   ```env
   GROQ_API_KEY=your_groq_api_key_here
   GROQ_MODEL=openai/gpt-oss-120b
   MAX_TOKENS=2048
   TEMPERATURE=0.1
   HOST=127.0.0.1
   PORT=8000
   GEMINI_API_KEY=your_gemini_api_key_here
   EMBEDDING_MODEL=gemini-embedding-001
   ```

   *(Note: `GEMINI_API_KEY` is optional—without it, DocRAG uses local 256-dim n-gram vectors offline.)*

2. **Start the server**

   ```powershell
   python app.py
   ```

3. **Open in browser**

   Visit `http://127.0.0.1:8000`.
