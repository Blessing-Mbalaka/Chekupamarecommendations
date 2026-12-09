from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request

from .bot_speed import RequestMetrics


web = Blueprint("web", __name__)


def _services():
    return (
        current_app.extensions["bot_settings"],
        current_app.extensions["bot_index"],
        current_app.extensions["bot_generator"],
    )


def _request_payload():
    settings, index, _ = _services()
    payload = request.get_json(silent=True) or {}
    query = str(payload.get("query", "")).strip()
    if not query:
        raise ValueError("Enter a question")
    if len(query) > settings.max_query_chars:
        raise ValueError(f"Question exceeds {settings.max_query_chars} characters")
    try:
        module_id = int(payload.get("module_id"))
    except (TypeError, ValueError):
        raise ValueError("Select a module") from None
    if module_id not in index.module_by_id:
        raise ValueError("Unknown module")
    return query, module_id


@web.get("/")
def home():
    _, index, _ = _services()
    return render_template("index.html", modules=index.module_list())


@web.get("/api/modules")
def modules():
    _, index, _ = _services()
    return jsonify({"modules": index.module_list()})


@web.get("/api/health")
def health():
    settings, index, _ = _services()
    return jsonify(
        {
            "status": "ok",
            "answer_provider": settings.provider,
            "embedding_provider": settings.embedding_provider,
            **index.diagnostics(),
        }
    )


@web.post("/api/search")
def search():
    try:
        query, module_id = _request_payload()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    _, index, _ = _services()
    metrics = RequestMetrics()
    with metrics.stage("retrieval"):
        results = index.search(query, module_id, metrics=metrics)
    return jsonify(
        {
            "query": query,
            "module": index.module_by_id[module_id],
            "results": [item.public_dict(rank) for rank, item in enumerate(results, start=1)],
            "diagnostics": {
                "latency_ms": metrics.total_ms,
                "cache_hit": metrics.cache_hit,
                **index.diagnostics(),
            },
        }
    )


@web.post("/api/chat")
def chat():
    try:
        query, module_id = _request_payload()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    _, index, generator = _services()
    metrics = RequestMetrics()
    with metrics.stage("retrieval"):
        results = index.search(query, module_id, metrics=metrics)
    with metrics.stage("generation"):
        answer = generator.answer(query, results)
    return jsonify(
        {
            "query": query,
            "module": index.module_by_id[module_id],
            "answer": answer,
            "sources": [item.public_dict(rank) for rank, item in enumerate(results, start=1)],
            "diagnostics": {
                "latency_ms": metrics.total_ms,
                "stages_ms": metrics.stages_ms,
                "cache_hit": metrics.cache_hit,
                **index.diagnostics(),
            },
        }
    )

