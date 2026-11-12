from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from learning.models import AssessmentAttempt, Material
from recommendations.models import Recommendation

from .llm import cosine_similarity, embed_text


TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
RRF_K = 60
DEFAULT_DIVERSITY_LAMBDA = 0.85


@dataclass(frozen=True)
class RankedMaterial:
    """A recommendation with an auditable score and the signals that produced it."""

    material: Material
    score: float
    reasons: tuple[str, ...]


def _tokens(text: str) -> list[str]:
    return [token for token in TOKEN_PATTERN.findall((text or "").lower()) if len(token) > 2]


def _tokenize(text: str) -> set[str]:
    return set(_tokens(text))


def _material_text(material: Material) -> str:
    return " ".join(
        filter(
            None,
            [
                material.title,
                material.description,
                material.tags,
                material.youtube_title,
                material.source_provider,
                material.source_citation,
                material.source_preview_url,
                material.topic.title if material.topic else "",
                material.course.title,
            ],
        )
    )


def _bm25_scores(texts: list[str], query: str, *, k1: float = 1.5, b: float = 0.75) -> list[float]:
    """Robertson-Zaragoza BM25 over the candidate material corpus."""

    query_tokens = _tokens(query)
    if not texts or not query_tokens:
        return [0.0] * len(texts)
    documents = [Counter(_tokens(text)) for text in texts]
    lengths = [sum(document.values()) for document in documents]
    average_length = sum(lengths) / max(1, len(lengths))
    document_frequency = Counter(
        token for token in set(query_tokens) for document in documents if token in document
    )
    scores: list[float] = []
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


def _get_material_embedding(material: Material, *, allow_generation: bool = True):
    if material.embedding:
        return material.embedding, material.source_provider or "cached"
    if not allow_generation:
        return [], "skipped"
    source_text = material.semantic_text or _material_text(material)
    embedding, backend = embed_text(source_text)
    if embedding:
        material.semantic_text = source_text
        material.embedding = embedding
        material.save(update_fields=["semantic_text", "embedding"])
    return embedding, backend


def _positive_rank_map(scores: list[float]) -> dict[int, int]:
    ranked = sorted(
        ((score, index) for index, score in enumerate(scores) if score > 0),
        key=lambda item: (item[0], -item[1]),
        reverse=True,
    )
    return {index: rank for rank, (_, index) in enumerate(ranked, start=1)}


def _pairwise_similarity(
    left_index: int,
    right_index: int,
    *,
    texts: list[str],
    embeddings: list[list[float]],
) -> float:
    left_embedding = embeddings[left_index]
    right_embedding = embeddings[right_index]
    if left_embedding and right_embedding and len(left_embedding) == len(right_embedding):
        return max(0.0, cosine_similarity(left_embedding, right_embedding))
    left_tokens = _tokenize(texts[left_index])
    right_tokens = _tokenize(texts[right_index])
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def rank_materials(
    materials,
    *,
    profile_text: str = "",
    weak_topics: list[str] | tuple[str, ...] = (),
    limit: int = 5,
    use_semantic: bool = True,
    generate_missing_embeddings: bool = True,
    diversity_lambda: float = DEFAULT_DIVERSITY_LAMBDA,
) -> list[RankedMaterial]:
    """Rank materials with BM25/semantic/weak-topic RRF and MMR diversification."""

    material_list = list(materials)
    if not material_list or limit <= 0:
        return []

    texts = [_material_text(material) for material in material_list]
    lexical_scores = _bm25_scores(texts, profile_text)
    weakness_scores = _bm25_scores(texts, " ".join(weak_topics))

    query_embedding, _ = embed_text(profile_text) if profile_text and use_semantic else ([], "fallback")
    embeddings: list[list[float]] = []
    semantic_scores: list[float] = []
    for material in material_list:
        material_embedding, _ = (
            _get_material_embedding(material, allow_generation=generate_missing_embeddings)
            if query_embedding
            else ([], "fallback")
        )
        embeddings.append(material_embedding)
        semantic_scores.append(
            max(0.0, cosine_similarity(query_embedding, material_embedding))
            if query_embedding and material_embedding
            else 0.0
        )

    signal_ranks = {
        "profile or query BM25": _positive_rank_map(lexical_scores),
        "embedding cosine similarity": _positive_rank_map(semantic_scores),
        "assessed weak-topic BM25": _positive_rank_map(weakness_scores),
    }
    fused: dict[int, float] = {}
    evidence: dict[int, list[str]] = {}
    for signal_name, ranks in signal_ranks.items():
        for index, rank in ranks.items():
            fused[index] = fused.get(index, 0.0) + 1.0 / (RRF_K + rank)
            evidence.setdefault(index, []).append(f"{signal_name} rank {rank}")

    if not fused:
        return [
            RankedMaterial(material=material, score=0.0, reasons=("validated catalog fallback",))
            for material in material_list[:limit]
        ]

    maximum_fused = max(fused.values())
    relevance = {index: value / maximum_fused for index, value in fused.items()}
    remaining = set(fused)
    selected: list[int] = []
    diversity_lambda = min(1.0, max(0.0, diversity_lambda))
    while remaining and len(selected) < limit:
        def mmr_score(index: int) -> tuple[float, float, int]:
            redundancy = max(
                (
                    _pairwise_similarity(index, chosen, texts=texts, embeddings=embeddings)
                    for chosen in selected
                ),
                default=0.0,
            )
            score = diversity_lambda * relevance[index] - (1 - diversity_lambda) * redundancy
            return score, relevance[index], -index

        winner = max(remaining, key=mmr_score)
        selected.append(winner)
        remaining.remove(winner)

    return [
        RankedMaterial(
            material=material_list[index],
            score=round(fused[index], 6),
            reasons=tuple(evidence[index]),
        )
        for index in selected
    ]


def _student_profile_and_weak_topics(student, query_text: str = "") -> tuple[str, list[str]]:
    profile = getattr(student, "student_profile", None)
    profile_text = " ".join(
        filter(
            None,
            [
                getattr(profile, "challenges", ""),
                getattr(profile, "goals", ""),
                getattr(profile, "identifiers", ""),
                query_text,
            ],
        )
    )
    weak_topics: list[str] = []
    attempts = (
        AssessmentAttempt.objects.filter(student=student)
        .select_related("assessment__course")
        .prefetch_related("answers__question__topic")
        .order_by("-submitted_at")[:5]
    )
    for attempt in attempts:
        for answer in attempt.answers.all():
            if not answer.is_correct and answer.question.topic:
                weak_topics.append(answer.question.topic.title)
    return profile_text, weak_topics


def recommendation_details_for_student(
    student,
    course=None,
    query_text="",
    limit=5,
    *,
    use_semantic=True,
    generate_missing_embeddings=True,
) -> list[RankedMaterial]:
    from institutions.tenancy import allowed_course_ids

    materials = Material.objects.select_related("course", "topic").filter(
        is_validated=True,
        course_id__in=allowed_course_ids(student),
    )
    if course is not None:
        materials = materials.filter(course=course)
    profile_text, weak_topics = _student_profile_and_weak_topics(student, query_text)
    return rank_materials(
        materials,
        profile_text=profile_text,
        weak_topics=weak_topics,
        limit=limit,
        use_semantic=use_semantic,
        generate_missing_embeddings=generate_missing_embeddings,
    )


def recommend_for_student(
    student,
    course=None,
    query_text="",
    limit=5,
    *,
    use_semantic=True,
    generate_missing_embeddings=True,
):
    return [
        ranked.material
        for ranked in recommendation_details_for_student(
            student,
            course=course,
            query_text=query_text,
            limit=limit,
            use_semantic=use_semantic,
            generate_missing_embeddings=generate_missing_embeddings,
        )
    ]


def store_recommendations(student, materials, related_message=None):
    recommendations = []
    for index, material in enumerate(materials, start=1):
        recommendation = Recommendation.objects.create(
            student=student,
            material=material,
            reason="Retrieved from the selected module as evidence for the current question.",
            score=Decimal(max(1, len(materials) - index + 1)),
            related_message_id=getattr(related_message, "id", None),
        )
        recommendations.append(recommendation)
    return recommendations
