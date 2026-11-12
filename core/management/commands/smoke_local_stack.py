"""Exercise real HTTP requests, the independent worker and private blobs."""
import hashlib
import io
import json
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from django.conf import settings
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError
from accounts.models import User
from chatbot.models import ChatMessage
from ingestion.models import IngestionJob, ContentChunk
from ingestion.services.vector_store import retrieve_chunks
from institutions.models import Institution
from institutions.tenancy import institution_context
from learning.models import Course, Material
from .seed_load_test import PASSWORD, require_local_database


def pdf_bytes(marker):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    lines = [f'Docker classroom material {marker}.', 'The reservoir target capacity is 240 litres.', 'Negative feedback maintains the target water level.', 'A sensor measures the level and a controller operates the inlet valve.', 'When the level is low the valve opens; when the level is high it closes.', 'This balancing feedback loop reduces the error from the target.']
    stream = DecodedStreamObject()
    stream.set_data(('BT /F1 10 Tf 40 750 Td 18 TL\n' + '\n'.join(f'({line}) Tj T*' for line in lines) + '\nET').encode('ascii'))
    page[NameObject('/Contents')] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class Command(BaseCommand):
    help = 'Run the full local Docker upload/ingestion/chat/PDF check; --verify-existing checks saved data after restarts.'

    def add_arguments(self, parser):
        parser.add_argument('--verify-existing', action='store_true')

    def handle(self, *args, **options):
        require_local_database()
        if not getattr(settings, 'LOCAL_DOCKER_STACK', False) or settings.QUIZZES_ENABLED:
            raise CommandError('Run inside the local Docker stack with quizzes disabled.')
        self.base = 'http://127.0.0.1:8000'
        self.output = Path(settings.CACHES['default']['LOCATION']) / 'smoke-latest.json'
        self.sessions = []
        self.output.parent.mkdir(exist_ok=True)
        if options['verify_existing']:
            result = json.loads(self.output.read_text())
            learner = self.login('docker_student')
            self.check_saved(result, learner)
            result['saved_data_verified_after_restart'] = True
            self.output.write_text(json.dumps(result, indent=2))
        else:
            result = self.run_check()
        for session in self.sessions:
            session.close()
        self.stdout.write(json.dumps(result, indent=2))

    def login(self, username):
        session = requests.Session()
        session.trust_env = False
        login = session.get(self.base + '/login/', timeout=15)
        login.raise_for_status()
        assert 'Quiz Builder' not in login.text
        css = re.search(r'href="(/static/[^\"]+)"', login.text)
        assert css and session.get(self.base + css.group(1), timeout=15).status_code == 200, 'Static CSS missing'
        response = self.post(session, '/login/', {'username': username, 'password': PASSWORD, 'institution_code': 'docker-check'})
        assert response.status_code == 302 and session.cookies.get('sessionid'), 'Login failed'
        self.sessions.append(session)
        return session

    def post(self, session, path, data, **kwargs):
        return session.post(self.base + path, data={**data, 'csrfmiddlewaretoken': session.cookies.get('csrftoken', '')}, headers={'Referer': self.base + path}, allow_redirects=False, timeout=120, **kwargs)

    def run_check(self):
        institution, _ = Institution.objects.get_or_create(slug='docker-check', defaults={'name': 'Docker integration checks'})
        with institution_context(institution):
            users = {}
            for role, suffix in [('lecturer', 'lecturer'), ('student', 'student'), ('student', 'outside')]:
                user, _ = User.objects.get_or_create(username='docker_' + suffix, defaults={'email': f'docker_{suffix}@example.invalid', 'role': role})
                if not user.check_password(PASSWORD):
                    user.set_password(PASSWORD)
                    user.save()
                users[suffix] = user
            course, _ = Course.objects.get_or_create(code='DOCKER101', defaults={'title': 'Docker reservoir systems'})
            other, _ = Course.objects.get_or_create(code='DOCKER102', defaults={'title': 'Other Docker module'})
            course.lecturers.add(users['lecturer'])
            course.students.add(users['student'])
            other.students.add(users['student'], users['outside'])
        teacher_sessions = [self.login('docker_lecturer') for _ in range(2)]
        learner = self.login('docker_student')
        outsider = self.login('docker_outside')
        health = learner.get(self.base + '/health/ready/', timeout=15)
        assert health.json() == {'status': 'ready', 'quizzes_enabled': False}
        marker = 'dockerproof' + uuid.uuid4().hex[:10]
        with institution_context(institution, users['student']):
            assert not retrieve_chunks(marker, course=course, use_semantic=False)
        bodies = [pdf_bytes(marker), pdf_bytes(marker + 'second')]
        titles = [marker + ' material ' + str(index) for index in range(2)]

        def upload(index):
            started = time.perf_counter()
            response = self.post(teacher_sessions[index], '/manage/materials/new/', {'material-course': course.pk, 'material-title': titles[index], 'material-source_type': 'file'}, files={'material-file': ('docker-notes.pdf', bodies[index], 'application/pdf')})
            assert response.status_code == 302 and response.headers['Location'] == '/manage/jobs/'
            return round(time.perf_counter() - started, 3)

        with ThreadPoolExecutor(max_workers=2) as executor:
            upload_times = list(executor.map(upload, range(2)))
        materials = [Material.all_institutions.get(title=title) for title in titles]
        assert len({material.file.name for material in materials}) == 2, 'Blob filename collision'
        self.stdout.write('Two concurrent PDF uploads accepted; waiting for the separate worker.')
        deadline = time.monotonic() + 180
        while True:
            jobs = list(IngestionJob.all_institutions.filter(material__in=materials).order_by('pk'))
            if any(job.status == 'failed' for job in jobs):
                raise CommandError('Worker ingestion failed: ' + next(job.error_message for job in jobs if job.status == 'failed'))
            if len(jobs) == 2 and all(job.status == 'ready' for job in jobs):
                break
            if time.monotonic() > deadline:
                raise CommandError('Timed out waiting for container worker.')
            time.sleep(1)
        assert not ContentChunk.all_institutions.filter(material__in=materials, embedding=[]).exists()
        with institution_context(institution, users['student']):
            assert any(match['material'].pk in {m.pk for m in materials} for match in retrieve_chunks(marker, course=course, use_semantic=False)), 'Cross-process corpus cache remained stale'
        for session in [teacher_sessions[0], learner, outsider]:
            assert session.get(self.base + '/learning/quizzes/', timeout=15).status_code == 404
            assert self.post(session, '/learning/quizzes/builder/', {}).status_code == 404
            library = session.get(self.base + '/learning/materials/', timeout=30)
            assert '/learning/quizzes/' not in library.text
        learner.get(self.base + f'/chatbot/?course={other.pk}', timeout=15).raise_for_status()
        saved = []
        storage = storages['default']
        for index, material in enumerate(materials):
            preview = learner.get(self.base + material.preview_url, timeout=30)
            assert preview.status_code == 200 and preview.headers['Content-Type'] == 'application/pdf'
            assert preview.headers['Content-Disposition'].startswith('inline;')
            assert preview.headers.get('Content-Security-Policy') == "frame-ancestors 'self'"
            assert preview.content == bodies[index]
            assert outsider.get(self.base + material.preview_url, timeout=15).status_code == 404
            with requests.Session() as anonymous:
                anonymous.trust_env = False
                assert anonymous.get(self.base + material.preview_url, timeout=15, allow_redirects=False).status_code == 302
                assert anonymous.get(storage.client.get_blob_client(material.file.name).url, timeout=15).status_code in {403, 404}
            saved.append({'id': material.pk, 'preview_url': material.preview_url, 'blob_name': material.file.name, 'sha256': hashlib.sha256(bodies[index]).hexdigest()})
        self.stdout.write('Blob reading, embedding, cache invalidation, PDF access and disabled quizzes verified. Testing one real model response.')
        question = f'According to {marker}, what is the target reservoir capacity in litres, and how does negative feedback control the water level? Keep the answer short and cite the source.'
        started = time.perf_counter()
        response = self.post(learner, '/chatbot/stream/', {'course': course.pk, 'message': question})
        response.raise_for_status()
        events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        assert not any(event['type'] == 'error' for event in events)
        done = next(event for event in events if event['type'] == 'done')
        assert '<iframe' in done['extras_html'] and any(m.preview_url in done['extras_html'] for m in materials)
        request_message = ChatMessage.all_institutions.get(content=question, session__student=users['student'])
        reply = ChatMessage.all_institutions.filter(session=request_message.session, sender='bot', created_at__gte=request_message.created_at).latest('pk')
        assert reply.metadata.get('response_backend', '').startswith('ollama'), 'Chat fell back instead of using the local LLM'
        assert any(source['material_id'] in {m.pk for m in materials} for source in reply.metadata['sources'])
        result = {'status': 'passed', 'quizzes_disabled': True, 'parallel_upload_seconds': upload_times, 'job_ids': [job.pk for job in jobs], 'materials': saved, 'nonempty_embeddings': True, 'cross_process_cache_invalidated': True, 'multi_module_pdf_access': True, 'outside_module_denied': True, 'private_blobs': True, 'static_css_served': True, 'chat_backend': reply.metadata['response_backend'], 'chat_seconds': round(time.perf_counter() - started, 3), 'chat_path': f'/chatbot/?course={course.pk}', 'host_url': 'http://127.0.0.1:' + os.getenv('DOCKER_WEB_PORT', '8001'), 'institution': 'docker-check', 'student': 'docker_student'}
        self.check_saved(result, learner)
        self.output.write_text(json.dumps(result, indent=2))
        return result

    def check_saved(self, result, learner):
        for material in result['materials']:
            response = learner.get(self.base + material['preview_url'], timeout=30)
            assert response.status_code == 200 and hashlib.sha256(response.content).hexdigest() == material['sha256']
        history = learner.get(self.base + result['chat_path'], timeout=30)
        assert history.status_code == 200 and '<iframe' in history.text
        assert any(material['preview_url'] in history.text for material in result['materials'])
        assert '/learning/quizzes/' not in history.text
