from __future__ import annotations

import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Generic, TypeVar


T = TypeVar("T")


class TTLCache(Generic[T]):
    """Small thread-safe TTL/LRU cache to avoid repeating embeddings and retrieval."""

    def __init__(self, max_items: int = 256, ttl_seconds: int = 300):
        self.max_items = max_items
        self.ttl_seconds = ttl_seconds
        self._values: OrderedDict[str, tuple[float, T]] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, key: str) -> T | None:
        now = time.monotonic()
        with self._lock:
            item = self._values.pop(key, None)
            if item is None:
                return None
            created_at, value = item
            if now - created_at > self.ttl_seconds:
                return None
            self._values[key] = item
            return value

    def set(self, key: str, value: T) -> None:
        with self._lock:
            self._values.pop(key, None)
            self._values[key] = (time.monotonic(), value)
            while len(self._values) > self.max_items:
                self._values.popitem(last=False)

    def __len__(self) -> int:
        return len(self._values)


def estimate_tokens(text: str) -> int:
    """Transparent approximation used only for context budgeting, not billing."""

    return max(1, (len(text) + 3) // 4) if text else 0


def fit_context(blocks: list[str], token_budget: int) -> tuple[list[str], int]:
    selected: list[str] = []
    used = 0
    for block in blocks:
        cost = estimate_tokens(block)
        if used + cost <= token_budget:
            selected.append(block)
            used += cost
            continue
        remaining_chars = max(0, (token_budget - used) * 4)
        if remaining_chars > 120:
            selected.append(block[:remaining_chars].rsplit(" ", 1)[0] + " …")
            used = token_budget
        break
    return selected, used


@dataclass
class RequestMetrics:
    stages_ms: dict[str, float] = field(default_factory=dict)
    cache_hit: bool = False

    @contextmanager
    def stage(self, name: str):
        started = time.perf_counter()
        try:
            yield
        finally:
            self.stages_ms[name] = round((time.perf_counter() - started) * 1000, 2)

    @property
    def total_ms(self) -> float:
        return round(sum(self.stages_ms.values()), 2)

