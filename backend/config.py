from dataclasses import dataclass
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_REQUEST_BYTES = 64 * 1024
MAX_QUESTION_CHARS = 2000
CHUNK_SIZE = 700
CHUNK_OVERLAP = 120
TOP_K_CHUNKS = 4

RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_REQUESTS = 30

SYSTEM_PROMPT = (
    "You are a helpful RAG (Retrieval Augmented Generation) assistant. "
    "Answer the user's question using ONLY the provided <retrieved_context> from their uploaded documents. "
    "Cite the source filename(s) in your answer. "
    "If the answer is not in the retrieved context, say clearly that the uploaded documents do not contain that information."
)


@dataclass(frozen=True)
class Settings:
    api_key: str
    model: str
    max_tokens: int
    temperature: float
    host: str
    port: int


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
        temperature=float(os.environ.get("TEMPERATURE", "0.2")),
        host=os.environ.get("HOST", "127.0.0.1").strip(),
        port=int(os.environ.get("PORT", "8000")),
    )
