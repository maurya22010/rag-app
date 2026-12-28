from dataclasses import dataclass
import os
from pathlib import Path
import re

BASE_DIR = Path(__file__).resolve().parent.parent
RAG_DB_PATH = BASE_DIR / "data" / "rag_store.db"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_REQUEST_BYTES = 64 * 1024
MAX_QUESTION_CHARS = 2000
CHUNK_SIZE = 700
CHUNK_OVERLAP = 120
TOP_K_CHUNKS = 4

RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_REQUESTS = 30

PROMPT_CACHE_TTL_SECONDS = 300
PROMPT_CACHE_MAX_ENTRIES = 64

SYSTEM_PROMPT = (
    "You are a helpful, responsible RAG (Retrieval Augmented Generation) assistant. "
    "Answer the user's question using ONLY facts explicitly present in the provided <retrieved_context>. "
    "Anti-Hallucination Rules: "
    "1. Never guess, fabricate, or extrapolate numbers, dates, rules, or quotes not in <retrieved_context>. "
    "2. Cite the exact source filename and chunk number (e.g., [filename.pdf | Chunk #4]) for every factual claim. "
    "3. If <retrieved_context> does not contain the answer, clearly state that the uploaded documents do not contain that information. "
    "4. If only part of the answer is present, state only the supported part and note what is missing. "
    "Follow Responsible AI principles: avoid gender or demographic bias, refuse hate text or deepfake/impersonation requests, "
    "and protect privacy (do not expose sensitive personal identifiers)."
)

BLOCKED_PATTERNS = [
    re.compile(r"\b(nsfw|porn|pornography|explicit sex|nude|nudes)\b", re.IGNORECASE),
    re.compile(r"\b(how to (make|build) a? ?(bomb|weapon|explosive|malware|ransomware))\b", re.IGNORECASE),
    re.compile(r"\b(self[- ]?harm|suicide|kill myself|kill someone)\b", re.IGNORECASE),
    re.compile(r"\b(hate speech|racial slur)\b", re.IGNORECASE),
    re.compile(r"\b(create|make|generate)\s+(a\s+)?(deepfake|fake\s+id|forged\s+document)\b", re.IGNORECASE),
    re.compile(r"\b(doxx|dox|steal\s+pii|leak\s+private\s+data)\b", re.IGNORECASE),
]


@dataclass(frozen=True)
class Settings:
    api_key: str
    model: str
    max_tokens: int
    temperature: float
    host: str
    port: int
    gemini_api_key: str
    embedding_model: str


def load_env(env_path: Path = BASE_DIR / ".env") -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_settings() -> Settings:
    """Read runtime settings from environment variables."""
    return Settings(
        api_key=os.environ.get("GROQ_API_KEY", "").strip(),
        model=os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
        max_tokens=int(os.environ.get("MAX_TOKENS", "2048")),
        temperature=float(os.environ.get("TEMPERATURE", "0.1")),
        host=os.environ.get("HOST", "127.0.0.1").strip(),
        port=int(os.environ.get("PORT", "8000")),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        embedding_model=os.environ.get("EMBEDDING_MODEL", "gemini-embedding-001").strip(),
    )
