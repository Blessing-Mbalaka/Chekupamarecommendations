from concurrent.futures import ThreadPoolExecutor
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature, override_settings
from accounts.models import User
from learning.models import Course, Material
from ingestion.services.jobs import enqueue_material, claim_job, process_job
from ingestion.models import IngestionJob
from ingestion.models import ContentChunk
from ingestion.services.vector_store import retrieve_chunks, invalidate_retrieval_cache
from institutions.tenancy import institution_context
from django.core.management import call_command
from django.db import OperationalError
from django.test import SimpleTestCase
from unittest.mock import patch
from io import StringIO


class ConcurrentQueueTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update_skip_locked")
    def test_parallel_workers_claim_each_job_once(self):
        user = User.objects.create_user(username="worker-test", role="lecturer")
        course = Course.objects.create(code="QUEUE101", title="Queue testing")
        for number in range(12):
            material = Material.objects.create(course=course, title=f"Material {number}", uploaded_by=user)
            enqueue_material(material, user)

        def claim(_):
            try:
                job = claim_job()
                return job.pk if job else None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as workers:
            claimed = list(workers.map(claim, range(16)))
        claimed = [pk for pk in claimed if pk is not None]
        self.assertEqual(len(claimed), 12)
        self.assertEqual(len(set(claimed)), 12)
        self.assertEqual(IngestionJob.objects.filter(status="extracting").count(), 12)


class WorkerCacheInvalidationTests(TestCase):
    @override_settings(INGESTION_REQUIRE_EMBEDDINGS=True)
    @patch('ingestion.services.vector_store.embed_text', return_value=([], 'fallback'))
    def test_missing_embeddings_fail_job_and_preserve_existing_chunks(self, embed):
        user = User.objects.create_user(username='embedding-student', email='embedding@example.invalid')
        course = Course.objects.create(code='EMBED101', title='Feedback systems')
        material = Material.objects.create(course=course, title='Notes', semantic_text='Feedback regulates the reservoir. ' * 20)
        old_chunk = ContentChunk.objects.create(material=material, ordinal=0, text='Existing indexed content')
        job = enqueue_material(material, user)
        process_job(claim_job())
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertIn('Embedding service unavailable', job.error_message)
        self.assertTrue(ContentChunk.objects.filter(pk=old_chunk.pk).exists())

    def test_worker_invalidates_already_warm_student_corpus(self):
        user = User.objects.create_user(username='cache-student', email='cache@example.invalid')
        course = Course.objects.create(code='CACHE101', title='Groundwater systems')
        course.students.add(user)
        material = Material.objects.create(course=course, title='Aquifer notes', is_validated=True)
        ContentChunk.objects.create(material=material, ordinal=0, text='Oldorbital describes the original model.')
        with institution_context(user.institution_id, user):
            self.assertTrue(retrieve_chunks('oldorbital', course=course, use_semantic=False))
        with institution_context(user.institution_id):
            ContentChunk.objects.filter(material=material).delete()
            ContentChunk.objects.create(material=material, ordinal=0, text='Newaquifer describes the freshly ingested model.')
            invalidate_retrieval_cache(course.pk)
        with institution_context(user.institution_id, user):
            matches = retrieve_chunks('newaquifer', course=course, use_semantic=False)
            self.assertTrue(matches)
            self.assertIn('Newaquifer', matches[0]['text'])


class WorkerDatabaseRecoveryTests(SimpleTestCase):
    @patch('ingestion.management.commands.run_ingestion_worker.time.sleep')
    @patch('ingestion.management.commands.run_ingestion_worker.connections.close_all')
    @patch('ingestion.management.commands.run_ingestion_worker.claim_job', side_effect=[OperationalError('database restarted'), KeyboardInterrupt])
    @patch('ingestion.management.commands.run_ingestion_worker.connection')
    def test_continuous_worker_retries_after_database_outage(self, connection, claim, close, sleep):
        connection.vendor = 'postgresql'
        errors = StringIO()
        call_command('run_ingestion_worker', stderr=errors, stdout=StringIO())
        self.assertEqual(claim.call_count, 2)
        close.assert_called_once()
        self.assertIn('Database unavailable', errors.getvalue())
