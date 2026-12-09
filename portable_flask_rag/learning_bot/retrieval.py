from __future__ import annotations

import gzip
import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass

from .bot_configs import BotSettings
from .bot_embedding import EmbeddingService, cosine_similarity, tokens
from .bot_speed import RequestMetrics, TTLCache


@dataclass(frozen=True)
class SearchResult:
    chunk_id: int
    material_id: int
    module_id: int
    title: str
    text: str
    source_url: str
    source_type: str
    topic: str
    page_number: int | None
    section_title: str
    score: float
    bm25_score: float
    semantic_score: float
    embedding: list[float]

    def public_dict(self, rank: int) -> dict:
        return {
            "rank": rank,
            "chunk_id": self.chunk_id,
            "material_id": self.material_id,
            "module_id": self.module_id,
            "title": self.title,
            "excerpt": self.text,
            "source_url": self.source_url,
            "source_type": self.source_type,
            "topic": self.topic,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "score": round(self.score, 4),
            "bm25_score": round(self.bm25_score, 4),
            "semantic_score": round(self.semantic_score, 4),
        }


class RetrievalIndex:
    """In-memory, module-scoped hybrid index loaded once when Flask starts."""

    def __init__(self, *, settings: BotSettings, embeddings: EmbeddingService):
        self.settings = settings
        self.embeddings = embeddings
        with gzip.open(settings.content_path, "rt", encoding="utf-8") as stream:
            self.catalog = json.load(stream)
        self.modules = self.catalog["modules"]
        self.module_by_id = {int(module["id"]): module for module in self.modules}
        self.chunks_by_module: dict[int, list[dict]] = {}
        for chunk in self.catalog["chunks"]:
            chunk["tokens"] = tokens(chunk["text"])
            self.chunks_by_module.setdefault(int(chunk["module_id"]), []).append(chunk)
        self.cache: TTLCache[list[SearchResult]] = TTLCache(
            max_items=settings.cache_max_items,
            ttl_seconds=settings.cache_ttl_seconds,
        )

    def module_list(self) -> list[dict]:
        return [
            {
                "id": module["id"],
                "code": module["code"],
                "title": module["title"],
                "material_count": module["material_count"],
                "chunk_count": module["chunk_count"],
            }
            for module in self.modules
        ]

    @staticmethod
    def _bm25(texts: list[list[str]], query_tokens: list[str]) -> list[float]:
        if not texts or not query_tokens:
            return [0.0] * len(texts)
        documents = [Counter(text) for text in texts]
        lengths = [sum(document.values()) for document in documents]
        average_length = sum(lengths) / max(1, len(lengths))
        document_frequency = Counter(
            token for token in set(query_tokens) for document in documents if token in document
        )
        scores: list[float] = []
        k1, b = 1.5, 0.75
        for document, length in zip(documents, lengths):
            score = 0.0
            for token in query_tokens:
                frequency = document[token]
                if not frequency:
                    continue
                frequency_docs = document_frequency[token]
                inverse_frequency = math.log(
                    1 + (len(documents) - frequency_docs + 0.5) / (frequency_docs + 0.5)
                )
                denominator = frequency + k1 * (1 - b + b * length / max(1.0, average_length))
                score += inverse_frequency * (frequency * (k1 + 1) / denominator)
            scores.append(score)
        return scores

    def search(
        self,
        query: str,
        module_id: int,
        *,
        limit: int | None = None,
        metrics: RequestMetrics | None = None,
    ) -> list[SearchResult]:
        if module_id not in self.module_by_id:
            raise ValueError("Unknown module")
        limit = max(1, min(limit or self.settings.top_k, 20))
        cache_key = hashlib.sha256(
            f"{module_id}|{limit}|{query.strip().lower()}|{self.settings.embedding_provider}".encode("utf-8")
        ).hexdigest()
        cached = self.cache.get(cache_key)
        if cached is not None:
            if metrics:
                metrics.cache_hit = True
            return cached

        corpus = self.chunks_by_module.get(module_id, [])
        query_tokens = tokens(query)
        bm25_raw = self._bm25([chunk["tokens"] for chunk in corpus], query_tokens)
        query_embedding = self.embeddings.embed_query(query)
        embedding_field = "embedding" if query_embedding.provider == "ollama" else "local_embedding"
        semantic_raw = [
            max(0.0, cosine_similarity(query_embedding.vector, chunk.get(embedding_field, [])))
            for chunk in corpus
        ]
        max_bm25 = max(bm25_raw, default=0.0)
        max_semantic = max(semantic_raw, default=0.0)
        candidates: list[SearchResult] = []
        for chunk, lexical, semantic in zip(corpus, bm25_raw, semantic_raw):
            lexical_normalized = lexical / max_bm25 if max_bm25 else 0.0
            semantic_normalized = semantic / max_semantic if max_semantic else 0.0
            if max_bm25 and max_semantic:
                score = (
                    self.settings.bm25_weight * lexical_normalized
                    + self.settings.semantic_weight * semantic_normalized
                )
            else:
                score = semantic_normalized or lexical_normalized
            if lexical > 0 or semantic >= self.settings.min_semantic_score:
                candidates.append(
                    SearchResult(
                        chunk_id=chunk["id"],
                        material_id=chunk["material_id"],
                        module_id=chunk["module_id"],
                        title=chunk["title"],
                        text=chunk["text"],
                        source_url=chunk.get("source_url", ""),
                        source_type=chunk.get("source_type", ""),
                        topic=chunk.get("topic", ""),
                        page_number=chunk.get("page_number"),
                        section_title=chunk.get("section_title", ""),
                        score=score,
                        bm25_score=lexical,
                        semantic_score=semantic,
                        embedding=chunk.get(embedding_field, []),
                    )
                )
        candidates.sort(key=lambda item: (item.score, item.semantic_score, item.bm25_score), reverse=True)

        selected: list[SearchResult] = []
        per_material: Counter[int] = Counter()
        remaining = candidates[: max(40, limit * 5)]
        while remaining and len(selected) < limit:
            def mmr(candidate: SearchResult) -> tuple[float, float, int]:
                redundancy = max(
                    (cosine_similarity(candidate.embedding, chosen.embedding) for chosen in selected),
                    default=0.0,
                )
                value = (
                    self.settings.mmr_lambda * candidate.score
                    - (1 - self.settings.mmr_lambda) * max(0.0, redundancy)
                )
                if per_material[candidate.material_id] >= 2:
                    value -= 1.0
                return value, candidate.score, -candidate.chunk_id

            winner = max(remaining, key=mmr)
            remaining.remove(winner)
            if per_material[winner.material_id] >= 2:
                continue
            selected.append(winner)
            per_material[winner.material_id] += 1

        self.cache.set(cache_key, selected)
        return selected

    def diagnostics(self) -> dict:
        return {
            "modules": len(self.modules),
            "materials": self.catalog["metadata"]["material_count"],
            "chunks": self.catalog["metadata"]["chunk_count"],
            "original_chunks": self.catalog["metadata"].get("original_chunk_count"),
            "metadata_derived_chunks": self.catalog["metadata"].get("metadata_derived_chunk_count"),
            "source_embedding_backend": self.catalog["metadata"]["source_embedding_backend"],
            "source_embedding_model": self.catalog["metadata"]["source_embedding_model"],
            "local_embedding_dimensions": self.catalog["metadata"]["local_embedding_dimensions"],
            "retrieval_cache_items": len(self.cache),
            "embedding_cache_items": len(self.embeddings.cache),
        }

