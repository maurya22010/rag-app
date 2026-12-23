# DocRAG

A lightweight, zero-dependency Python + Vanilla JS **Retrieval Augmented Generation (RAG)** web application powered by the Groq API. Upload any document and ask grounded questions with real-time SSE streaming and source chunk citations.

## Core RAG Pipeline

1. **Extract**: Extracts readable text from `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.json`, `.html`, and code files using Python's standard library (plus `pypdf`/`PyPDF2` if installed).
2. **Chunk**: Splits extracted text into overlapping chunks (`CHUNK_SIZE=700`, `CHUNK_OVERLAP=120`).
3. **Retrieve**: Scores chunks against the user's question using TF-IDF (`RagStore.retrieve()`) and selects the top-K relevant chunks.
4. **Generate**: Injects `<retrieved_context>` into the system prompt and streams the grounded response from Groq (`POST /api/chat`), displaying cited source chunks in the UI.

## Setup & Running

1. Copy `.env.example` to `.env` and set `GROQ_API_KEY`:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Start the server:

   ```powershell
   python app.py
   ```

3. Open `http://127.0.0.1:8000` in your browser.
