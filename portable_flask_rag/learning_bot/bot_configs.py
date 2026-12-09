from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


@dataclass(frozen=True)
class BotSettings:
    """Single, auditable configuration object for retrieval, speed, APIs, and token budgets."""

    package_root: Path
    content_path: Path
    secret_key: str = "local-development-only"
    host: str = "127.0.0.1"
    port: int = 5000
    debug: bool = False
    provider: str = "extractive"
    embedding_provider: str = "auto"
    request_timeout_seconds: float = 20.0
    max_query_chars: int = 1200
    context_token_budget: int = 1800
    output_token_budget: int = 450
    top_k: int = 6
    bm25_weight: float = 0.35
    semantic_weight: float = 0.65
    mmr_lambda: float = 0.85
    min_semantic_score: float = 0.15
    cache_ttl_seconds: int = 300
    cache_max_items: int = 256
    local_embedding_dimensions: int = 384
    ollama_base_url: str = "http://127.0.0.1:11434/api"
    ollama_text_model: str = "ministral-3:3b"
    ollama_embed_model: str = "nomic-embed-text:latest"
    gemini_api_key: str = ""
    gemini_text_model: str = "gemini-2.5-flash"

    @classmethod
    def from_env(cls, package_root: Path | None = None) -> "BotSettings":
        package_root = (package_root or Path(__file__).resolve().parent.parent).resolve()
        _load_dotenv(package_root / ".env")
        return cls(
            package_root=package_root,
            content_path=package_root / "content" / "catalog.json.gz",
            secret_key=os.getenv("FLASK_SECRET_KEY", "local-development-only"),
            host=os.getenv("FLASK_HOST", "127.0.0.1"),
            port=int(os.getenv("FLASK_PORT", "5000")),
            debug=_truthy(os.getenv("FLASK_DEBUG", "false")),
            provider=os.getenv("BOT_PROVIDER", "extractive").lower(),
            embedding_provider=os.getenv("BOT_EMBEDDING_PROVIDER", "auto").lower(),
            request_timeout_seconds=float(os.getenv("BOT_REQUEST_TIMEOUT_SECONDS", "20")),
            max_query_chars=int(os.getenv("BOT_MAX_QUERY_CHARS", "1200")),
            context_token_budget=int(os.getenv("BOT_CONTEXT_TOKEN_BUDGET", "1800")),
            output_token_budget=int(os.getenv("BOT_OUTPUT_TOKEN_BUDGET", "450")),
            top_k=int(os.getenv("BOT_TOP_K", "6")),
            bm25_weight=float(os.getenv("BOT_BM25_WEIGHT", "0.35")),
            semantic_weight=float(os.getenv("BOT_SEMANTIC_WEIGHT", "0.65")),
            mmr_lambda=float(os.getenv("BOT_MMR_LAMBDA", "0.85")),
            min_semantic_score=float(os.getenv("BOT_MIN_SEMANTIC_SCORE", "0.15")),
            cache_ttl_seconds=int(os.getenv("BOT_CACHE_TTL_SECONDS", "300")),
            cache_max_items=int(os.getenv("BOT_CACHE_MAX_ITEMS", "256")),
            local_embedding_dimensions=int(os.getenv("BOT_LOCAL_EMBEDDING_DIMENSIONS", "384")),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/api").rstrip("/"),
            ollama_text_model=os.getenv("OLLAMA_TEXT_MODEL", "ministral-3:3b"),
            ollama_embed_model=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text:latest"),
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            gemini_text_model=os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash"),
        )

    def validate(self) -> None:
        if self.provider not in {"auto", "extractive", "ollama", "gemini"}:
            raise ValueError("BOT_PROVIDER must be auto, extractive, ollama, or gemini")
        if self.embedding_provider not in {"auto", "local", "ollama"}:
            raise ValueError("BOT_EMBEDDING_PROVIDER must be auto, local, or ollama")
        if not self.content_path.exists():
            raise FileNotFoundError(f"Packaged content index is missing: {self.content_path}")
        if self.top_k < 1 or self.max_query_chars < 1:
            raise ValueError("BOT_TOP_K and BOT_MAX_QUERY_CHARS must be positive")
        if self.context_token_budget < 100 or self.output_token_budget < 1:
            raise ValueError("Token budgets are too small")
        if abs((self.bm25_weight + self.semantic_weight) - 1.0) > 0.001:
            raise ValueError("BOT_BM25_WEIGHT and BOT_SEMANTIC_WEIGHT must sum to 1")
        if not 0 <= self.mmr_lambda <= 1:
            raise ValueError("BOT_MMR_LAMBDA must be between 0 and 1")

