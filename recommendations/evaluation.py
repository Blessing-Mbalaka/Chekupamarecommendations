from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import combinations
from statistics import mean

from chatbot.models import ChatMessage
from ingestion.services.vector_store import retrieve_chunks
from learning.models import Course, Material
from recommendations.services.engine import _material_text, _tokenize, rank_materials


@dataclass(frozen=True)
class BenchmarkCase:
    course_code: str
    query: str
    graded_titles: dict[str, int]
    weak_topics: tuple[str, ...] = ()


@dataclass(frozen=True)
class PersonalizationCase:
    learner: str
    theme: str
    profile_text: str
    weak_topics: tuple[str, ...] = ()


PERSONALIZATION_CASES = (
    PersonalizationCase(
        "Learner A",
        "Feedback mechanisms",
        "I confuse balancing and reinforcing feedback loops and need worked examples",
        ("Feedback Loops",),
    ),
    PersonalizationCase(
        "Learner B",
        "Delays and consequences",
        "I struggle to understand delays and unintended consequences in systems",
        ("Delays and Unintended Consequences",),
    ),
    PersonalizationCase(
        "Learner C",
        "Healthcare complexity",
        "I need academic evidence about healthcare complexity and systems thinking",
    ),
    PersonalizationCase(
        "Learner D",
        "Introductory foundations",
        "I need a simple introductory overview of systems thinking concepts",
    ),
)


# Representative, de-identified prompts derived from recurring question themes in the
# local chat corpus. Relevance labels are explicit author judgements, not click feedback.
BENCHMARK_CASES = (
    BenchmarkCase(
        "SYS101",
        "Explain balancing and reinforcing feedback loops with examples",
        {"Feedback Loop": 3, "Systems Thinking": 2, "Orange Systems Thinking Starter Notes": 1},
        ("Feedback Loops",),
    ),
    BenchmarkCase(
        "SYS101",
        "How do delays create unintended consequences in a system",
        {
            "Systems Thinking": 3,
            "Thinking about complexity in health: A systematic review of the key systems thinking and complexity ideas in health": 2,
            "Orange Systems Thinking Starter Notes": 1,
        },
        ("Delays and Unintended Consequences",),
    ),
    BenchmarkCase(
        "SYS101",
        "What does the literature say about systems thinking in healthcare complexity",
        {
            "Thinking about complexity in health: A systematic review of the key systems thinking and complexity ideas in health": 3,
            "Systems Thinking": 2,
            "Orange Systems Thinking Starter Notes": 1,
        },
    ),
    BenchmarkCase(
        "SYS101",
        "Give me an introductory overview of systems thinking",
        {"Systems Thinking": 3, "Orange Systems Thinking Starter Notes": 3, "Why Systems Work So Well": 2},
    ),
    BenchmarkCase(
        "SYS101",
        "Why do systems work so well",
        {"Why Systems Work So Well": 3, "Systems Thinking": 1, "Orange Systems Thinking Starter Notes": 1},
    ),
    BenchmarkCase(
        "SYS101",
        "What is overprecision in thinking systems",
        {"Overprecision is a property of thinking systems.": 3},
    ),
    BenchmarkCase(
        "PHY101",
        "Recommend foundational internal physics notes",
        {"Internal Notes Pack": 3},
    ),
)


def _ranking_metrics(ranked_ids: list[int], relevance: dict[int, int], k: int) -> dict[str, float]:
    ranked = ranked_ids[:k]
    binary = [1 if relevance.get(item_id, 0) > 0 else 0 for item_id in ranked]
    total_relevant = sum(1 for grade in relevance.values() if grade > 0)
    precision = sum(binary) / k
    recall = sum(binary) / total_relevant if total_relevant else 0.0
    reciprocal_rank = next((1 / rank for rank, hit in enumerate(binary, start=1) if hit), 0.0)
    precisions = [sum(binary[:rank]) / rank for rank, hit in enumerate(binary, start=1) if hit]
    average_precision = sum(precisions) / min(total_relevant, k) if total_relevant else 0.0
    dcg = sum((2 ** relevance.get(item_id, 0) - 1) / math.log2(rank + 1) for rank, item_id in enumerate(ranked, start=1))
    ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(ideal, start=1))
    return {
        f"precision_at_{k}": precision,
        f"recall_at_{k}": recall,
        f"hit_rate_at_{k}": float(any(binary)),
        "mrr": reciprocal_rank,
        f"map_at_{k}": average_precision,
        f"ndcg_at_{k}": dcg / idcg if idcg else 0.0,
    }


def _bootstrap_ci(values: list[float], *, samples: int = 2000, seed: int = 20261108) -> list[float]:
    if not values:
        return [0.0, 0.0]
    rng = random.Random(seed)
    estimates = sorted(mean(rng.choice(values) for _ in values) for _ in range(samples))
    lower = estimates[int(0.025 * (samples - 1))]
    upper = estimates[int(0.975 * (samples - 1))]
    return [round(lower, 4), round(upper, 4)]


def _aggregate(rows: list[dict[str, float]]) -> dict[str, dict[str, float | list[float]]]:
    if not rows:
        return {}
    return {
        metric: {
            "mean": round(mean(row[metric] for row in rows), 4),
            "bootstrap_95_ci": _bootstrap_ci([row[metric] for row in rows]),
        }
        for metric in rows[0]
    }


def _intra_list_diversity(materials: list[Material]) -> float:
    if len(materials) < 2:
        return 0.0
    distances = []
    for left, right in combinations(materials, 2):
        left_tokens = _tokenize(_material_text(left))
        right_tokens = _tokenize(_material_text(right))
        similarity = len(left_tokens & right_tokens) / len(left_tokens | right_tokens) if left_tokens | right_tokens else 0.0
        distances.append(1 - similarity)
    return mean(distances)


def _personalization(lists: list[list[int]]) -> float:
    if len(lists) < 2:
        return 0.0
    distances = []
    for left, right in combinations(lists, 2):
        left_set, right_set = set(left), set(right)
        similarity = len(left_set & right_set) / len(left_set | right_set) if left_set | right_set else 0.0
        distances.append(1 - similarity)
    return mean(distances)


def _legacy_rank(materials: list[Material], case: BenchmarkCase, k: int) -> list[Material]:
    """Reproduce the pre-revision additive heuristic for a controlled comparison."""

    interest_tokens = _tokenize(case.query)
    weak_tokens = _tokenize(" ".join(case.weak_topics))
    scored = []
    for index, material in enumerate(materials):
        haystack = _material_text(material).lower()
        score = 3 * sum(token in haystack for token in interest_tokens)
        score += 5 * sum(token in haystack for token in weak_tokens)
        score += 1 if material.publication_year else 0
        score += 1.5 if material.source_type in {Material.SourceType.PAPER, Material.SourceType.VIDEO} else 0
        score += 0.5 if material.source_origin == Material.SourceOrigin.EXTERNAL else 0
        if score > 0:
            scored.append((score, -index, material))
    scored.sort(reverse=True, key=lambda item: (item[0], item[1]))
    return [material for _, _, material in scored[:k]] or materials[:k]


def _illustrative_personalization(*, limit: int = 3) -> dict:
    """Produce a de-identified thematic contrast without creating student records."""

    course = Course.objects.filter(code="SYS101").first()
    if not course:
        return {"course": "SYS101", "cutoff_k": limit, "cases": [], "pairwise_set_personalization": 0.0}
    materials = list(
        Material.objects.select_related("course", "topic").filter(course=course, is_validated=True)
    )
    outputs = []
    recommendation_lists = []
    for case in PERSONALIZATION_CASES:
        ranked = rank_materials(
            materials,
            profile_text=case.profile_text,
            weak_topics=case.weak_topics,
            limit=limit,
            use_semantic=False,
        )
        recommendation_lists.append([item.material.pk for item in ranked])
        outputs.append(
            {
                "learner": case.learner,
                "theme": case.theme,
                "profile_text": case.profile_text,
                "weak_topics": list(case.weak_topics),
                "recommendations": [
                    {
                        "rank": rank,
                        "title": item.material.title,
                        "material_themes": item.material.discovered_topics,
                        "evidence": list(item.reasons),
                    }
                    for rank, item in enumerate(ranked, start=1)
                ],
            }
        )
    return {
        "course": course.code,
        "cutoff_k": limit,
        "mode": "illustrative de-identified profiles with deterministic lexical ranking",
        "cases": outputs,
        "pairwise_set_personalization": round(_personalization(recommendation_lists), 4),
    }


def run_offline_benchmark(*, k: int = 5) -> dict:
    recommendation_rows = []
    legacy_rows = []
    retrieval_rows = []
    case_outputs = []
    recommendation_lists: list[list[int]] = []
    recommended_catalog: set[int] = set()
    candidate_catalog: set[int] = set()
    diversity_values = []
    scope_violations = 0
    returned_items = 0

    for case in BENCHMARK_CASES:
        course = Course.objects.filter(code=case.course_code).first()
        if not course:
            continue
        materials = list(
            Material.objects.select_related("course", "topic").filter(course=course, is_validated=True)
        )
        if not materials:
            continue
        relevance = {
            material.pk: case.graded_titles[material.title]
            for material in materials
            if material.title in case.graded_titles
        }
        if not relevance:
            continue
        candidate_catalog.update(material.pk for material in materials)

        ranked = rank_materials(
            materials,
            profile_text=case.query,
            weak_topics=case.weak_topics,
            limit=k,
            use_semantic=False,
        )
        recommended = [item.material for item in ranked]
        recommendation_ids = [material.pk for material in recommended]
        recommendation_lists.append(recommendation_ids)
        recommended_catalog.update(recommendation_ids)
        diversity_values.append(_intra_list_diversity(recommended))
        scope_violations += sum(material.course_id != course.pk for material in recommended)
        returned_items += len(recommended)
        recommendation_metric = _ranking_metrics(recommendation_ids, relevance, k)
        recommendation_rows.append(recommendation_metric)

        legacy_materials = _legacy_rank(materials, case, k)
        legacy_metric = _ranking_metrics([material.pk for material in legacy_materials], relevance, k)
        legacy_rows.append(legacy_metric)

        retrieved = retrieve_chunks(case.query, course=course, limit=30, use_semantic=False)
        retrieved_materials = []
        seen = set()
        for match in retrieved:
            material = match["material"]
            if material.pk in seen:
                continue
            seen.add(material.pk)
            retrieved_materials.append(material)
            if len(retrieved_materials) == k:
                break
        retrieval_ids = [material.pk for material in retrieved_materials]
        scope_violations += sum(material.course_id != course.pk for material in retrieved_materials)
        returned_items += len(retrieved_materials)
        retrieval_metric = _ranking_metrics(retrieval_ids, relevance, k)
        retrieval_rows.append(retrieval_metric)

        case_outputs.append(
            {
                "course": case.course_code,
                "query": case.query,
                "relevant_titles": case.graded_titles,
                "recommendations": [
                    {
                        "rank": index,
                        "title": item.material.title,
                        "rrf_score": item.score,
                        "evidence": list(item.reasons),
                        "grade": relevance.get(item.material.pk, 0),
                    }
                    for index, item in enumerate(ranked, start=1)
                ],
                "retrieved_materials": [
                    {"rank": index, "title": material.title, "grade": relevance.get(material.pk, 0)}
                    for index, material in enumerate(retrieved_materials, start=1)
                ],
                "recommendation_metrics": {key: round(value, 4) for key, value in recommendation_metric.items()},
                "legacy_recommendation_metrics": {key: round(value, 4) for key, value in legacy_metric.items()},
                "retrieval_metrics": {key: round(value, 4) for key, value in retrieval_metric.items()},
            }
        )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "protocol": {
            "benchmark_cases": len(case_outputs),
            "cutoff_k": k,
            "ranking_mode": "deterministic lexical fallback; production can add embedding rank",
            "judgements": "author-labelled graded relevance on a de-identified representative query set",
            "bootstrap_samples": 2000,
            "observed_student_query_count": ChatMessage.objects.filter(sender=ChatMessage.Sender.STUDENT).count(),
        },
        "recommendation": {
            "ranking_metrics": _aggregate(recommendation_rows),
            "intra_list_diversity": round(mean(diversity_values), 4) if diversity_values else 0.0,
            "catalog_coverage": round(len(recommended_catalog) / len(candidate_catalog), 4) if candidate_catalog else 0.0,
            "personalization": round(_personalization(recommendation_lists), 4),
        },
        "legacy_recommendation": {"ranking_metrics": _aggregate(legacy_rows)},
        "rag_retrieval": {"ranking_metrics": _aggregate(retrieval_rows)},
        "illustrative_personalization": _illustrative_personalization(limit=3),
        "safety": {
            "course_scope_violations": scope_violations,
            "evaluated_returned_items": returned_items,
            "course_scope_violation_rate": round(scope_violations / returned_items, 4) if returned_items else 0.0,
        },
        "cases": case_outputs,
    }
