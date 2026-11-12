"""Durable database queue. Run workers against PostgreSQL for concurrent claims."""
import logging
from django.db import connection, transaction
from django.utils import timezone
from django.conf import settings
from ingestion.models import IngestionJob
from institutions.tenancy import institution_context
from learning.models import Material
from .vector_store import index_material, material_source_text, EmbeddingUnavailable

logger = logging.getLogger(__name__)
ACTIVE = ["queued", "extracting", "chunking", "embedding"]


def enqueue_material(material, user):
    with transaction.atomic():
        Material.objects.select_for_update().get(pk=material.pk)
        existing = IngestionJob.objects.filter(material=material, status__in=ACTIVE).first()
        if existing:
            return existing
        return IngestionJob.objects.create(material=material, created_by=user, institution_id=material.institution_id)


def claim_job():
    with transaction.atomic():
        jobs = IngestionJob.all_institutions.filter(status="queued").order_by("created_at", "pk")
        if connection.features.has_select_for_update_skip_locked:
            jobs = jobs.select_for_update(skip_locked=True)
        job = jobs.first()
        if job is None:
            return None
        # Compare-and-set also prevents double claims in single-worker SQLite development.
        claimed = IngestionJob.all_institutions.filter(pk=job.pk, status="queued").update(status="extracting", updated_at=timezone.now())
        return job if claimed else None


def process_job(job):
    with institution_context(job.institution_id):
        def progress(stage):
            IngestionJob.objects.filter(pk=job.pk).update(status=stage, updated_at=timezone.now())
        try:
            material = Material.objects.get(pk=job.material_id)
            text = material_source_text(material, strict=True)
            if not text.strip():
                raise ValueError("No readable text found. Use a text-based PDF, DOCX, PPTX, TXT, MD, CSV, VTT or SRT. Scanned documents require OCR.")
            chunks = index_material(material, text=text, progress=progress, require_embeddings=getattr(settings, 'INGESTION_REQUIRE_EMBEDDINGS', True))
            if not chunks:
                raise ValueError("No usable chunks were created from this document.")
            IngestionJob.objects.filter(pk=job.pk).update(status="ready", chunk_count=len(chunks), error_message="", finished_at=timezone.now(), updated_at=timezone.now())
        except Exception as exc:
            logger.exception("Ingestion job %s failed", job.pk)
            error_message = str(exc) if isinstance(exc, EmbeddingUnavailable) else "Processing failed. Check the document format or ask an administrator to inspect the worker logs, then retry."
            IngestionJob.objects.filter(pk=job.pk).update(status="failed", error_message=error_message, finished_at=timezone.now(), updated_at=timezone.now())
