"""Core RAG engine: document text extraction, chunking, and TF-IDF retrieval."""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
import io
import json
import math
from pathlib import Path
import re
import sqlite3
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib

from backend.config import CHUNK_OVERLAP, CHUNK_SIZE, RAG_DB_PATH, TOP_K_CHUNKS, get_settings

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
_BM25_K1 = 1.5
_BM25_B = 0.75
_LOCAL_EMBED_DIMS = 256


@dataclass(frozen=True)
class DocChunk:
    doc_name: str
    chunk_index: int
    text: str
    tf: Counter
    doc_len: int
    embedding: tuple[float, ...]


class _HtmlTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"} and self._skip > 0:
            self._skip -= 1
        elif tag.lower() in {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "br"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip == 0 and data.strip():
            self._parts.append(" ".join(data.split()) + " ")

    def get_text(self) -> str:
        return "\n".join(line.strip() for line in "".join(self._parts).splitlines() if line.strip())


def _extract_docx(raw_bytes: bytes) -> str:
    """Extract paragraph text from a .docx archive using stdlib zipfile + XML."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs = []
    for para in root.iter():
        if para.tag.endswith("}p"):
            texts = [node.text for node in para.iter() if node.tag.endswith("}t") and node.text]
            if texts:
                paragraphs.append("".join(texts))
    return "\n".join(paragraphs)


def _extract_pdf_fallback(raw_bytes: bytes) -> str:
    """Basic pure-Python PDF text extractor for uncompressed or FlateDecode streams."""
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw_bytes, re.DOTALL):
        stream_data = match.group(1)
        try:
            decoded = zlib.decompress(stream_data)
        except zlib.error:
            decoded = stream_data
        text_ops = re.findall(rb"\(([^()]{1,500})\)\s*Tj", decoded)
        for op in text_ops:
            chunks.append(op.decode("latin-1", errors="ignore"))
        array_ops = re.findall(rb"\[(.*?)\]\s*TJ", decoded, re.DOTALL)
        for arr in array_ops:
            parts = re.findall(rb"\(([^()]*)\)", arr)
            if parts:
                chunks.append("".join(p.decode("latin-1", errors="ignore") for p in parts))
    return "\n".join(line.strip() for line in chunks if line.strip())


def _extract_pdf(raw_bytes: bytes) -> str:
    """Extract text from PDF using pypdf/PyPDF2 if available, else stdlib fallback."""
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(io.BytesIO(raw_bytes))
            pages = [page.extract_text() or "" for page in reader.pages]
            joined = "\n".join(p.strip() for p in pages if p.strip())
            if joined:
                return joined
        except Exception:
            pass
    return _extract_pdf_fallback(raw_bytes)


def extract_text_from_file(filename: str, raw_bytes: bytes) -> str:
    """Extract readable text from any uploaded document type."""
    ext = Path(filename).suffix.lower()
    if ext == ".docx":
        return _extract_docx(raw_bytes)
    if ext == ".pdf":
        return _extract_pdf(raw_bytes)

    text = raw_bytes.decode("utf-8", errors="replace")
    if ext in {".html", ".htm"}:
        parser = _HtmlTextExtractor()
        parser.feed(text)
        return parser.get_text()
    if ext == ".json":
        try:
            return json.dumps(json.loads(text), indent=2)
        except json.JSONDecodeError:
            return text
    return text


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping chunks normalized for retrieval."""
    cleaned = "\n".join(line.strip() for line in text.replace("\r\n", "\n").splitlines() if line.strip())
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    step = max(1, size - overlap)
    while start < len(cleaned):
        chunk = cleaned[start : start + size].strip()
        if chunk:
            chunks.append(chunk)
        start += step
    return chunks


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _local_ngram_vector(text: str, dims: int = _LOCAL_EMBED_DIMS) -> tuple[float, ...]:
    """Build a normalized pure-Python character 3-gram vector for offline semantic fallback."""
    vec = [0.0] * dims
    cleaned = f" {re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()} "
    if len(cleaned) < 3:
        return tuple(vec)
    for i in range(len(cleaned) - 2):
        gram = cleaned[i : i + 3]
        idx = zlib.crc32(gram.encode("utf-8")) % dims
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return tuple(v / norm for v in vec)


def _embed_texts(texts: list[str]) -> list[tuple[float, ...]]:
    """Generate embeddings in batches via Gemini batchEmbedContents, else local n-gram vectors."""
    if not texts:
        return []
    settings = get_settings()
    if not settings.gemini_api_key:
        return [_local_ngram_vector(t) for t in texts]

    results: list[tuple[float, ...]] = []
    batch_size = 100
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.embedding_model}:batchEmbedContents?key={settings.gemini_api_key}"
    )
    model_path = f"models/{settings.embedding_model}"

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        requests = [
            {"model": model_path, "content": {"parts": [{"text": t[:4000]}]}}
            for t in batch
        ]
        payload = json.dumps({"requests": requests}).encode("utf-8")
        req = urllib.request.Request(
            url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                embeddings = json.loads(resp.read().decode("utf-8")).get("embeddings", [])
            if len(embeddings) == len(batch):
                for item in embeddings:
                    values = item.get("values", [])
                    norm = math.sqrt(sum(v * v for v in values)) or 1.0
                    results.append(tuple(float(v) / norm for v in values))
                continue
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
            pass
        results.extend(_local_ngram_vector(t) for t in batch)

    return results


def _embed_text(text: str) -> tuple[float, ...]:
    """Generate a single text embedding."""
    return _embed_texts([text])[0]


def _cosine_similarity(vec_a: tuple[float, ...], vec_b: tuple[float, ...]) -> float:
    """Compute cosine similarity between two unit-normalized vectors."""
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    return sum(a * b for a, b in zip(vec_a, vec_b))


def _compute_doc_frequencies(all_chunks: list[DocChunk], unique_terms: set[str]) -> Counter[str]:
    """Count how many chunks contain each query term."""
    df: Counter[str] = Counter()
    for term in unique_terms:
        df[term] = sum(1 for chunk in all_chunks if chunk.tf.get(term, 0) > 0)
    return df


def _bm25_score(
    chunk: DocChunk,
    query_tokens: list[str],
    df: Counter[str],
    total_docs: int,
    avgdl: float,
) -> float:
    """Compute Okapi BM25 relevance score for a single chunk."""
    score = 0.0
    length_norm = 1.0 - _BM25_B + _BM25_B * (chunk.doc_len / avgdl)
    for term in query_tokens:
        tf = chunk.tf.get(term, 0)
        if tf <= 0:
            continue
        idf = math.log(1.0 + (total_docs - df[term] + 0.5) / (df[term] + 0.5))
        score += idf * ((tf * (_BM25_K1 + 1.0)) / (tf + _BM25_K1 * length_norm))
    return score


class RagStore:
    """Persistent SQLite-backed document store with Okapi BM25 retrieval."""

    def __init__(self, db_path: Path | None = RAG_DB_PATH) -> None:
        self._lock = threading.Lock()
        self._docs: dict[str, list[DocChunk]] = {}
        self._db_path = db_path
        if self._db_path is not None:
            self._init_db()
            self._load_from_db()

    @contextmanager
    def _connect(self):
        assert self._db_path is not None
        conn = sqlite3.connect(self._db_path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        assert self._db_path is not None
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                    doc_name TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    embedding TEXT NOT NULL DEFAULT '[]',
                    PRIMARY KEY (doc_name, chunk_index)
                )
                """
            )
            cols = {row[1] for row in conn.execute("PRAGMA table_info(chunks)").fetchall()}
            if "embedding" not in cols:
                conn.execute("ALTER TABLE chunks ADD COLUMN embedding TEXT NOT NULL DEFAULT '[]'")

    def _load_from_db(self) -> None:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT doc_name, chunk_index, text, embedding FROM chunks ORDER BY doc_name, chunk_index"
            ).fetchall()
        for doc_name, chunk_index, text, emb_json in rows:
            tf = Counter(_tokenize(text))
            try:
                emb = tuple(float(x) for x in json.loads(emb_json))
            except (TypeError, ValueError):
                emb = _local_ngram_vector(text)
            if not emb:
                emb = _local_ngram_vector(text)
            self._docs.setdefault(doc_name, []).append(
                DocChunk(
                    doc_name=doc_name,
                    chunk_index=chunk_index,
                    text=text,
                    tf=tf,
                    doc_len=sum(tf.values()),
                    embedding=emb,
                )
            )

    def add_document(self, filename: str, raw_bytes: bytes) -> dict:
        safe_name = Path(filename).name or "uploaded_document.txt"
        extracted = extract_text_from_file(safe_name, raw_bytes)
        raw_chunks = chunk_text(extracted)
        if not raw_chunks:
            raise ValueError(f"Could not extract readable text from '{safe_name}'.")

        embeddings = _embed_texts(raw_chunks)
        doc_chunks = []
        for idx, (chunk, emb) in enumerate(zip(raw_chunks, embeddings)):
            tf = Counter(_tokenize(chunk))
            doc_chunks.append(
                DocChunk(
                    doc_name=safe_name,
                    chunk_index=idx + 1,
                    text=chunk,
                    tf=tf,
                    doc_len=sum(tf.values()),
                    embedding=emb,
                )
            )
        with self._lock:
            self._docs[safe_name] = doc_chunks
            if self._db_path is not None:
                with self._connect() as conn:
                    conn.execute("DELETE FROM chunks WHERE doc_name = ?", (safe_name,))
                    conn.executemany(
                        "INSERT INTO chunks (doc_name, chunk_index, text, embedding) VALUES (?, ?, ?, ?)",
                        [(c.doc_name, c.chunk_index, c.text, json.dumps(list(c.embedding))) for c in doc_chunks],
                    )
        return {"name": safe_name, "chunks": len(doc_chunks), "chars": len(extracted)}

    def remove_document(self, doc_name: str) -> bool:
        safe_name = Path(doc_name).name
        with self._lock:
            removed = self._docs.pop(safe_name, None) is not None
            if removed and self._db_path is not None:
                with self._connect() as conn:
                    conn.execute("DELETE FROM chunks WHERE doc_name = ?", (safe_name,))
            return removed

    def clear(self) -> None:
        with self._lock:
            self._docs.clear()
            if self._db_path is not None:
                with self._connect() as conn:
                    conn.execute("DELETE FROM chunks")

    def list_documents(self) -> list[dict]:
        with self._lock:
            return [
                {"name": name, "chunks": len(chunks), "chars": sum(len(c.text) for c in chunks)}
                for name, chunks in self._docs.items()
            ]

    def retrieve(self, query: str, top_k: int = TOP_K_CHUNKS) -> list[DocChunk]:
        """Multi-Index RAG retrieval: fuse BM25 index + Semantic Vector index via RRF."""
        query_tokens = _tokenize(query)
        with self._lock:
            all_chunks = [c for chunks in self._docs.values() for c in chunks]

        if not all_chunks or not query_tokens:
            return []

        total_docs = len(all_chunks)
        avgdl = (sum(c.doc_len for c in all_chunks) / total_docs) or 1.0
        df = _compute_doc_frequencies(all_chunks, set(query_tokens))
        query_vec = _embed_text(query)

        bm25_scored = [
            (i, _bm25_score(c, query_tokens, df, total_docs, avgdl))
            for i, c in enumerate(all_chunks)
        ]
        bm25_ranked = sorted(
            ((i, s) for i, s in bm25_scored if s > 0),
            key=lambda item: item[1],
            reverse=True,
        )

        semantic_scored = [
            (i, _cosine_similarity(query_vec, c.embedding))
            for i, c in enumerate(all_chunks)
        ]
        semantic_ranked = sorted(
            ((i, s) for i, s in semantic_scored if s > 0),
            key=lambda item: item[1],
            reverse=True,
        )

        rrf_k = 60.0
        rrf_scores: dict[int, float] = {}
        for rank, (idx, _) in enumerate(bm25_ranked, start=1):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (rrf_k + rank)
        for rank, (idx, _) in enumerate(semantic_ranked, start=1):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (rrf_k + rank)

        if not rrf_scores:
            return all_chunks[:top_k]
        top_indices = sorted(rrf_scores, key=lambda idx: rrf_scores[idx], reverse=True)[:top_k]
        return [all_chunks[idx] for idx in top_indices]
