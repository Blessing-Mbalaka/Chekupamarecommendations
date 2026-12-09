from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from urllib import error, request

from .bot_configs import BotSettings
from .bot_speed import TTLCache


TOKEN_PATTERN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list[str]:
    return [token for token in TOKEN_PATTERN.findall((text or "").lower()) if len(token) > 2]


def _normalise(vector: list[float]) -> list[float]:
    magnitude = math.sqrt(sum(value * value for value in vector))
    return [value / magnitude for value in vector] if magnitude else vector


def local_embedding(text: str, dimensions: int = 384) -> list[float]:
    """Deterministic feature-hashing vector requiring no model download or API key."""

    words = tokens(text)
    features = words + [f"{left}_{right}" for left, right in zip(words, words[1:])]
    vector = [0.0] * dimensions
    for feature in features:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        number = int.from_bytes(digest, "big")
        index = number % dimensions
        sign = 1.0 if (number >> 8) & 1 else -1.0
        vector[index] += sign
    return _normalise(vector)


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right))


@dataclass(frozen=True)
class EmbeddingResult:
    vector: list[float]
    provider: str


class EmbeddingService:
    def __init__(self, settings: BotSettings):
        self.settings = settings
        self.cache: TTLCache[EmbeddingResult] = TTLCache(
            max_items=settings.cache_max_items,
            ttl_seconds=settings.cache_ttl_seconds,
        )

    def _ollama_embedding(self, text: str) -> list[float]:
        url = f"{self.settings.ollama_base_url}/embeddings"
        payload = json.dumps(
            {"model": self.settings.ollama_embed_model, "prompt": text[:8000]}
        ).encode("utf-8")
        call = request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with request.urlopen(call, timeout=min(3.0, self.settings.request_timeout_seconds)) as response:
                return json.loads(response.read().decode("utf-8")).get("embedding", [])
        except (error.URLError, TimeoutError, ValueError, OSError):
            return []

    def embed_query(self, text: str) -> EmbeddingResult:
        key = hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        provider = self.settings.embedding_provider
        vector: list[float] = []
        if provider in {"auto", "ollama"}:
            vector = self._ollama_embedding(text)
            if vector:
                result = EmbeddingResult(vector=vector, provider="ollama")
                self.cache.set(key, result)
                return result
        result = EmbeddingResult(
            vector=local_embedding(text, self.settings.local_embedding_dimensions),
            provider="local",
        )
        self.cache.set(key, result)
        return result

