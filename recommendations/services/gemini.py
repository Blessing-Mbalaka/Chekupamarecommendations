import json
import logging
import math
import os
import time
from urllib import error, request


GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_TEXT_MODEL = os.getenv("GEMINI_TEXT_MODEL", "gemini-3.6-flash")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-2")
GEMINI_API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_TEXT_TIMEOUT = float(os.getenv("GEMINI_TEXT_TIMEOUT_SECONDS", "12"))
GEMINI_EMBED_TIMEOUT = float(os.getenv("GEMINI_EMBED_TIMEOUT_SECONDS", "2"))
GEMINI_FAILURE_COOLDOWN = float(os.getenv("GEMINI_FAILURE_COOLDOWN_SECONDS", "60"))
LAST_GEMINI_FAILURE_AT = 0.0
LAST_GEMINI_EMBED_FAILURE_AT = 0.0
logger = logging.getLogger(__name__)


def _cooldown_active(*, embedding=False) -> bool:
    failed_at = LAST_GEMINI_EMBED_FAILURE_AT if embedding else LAST_GEMINI_FAILURE_AT
    return bool(failed_at and (time.time() - failed_at) < GEMINI_FAILURE_COOLDOWN)


def _mark_failure(*, embedding=False) -> None:
    global LAST_GEMINI_FAILURE_AT, LAST_GEMINI_EMBED_FAILURE_AT
    if embedding:
        LAST_GEMINI_EMBED_FAILURE_AT = time.time()
    else:
        LAST_GEMINI_FAILURE_AT = time.time()


def _mark_success(*, embedding=False) -> None:
    global LAST_GEMINI_FAILURE_AT, LAST_GEMINI_EMBED_FAILURE_AT
    if embedding:
        LAST_GEMINI_EMBED_FAILURE_AT = 0.0
    else:
        LAST_GEMINI_FAILURE_AT = 0.0


def _post_json(url: str, payload: dict, timeout_seconds: float):
    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY},
        method="POST",
    )
    with request.urlopen(req, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))


def is_configured() -> bool:
    return bool(GEMINI_API_KEY) and not _cooldown_active()


def is_embedding_configured() -> bool:
    return bool(GEMINI_API_KEY) and not _cooldown_active(embedding=True)


def generate_text(system_instruction: str, contents: list[str]) -> str:
    if not is_configured():
        return ""
    url = f"{GEMINI_API_ROOT}/{GEMINI_TEXT_MODEL}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": content} for content in contents]}],
    }
    try:
        data = _post_json(url, payload, GEMINI_TEXT_TIMEOUT)
    except (error.URLError, TimeoutError, ValueError) as exc:
        logger.warning("Gemini text failed: %s (HTTP %s), model=%s", type(exc).__name__, getattr(exc, "code", "n/a"), GEMINI_TEXT_MODEL)
        _mark_failure()
        return ""
    _mark_success()

    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", [])
    return " ".join(part.get("text", "") for part in parts).strip()


def embed_text(text: str):
    if not GEMINI_API_KEY or _cooldown_active(embedding=True) or not text.strip():
        return []
    url = f"{GEMINI_API_ROOT}/{GEMINI_EMBED_MODEL}:embedContent"
    payload = {
        "model": f"models/{GEMINI_EMBED_MODEL}",
        "content": {"parts": [{"text": text[:6000]}]},
    }
    try:
        data = _post_json(url, payload, GEMINI_EMBED_TIMEOUT)
    except (error.URLError, TimeoutError, ValueError) as exc:
        logger.warning("Gemini embedding failed: %s (HTTP %s), model=%s", type(exc).__name__, getattr(exc, "code", "n/a"), GEMINI_EMBED_MODEL)
        _mark_failure(embedding=True)
        return []
    _mark_success(embedding=True)

    return data.get("embedding", {}).get("values", [])


def embed_texts(texts: list[str], batch_size: int = 50) -> list[list[float]]:
    if not texts or not GEMINI_API_KEY or _cooldown_active(embedding=True):
        return []
    url = f"{GEMINI_API_ROOT}/{GEMINI_EMBED_MODEL}:batchEmbedContents"
    results: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        payload = {
            "requests": [
                {
                    "model": f"models/{GEMINI_EMBED_MODEL}",
                    "content": {"parts": [{"text": text[:6000]}]},
                }
                for text in batch
            ]
        }
        try:
            data = _post_json(url, payload, max(GEMINI_EMBED_TIMEOUT, 30))
        except (error.URLError, TimeoutError, ValueError):
            _mark_failure(embedding=True)
            return []
        embeddings = [item.get("values", []) for item in data.get("embeddings", [])]
        if len(embeddings) != len(batch) or not all(embeddings):
            _mark_failure(embedding=True)
            return []
        results.extend(embeddings)
    _mark_success(embedding=True)
    return results


def cosine_similarity(left, right) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return numerator / (left_norm * right_norm)
