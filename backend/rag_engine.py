"""Core RAG engine: document text extraction, chunking, and TF-IDF retrieval."""

from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
import io
import json
import math
from pathlib import Path
import re
import threading
import xml.etree.ElementTree as ET
import zipfile
import zlib

from backend.config import CHUNK_OVERLAP, CHUNK_SIZE, TOP_K_CHUNKS

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)


@dataclass(frozen=True)
class DocChunk:
    doc_name: str
    chunk_index: int
    text: str
    tf: Counter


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


class RagStore:
    """In-memory document store with TF-IDF cosine-like retrieval."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._docs: dict[str, list[DocChunk]] = {}

    def add_document(self, filename: str, raw_bytes: bytes) -> dict:
        safe_name = Path(filename).name or "uploaded_document.txt"
        extracted = extract_text_from_file(safe_name, raw_bytes)
        raw_chunks = chunk_text(extracted)
        if not raw_chunks:
            raise ValueError(f"Could not extract readable text from '{safe_name}'.")

        doc_chunks = [
            DocChunk(
                doc_name=safe_name,
                chunk_index=idx + 1,
                text=chunk,
                tf=Counter(_tokenize(chunk)),
            )
            for idx, chunk in enumerate(raw_chunks)
        ]
        with self._lock:
            self._docs[safe_name] = doc_chunks
        return {"name": safe_name, "chunks": len(doc_chunks), "chars": len(extracted)}

    def remove_document(self, doc_name: str) -> bool:
        safe_name = Path(doc_name).name
        with self._lock:
            return self._docs.pop(safe_name, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._docs.clear()

    def list_documents(self) -> list[dict]:
        with self._lock:
            return [
                {"name": name, "chunks": len(chunks), "chars": sum(len(c.text) for c in chunks)}
                for name, chunks in self._docs.items()
            ]

    def retrieve(self, query: str, top_k: int = TOP_K_CHUNKS) -> list[DocChunk]:
        query_tokens = _tokenize(query)
        with self._lock:
            all_chunks = [c for chunks in self._docs.values() for c in chunks]

        if not all_chunks or not query_tokens:
            return []

        total_docs = len(all_chunks)
        df: Counter[str] = Counter()
        for chunk in all_chunks:
            for term in set(query_tokens):
                if chunk.tf.get(term, 0) > 0:
                    df[term] += 1

        scored: list[tuple[float, DocChunk]] = []
        for chunk in all_chunks:
            norm = math.sqrt(sum(v * v for v in chunk.tf.values())) or 1.0
            score = 0.0
            for term in query_tokens:
                tf = chunk.tf.get(term, 0)
                if tf > 0:
                    idf = math.log((total_docs + 1) / (df[term] + 1)) + 1.0
                    score += (tf * idf) / norm
            if score > 0:
                scored.append((score, chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            return all_chunks[:top_k]
        return [chunk for _, chunk in scored[:top_k]]
