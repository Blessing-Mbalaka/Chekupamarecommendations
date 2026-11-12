"""Live HTTP proof: upload -> Azurite -> worker -> RAG -> embedded PDF."""
import hashlib
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.files.storage import FileSystemStorage, storages
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from chatbot.models import ChatMessage
from ingestion.models import ContentChunk, IngestionJob
from institutions.blob_storage import PrivateMaterialAzureStorage
from institutions.models import Institution
from institutions.tenancy import institution_context
from learning.models import Course, Material
from .seed_load_test import PASSWORD, require_local_database
from .test_local_concurrency import upload_document


class Command(BaseCommand):
    help = 'Exercise private Azurite PDF upload, worker ingestion, permission checks and a real streamed chat response.'

    def add_arguments(self, parser):
        parser.add_argument('--url', default='http://127.0.0.1:8001')

    def handle(self, *args, **options):
        require_local_database()
        base = options['url'].rstrip('/')
        storage = storages['default']
        if urlparse(base).hostname not in {'127.0.0.1', 'localhost'} or not isinstance(storage, PrivateMaterialAzureStorage) or urlparse(storage.service_client.url).hostname != '127.0.0.1':
            raise CommandError('This verification is restricted to the local app, PostgreSQL and Azurite.')
        institution = Institution.objects.get(slug='loadtest')
        with institution_context(institution):
            lecturer = User.objects.get(username='load_lecturer_01')
            student = User.objects.get(username='load_student_01')
            other_student = User.objects.get(username='load_student_02')
            course, _ = Course.objects.get_or_create(code='AZBLOB101', defaults={'title': 'Azurite reservoir systems'})
            course.lecturers.add(lecturer)
            course.students.add(student)
        clients = []

        def login(user):
            session = requests.Session()
            session.trust_env = False
            session.get(base + '/login/', timeout=15).raise_for_status()
            response = session.post(base + '/login/', data={'username': user.username, 'password': PASSWORD, 'institution_code': 'loadtest', 'csrfmiddlewaretoken': session.cookies['csrftoken']}, headers={'Referer': base + '/login/'}, timeout=15, allow_redirects=False)
            if response.status_code != 302 or not session.cookies.get('sessionid'):
                raise CommandError(f'Unable to sign in as {user.username}.')
            clients.append(session)
            return session

        instructor = login(lecturer)
        learner = login(student)
        outsider = login(other_student)
        anonymous_client = requests.Session()
        anonymous_client.trust_env = False
        clients.append(anonymous_client)
        run = uuid.uuid4().hex[:8]
        title = f'Azurite PDF proof {run}'
        text = (
            'RESERVOIR CONTROL\n\n'
            'The Azurite classroom reservoir has a target water level of 240 litres. '
            'Negative feedback stabilizes this system. A sensor measures the water level. '
            'When the water level falls below 240 litres, the controller opens the inlet valve. '
            'When the water level exceeds 240 litres, the controller closes the inlet valve. '
            'This balancing feedback loop reduces the error between the measured level and the target. '
            'The calibration marker for this teaching material is azurepdfproof.'
        )
        data, content_type = upload_document(text, 'pdf')
        response = instructor.post(base + '/manage/materials/new/', data={'material-course': course.pk, 'material-title': title, 'material-source_type': 'file', 'csrfmiddlewaretoken': instructor.cookies['csrftoken']}, files={'material-file': (f'azurite-proof-{run}.pdf', data, content_type)}, headers={'Referer': base + '/manage/materials/new/'}, timeout=30, allow_redirects=False)
        if response.status_code != 302 or response.headers.get('Location') != '/manage/jobs/':
            raise CommandError(f'Upload failed: HTTP {response.status_code}.')
        material = Material.all_institutions.get(title=title, course=course)
        assert storage.exists(material.file.name), 'Upload did not reach blob storage'
        assert not FileSystemStorage(location=settings.MEDIA_ROOT).exists(material.file.name), 'New upload unexpectedly wrote to local media'
        self.stdout.write(f'PDF uploaded directly to private Azurite blob; material {material.pk}.')
        deadline = time.monotonic() + 120
        stages = []
        while True:
            job = IngestionJob.all_institutions.filter(material=material).latest('pk')
            if not stages or stages[-1] != job.status:
                stages.append(job.status)
                self.stdout.write('Ingestion: ' + job.status)
            if job.status == 'failed':
                raise CommandError(job.error_message)
            if job.status == 'ready':
                break
            if time.monotonic() > deadline:
                raise CommandError('Timed out waiting for the blob-reading worker.')
            time.sleep(1)
        assert ContentChunk.all_institutions.filter(material=material).exists()
        assert not ContentChunk.all_institutions.filter(material=material, embedding=[]).exists(), 'Semantic embeddings missing'

        preview = learner.get(base + material.preview_url, timeout=30)
        assert preview.status_code == 200 and preview.headers['Content-Type'] == 'application/pdf'
        assert hashlib.sha256(preview.content).digest() == hashlib.sha256(data).digest(), 'Preview bytes changed'
        assert preview.headers['Content-Disposition'].startswith('inline;')
        assert preview.headers.get('Content-Security-Policy') == "frame-ancestors 'self'"
        assert preview.headers.get('X-Frame-Options') != 'DENY'
        assert material.file.url.startswith('/media/') and 'sig=' not in material.file.url
        stored_copy = learner.get(base + material.file.url, timeout=30)
        assert stored_copy.status_code == 200 and stored_copy.content == data
        anonymous = anonymous_client.get(base + material.preview_url, timeout=15, allow_redirects=False)
        assert anonymous.status_code == 302
        assert outsider.get(base + material.preview_url, timeout=15).status_code == 404
        assert outsider.get(base + material.file.url, timeout=15).status_code == 404
        raw_blob_url = storage.client.get_blob_client(material.file.name).url
        private_blob = anonymous_client.get(raw_blob_url, timeout=15)
        assert private_blob.status_code in {401, 403, 404}, 'Blob is publicly readable'
        self.stdout.write('PDF bytes, inline preview headers, private blob access and module permissions verified.')

        question = f'According to azurepdfproof in Azurite test {run}, what is the target level in litres of the reservoir system using negative feedback? Answer in one sentence and cite Source 1.'
        started = time.perf_counter()
        response = learner.post(base + '/chatbot/stream/', data={'course': course.pk, 'message': question, 'csrfmiddlewaretoken': learner.cookies['csrftoken']}, headers={'Referer': base + '/chatbot/'}, timeout=120)
        chat_seconds = round(time.perf_counter() - started, 3)
        response.raise_for_status()
        events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        assert not any(event['type'] == 'error' for event in events), 'Chat stream failed'
        done = next(event for event in events if event['type'] == 'done')
        assert '<iframe' in done['extras_html'] and material.preview_url in done['extras_html'], 'PDF iframe missing from chat response'
        assert 'sig=' not in done['extras_html'] and '127.0.0.1:10000' not in done['extras_html']
        user_message = ChatMessage.all_institutions.get(content=question, session__student=student)
        reply = ChatMessage.all_institutions.filter(session=user_message.session, sender='bot', created_at__gte=user_message.created_at).latest('pk')
        assert any(source['material_id'] == material.pk for source in reply.metadata['sources'])
        history = learner.get(base + f'/chatbot/?course={course.pk}', timeout=30)
        assert history.status_code == 200 and material.preview_url in history.text and '<iframe' in history.text
        result = {
            'material_id': material.pk, 'storage': type(storage).__name__, 'container_private': private_blob.status_code,
            'blob_name': material.file.name, 'local_copy_written': False, 'pdf_sha256': hashlib.sha256(data).hexdigest(),
            'ingestion_stages_observed': stages, 'chunk_count': job.chunk_count, 'embedding_backends': list(ContentChunk.all_institutions.filter(material=material).order_by().values_list('embedding_backend', flat=True).distinct()),
            'preview_url': material.preview_url, 'stored_copy_url': material.file.url, 'preview_matches_upload': True,
            'anonymous_status': anonymous.status_code, 'other_course_access_denied': True,
            'chat_seconds': chat_seconds, 'chat_backend': reply.metadata.get('response_backend'),
            'pdf_iframe_in_stream_and_history': True, 'chat_url': base + f'/chatbot/?course={course.pk}',
        }
        output = Path(settings.BASE_DIR) / 'load-test-results' / f'azurite-pdf-{run}.json'
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(result, indent=2), encoding='utf-8')
        for session in clients:
            session.close()
        self.stdout.write(json.dumps(result, indent=2))
        self.stdout.write(f'Evidence: {output}')
