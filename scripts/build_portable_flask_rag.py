from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "portable_flask_rag"
CONTENT_PATH = PACKAGE / "content" / "catalog.json.gz"
OUTPUT = ROOT / "outputs" / "packages" / "portable_learning_rag_flask.zip"
sys.path.insert(0, str(PACKAGE))

from learning_bot.bot_embedding import local_embedding  # noqa: E402


def safe_source_url(*values: str) -> str:
    for value in values:
        value = (value or "").strip()
        parsed = urlparse(value)
        if parsed.scheme in {"http", "https"}:
            return value
    return ""


def build_catalog() -> dict:
    database = sqlite3.connect(ROOT / "db.sqlite3")
    database.row_factory = sqlite3.Row
    modules = []
    materials = []
    chunks = []

    course_rows = database.execute(
        """
        SELECT c.id, c.code, c.title, c.description,
               COUNT(DISTINCT m.id) AS material_count,
               COUNT(ch.id) AS chunk_count
        FROM learning_course c
        JOIN learning_material m ON m.course_id = c.id AND m.is_validated = 1
        LEFT JOIN ingestion_contentchunk ch ON ch.material_id = m.id
        GROUP BY c.id, c.code, c.title, c.description
        ORDER BY c.code
        """
    ).fetchall()
    for course in course_rows:
        modules.append(dict(course))

    material_rows = database.execute(
        """
        SELECT m.id, m.course_id AS module_id, m.title, m.description, m.source_type,
               m.source_provider, m.external_url, m.original_source_url, m.source_preview_url,
               m.tags, m.doi, m.authors, m.semantic_text, t.title AS topic,
               COUNT(ch.id) AS indexed_chunk_count
        FROM learning_material m
        LEFT JOIN learning_topic t ON t.id = m.topic_id
        LEFT JOIN ingestion_contentchunk ch ON ch.material_id = m.id
        WHERE m.is_validated = 1
        GROUP BY m.id
        ORDER BY m.course_id, m.id
        """
    ).fetchall()
    for row in material_rows:
        item = dict(row)
        item["source_url"] = safe_source_url(
            item.pop("original_source_url"),
            item.pop("external_url"),
            item.pop("source_preview_url"),
        )
        materials.append(item)

    rows = database.execute(
        """
        SELECT ch.id, ch.material_id, ch.ordinal, ch.text, ch.embedding,
               ch.embedding_backend, ch.embedding_model, ch.page_number, ch.section_title,
               m.course_id AS module_id, m.title, m.description, m.source_type,
               m.source_provider, m.external_url, m.original_source_url, m.source_preview_url,
               m.tags, m.doi, m.authors, t.title AS topic
        FROM ingestion_contentchunk ch
        JOIN learning_material m ON m.id = ch.material_id AND m.is_validated = 1
        LEFT JOIN learning_topic t ON t.id = m.topic_id
        ORDER BY m.course_id, m.id, ch.ordinal
        """
    ).fetchall()
    for row in rows:
        item = dict(row)
        item["embedding"] = json.loads(item["embedding"] or "[]")
        item["local_embedding"] = local_embedding(item["text"], 384)
        item["derived_from_material_metadata"] = False
        item["source_url"] = safe_source_url(
            item.pop("original_source_url"),
            item.pop("external_url"),
            item.pop("source_preview_url"),
        )
        chunks.append(item)

    indexed_material_ids = {chunk["material_id"] for chunk in chunks}
    derived_count = 0
    for material in materials:
        if material["id"] in indexed_material_ids or not material["semantic_text"].strip():
            continue
        derived_count += 1
        chunks.append(
            {
                "id": -material["id"],
                "material_id": material["id"],
                "ordinal": 0,
                "text": material["semantic_text"].strip(),
                "embedding": [],
                "embedding_backend": "local-derived",
                "embedding_model": "feature-hashing-384",
                "page_number": None,
                "section_title": "Validated material metadata",
                "module_id": material["module_id"],
                "title": material["title"],
                "description": material["description"],
                "source_type": material["source_type"],
                "source_provider": material["source_provider"],
                "tags": material["tags"],
                "doi": material["doi"],
                "authors": material["authors"],
                "topic": material["topic"],
                "source_url": material["source_url"],
                "local_embedding": local_embedding(material["semantic_text"], 384),
                "derived_from_material_metadata": True,
            }
        )
    for material in materials:
        material.pop("semantic_text", None)
    database.close()

    original_chunks = [chunk for chunk in chunks if not chunk["derived_from_material_metadata"]]
    backends = sorted({chunk["embedding_backend"] for chunk in original_chunks})
    models = sorted({chunk["embedding_model"] for chunk in original_chunks})
    return {
        "metadata": {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "privacy_scope": "validated module/material/chunk content only; no users or chat history",
            "material_count": len(materials),
            "chunk_count": len(chunks),
            "original_chunk_count": len(original_chunks),
            "metadata_derived_chunk_count": derived_count,
            "source_embedding_backend": ", ".join(backends),
            "source_embedding_model": ", ".join(models),
            "local_embedding_dimensions": 384,
        },
        "modules": modules,
        "materials": materials,
        "chunks": chunks,
    }


def write_catalog(catalog: dict) -> None:
    CONTENT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(CONTENT_PATH, "wt", encoding="utf-8", compresslevel=9) as stream:
        json.dump(catalog, stream, ensure_ascii=False, separators=(",", ":"))


def write_manifest() -> None:
    digest = hashlib.sha256(CONTENT_PATH.read_bytes()).hexdigest()
    manifest = {
        "artifact": "Portable Learning RAG Flask App",
        "catalog_file": "content/catalog.json.gz",
        "catalog_sha256": digest,
        "excluded": ["user accounts", "student profiles", "chat history", "API keys", "Django database"],
    }
    (PACKAGE / "PACKAGE_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def write_zip() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT.exists():
        OUTPUT.unlink()
    with zipfile.ZipFile(OUTPUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.name == ".env":
                continue
            archive.write(path, Path("portable_learning_rag_flask") / path.relative_to(PACKAGE))


def main() -> None:
    catalog = build_catalog()
    write_catalog(catalog)
    write_manifest()
    write_zip()
    print(
        json.dumps(
            {
                "output": str(OUTPUT),
                "zip_bytes": OUTPUT.stat().st_size,
                "modules": len(catalog["modules"]),
                "materials": catalog["metadata"]["material_count"],
                "chunks": catalog["metadata"]["chunk_count"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

