"""Real HTTP, CSRF, uploads and streamed-chat measurements against loopback only."""
import json
import io
import math
import platform
import threading
import time
import uuid
import textwrap
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import psutil
import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db import DatabaseError

from accounts.models import User
from chatbot.models import ChatMessage
from ingestion.models import IngestionJob, ContentChunk
from institutions.tenancy import institution_context
from learning.models import Material
from .seed_load_test import PASSWORD, material_text, require_local_database


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(len(ordered) * fraction) - 1)], 3)


def summary(rows):
    durations = [row['seconds'] for row in rows]
    return {
        'requests': len(rows), 'failures': sum(not row['ok'] for row in rows),
        'p50_seconds': percentile(durations, .5), 'p95_seconds': percentile(durations, .95),
        'max_seconds': round(max(durations), 3) if durations else None,
        'first_token_p95_seconds': percentile([row['first_token_seconds'] for row in rows if row.get('first_token_seconds') is not None], .95),
    }


def upload_document(text, kind):
    if kind == 'docx':
        from docx import Document
        document = Document()
        for paragraph in text.split('\n\n'):
            document.add_paragraph(paragraph)
        output = io.BytesIO()
        document.save(output)
        return output.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    if kind == 'pdf':
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        writer = PdfWriter()
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        lines = [line for paragraph in text.split('\n\n') for line in textwrap.wrap(paragraph, width=90)]
        for offset in range(0, len(lines), 58):
            page = writer.add_blank_page(width=612, height=792)
            page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
            content = DecodedStreamObject()
            instructions = ['BT /F1 9 Tf 40 760 Td 12 TL']
            for line in lines[offset:offset + 58]:
                escaped = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
                instructions.append(f'({escaped}) Tj T*')
            instructions.append('ET')
            content.set_data('\n'.join(instructions).encode('ascii'))
            page[NameObject('/Contents')] = writer._add_object(content)
        output = io.BytesIO()
        writer.write(output)
        return output.getvalue(), 'application/pdf'
    return text.encode(), 'text/plain'


class Command(BaseCommand):
    help = 'Measure real concurrent local uploads and chat; writes JSON evidence under load-test-results.'

    def add_arguments(self, parser):
        parser.add_argument('--url', default='http://127.0.0.1:8001')
        parser.add_argument('--levels', default='1,2,4,8,16')
        parser.add_argument('--turns', type=int, default=2)
        parser.add_argument('--uploads', type=int, default=4)
        parser.add_argument('--sections', type=int, default=12)
        parser.add_argument('--drain-timeout', type=int, default=180)
        parser.add_argument('--chat-slo', type=float, default=30)
        parser.add_argument('--continue-on-slo', action='store_true')
        parser.add_argument('--file-format', choices=['txt', 'pdf', 'docx', 'mixed'], default='txt')
        parser.add_argument('--minimum-free-ram-mib', type=int, default=256)

    def handle(self, *args, **options):
        require_local_database()
        base = options['url'].rstrip('/')
        parsed = urlparse(base)
        if parsed.hostname not in {'127.0.0.1', 'localhost'} or parsed.scheme != 'http':
            raise CommandError('Load tests are restricted to the explicitly configured local HTTP app.')
        levels = [int(value) for value in options['levels'].split(',')]
        if not levels or min(levels) < 1 or max(levels) > 64 or not 0 <= options['uploads'] <= 8:
            raise CommandError('Use 1..64 chat users and 0..8 uploads.')
        self.base = base
        self.run_id = uuid.uuid4().hex[:10]
        self.timeout = (10, 120)
        self.file_format = options['file_format']
        students = list(User.all_institutions.filter(institution__slug='loadtest', role='student').order_by('username'))[:max(levels)]
        lecturers = list(User.all_institutions.filter(institution__slug='loadtest', role='lecturer').order_by('username'))[:options['uploads']]
        if len(students) != max(levels) or len(lecturers) != options['uploads']:
            raise CommandError('Run seed_load_test first.')
        # Authentication is measured separately and excluded from steady-state request latency.
        with ThreadPoolExecutor(max_workers=4) as executor:
            clients = dict(executor.map(self.login, students + lecturers))
        self.stdout.write(f'Authenticated {len(clients)} distinct local users; run {self.run_id}.', ending='\n')
        report = {
            'run_id': self.run_id, 'started_at': datetime.now(timezone.utc).isoformat(),
            'url': base, 'settings': settings.SETTINGS_MODULE,
            'hardware': {'platform': platform.platform(), 'logical_cpus': psutil.cpu_count(), 'physical_cpus': psutil.cpu_count(logical=False), 'ram_gib': round(psutil.virtual_memory().total / 2**30, 2)},
            'workload': {'turns_per_user': options['turns'], 'uploads_per_level': options['uploads'], 'sections_per_file': options['sections'], 'upload_bytes': len(material_text(240, options['sections']).encode()), 'chat_slo_seconds': options['chat_slo'], 'upload_slo_seconds': 5, 'external_academic_search': settings.CHAT_ACADEMIC_DISCOVERY_ENABLED, 'context_character_limit': getattr(settings, 'CHAT_CONTEXT_CHARACTER_LIMIT', 8000), 'model': 'tinyllama:latest', 'embedding_model': 'nomic-embed-text:latest', 'max_output_tokens': 120},
            'file_format': self.file_format, 'levels': [],
        }
        output = Path(settings.BASE_DIR) / 'load-test-results' / f'concurrency-{self.run_id}.json'
        output.parent.mkdir(exist_ok=True)
        for count in levels:
            self.stdout.write(f'Starting {count} chat users + {len(lecturers)} concurrent uploads...')
            barrier = threading.Barrier(count + len(lecturers))
            samples = []
            stop_sampling = threading.Event()

            def sample_resources():
                while not stop_sampling.wait(.5):
                    memory = psutil.virtual_memory()
                    samples.append({'cpu_percent': psutil.cpu_percent(), 'available_ram_mib': round(memory.available / 2**20), 'ram_percent': memory.percent})

            sampler = threading.Thread(target=sample_resources, daemon=True)
            sampler.start()
            started = time.perf_counter()
            connections.close_all()
            with ThreadPoolExecutor(max_workers=count + len(lecturers)) as executor:
                chat_futures = [executor.submit(self.chat, clients[user.pk], user, count, index, options['turns'], barrier) for index, user in enumerate(students[:count])]
                upload_futures = [executor.submit(self.upload, clients[user.pk], user, count, index, options['sections'], barrier) for index, user in enumerate(lecturers)]
                chat_rows = [row for future in chat_futures for row in future.result()]
                upload_rows = [future.result() for future in upload_futures]
            request_wall = time.perf_counter() - started
            report['in_progress'] = {'chat_users': count, 'chat_rows': chat_rows, 'upload_rows': upload_rows, 'request_wall_seconds': round(request_wall, 3)}
            output.write_text(json.dumps(report, indent=2), encoding='utf-8')
            # Keep resource sampling on while the queue finishes.
            database_error = ''
            try:
                job_rows, drained = self.wait_for_jobs(count, options['drain_timeout'])
            except DatabaseError as exc:
                database_error = type(exc).__name__ + ': ' + str(exc)[:200]
                job_rows, drained = [], False
            total_wall = time.perf_counter() - started
            stop_sampling.set()
            sampler.join(timeout=2)
            backends = Counter()
            isolation_errors = []
            answer_fact_checks = Counter()
            # Match the exact unique question to its immediately following persisted reply.
            for row in chat_rows:
                if not row['ok'] or database_error:
                    continue
                request_message = ChatMessage.all_institutions.filter(sender='student', content=row['question'], session__student_id=row['user_id']).first()
                reply = ChatMessage.all_institutions.filter(session_id=request_message.session_id, sender='bot', created_at__gte=request_message.created_at).order_by('created_at', 'pk').first() if request_message else None
                if reply is None:
                    isolation_errors.append('Successful stream had no persisted reply')
                    continue
                backends[reply.metadata.get('response_backend', 'unknown')] += 1
                if not reply.metadata.get('grounded'):
                    isolation_errors.append(f'Ungrounded response for user {row["user_id"]}')
                for source in reply.metadata.get('sources', []):
                    if not Material.all_institutions.filter(pk=source.get('material_id'), institution_id=reply.institution_id, course_id=reply.session.course_id).exists():
                        isolation_errors.append(f'Cross-course source for user {row["user_id"]}')
                answer_fact_checks['contains_expected_capacity'] += str(row['capacity']) in reply.content
                answer_fact_checks['checked_answers'] += 1
            level = {
                'chat_users': count, 'concurrent_uploads': len(lecturers), 'request_wall_seconds': round(request_wall, 3), 'total_with_ingestion_seconds': round(total_wall, 3),
                'chat': summary(chat_rows), 'uploads': summary(upload_rows), 'jobs_drained': drained, 'jobs': job_rows,
                'backends': dict(backends), 'isolation_errors': isolation_errors, 'answer_fact_checks': dict(answer_fact_checks),
                'database_error': database_error,
                'resource_samples': samples,
                'chat_rows': chat_rows, 'upload_rows': upload_rows,
            }
            level['all_answers_generated'] = sum(backends.values()) == len(chat_rows) and all(name in {'ollama', 'gemini'} for name in backends)
            if samples:
                level['resources'] = {'cpu_p95_percent': percentile([s['cpu_percent'] for s in samples], .95), 'minimum_available_ram_mib': min(s['available_ram_mib'] for s in samples), 'peak_ram_percent': max(s['ram_percent'] for s in samples)}
            level['passes_slo'] = not level['chat']['failures'] and not level['uploads']['failures'] and not isolation_errors and drained and all(job['status'] == 'ready' and job['unembedded_chunks'] == 0 for job in job_rows) and level['all_answers_generated'] and level['chat']['p95_seconds'] <= options['chat_slo'] and (not upload_rows or level['uploads']['p95_seconds'] <= 5)
            report['levels'].append(level)
            report.pop('in_progress', None)
            output.write_text(json.dumps(report, indent=2), encoding='utf-8')
            self.stdout.write(json.dumps({key: level[key] for key in ['chat_users', 'chat', 'uploads', 'jobs_drained', 'backends', 'isolation_errors', 'passes_slo']}))
            if samples and min(sample['available_ram_mib'] for sample in samples) < options['minimum_free_ram_mib']:
                self.stdout.write('Stopping ramp: free RAM fell below the configured safety floor.')
                break
            if level['chat']['failures'] or not drained or ((level['chat']['p95_seconds'] or 0) > options['chat_slo'] and not options['continue_on_slo']):
                self.stdout.write('Stopping ramp: a request failed, ingestion did not drain, or chat p95 exceeded the chosen target.')
                break
        report['finished_at'] = datetime.now(timezone.utc).isoformat()
        report['highest_passing_tested_chat_users'] = max((level['chat_users'] for level in report['levels'] if level['passes_slo']), default=0)
        output.write_text(json.dumps(report, indent=2), encoding='utf-8')
        for session in clients.values():
            session.close()
        self.stdout.write(f'Results: {output}')

    def login(self, user):
        session = requests.Session()
        session.trust_env = False
        page = session.get(self.base + '/login/', timeout=self.timeout)
        page.raise_for_status()
        response = session.post(self.base + '/login/', data={'username': user.username, 'password': PASSWORD, 'institution_code': 'loadtest', 'csrfmiddlewaretoken': session.cookies.get('csrftoken', '')}, headers={'Referer': self.base + '/login/'}, allow_redirects=False, timeout=self.timeout)
        if response.status_code != 302 or not session.cookies.get('sessionid'):
            raise CommandError(f'Login failed for {user.username}: HTTP {response.status_code}')
        return user.pk, session

    def chat(self, session, user, level, index, turns, barrier):
        try:
            with institution_context(user.institution_id):
                course = user.courses_enrolled.first()
            connections.close_all()
            capacity = 240 if course.code == 'LOAD-A' else 975
            barrier.wait(timeout=30)
            rows = []
            for turn in range(turns):
                question = f'For reservoir run {self.run_id} level {level} user {index} turn {turn}, what target capacity in litres is specified in the notes, and how does negative feedback stabilize this water system? Cite the material.'
                started = time.perf_counter()
                first_token = None
                done = False
                tokens = []
                error = ''
                status = None
                try:
                    with session.post(self.base + '/chatbot/stream/', data={'course': course.pk, 'message': question, 'csrfmiddlewaretoken': session.cookies.get('csrftoken', '')}, headers={'Referer': self.base + '/chatbot/'}, stream=True, timeout=self.timeout) as response:
                        status = response.status_code
                        response.raise_for_status()
                        for line in response.iter_lines(chunk_size=1):
                            if not line:
                                continue
                            event = json.loads(line)
                            if event['type'] == 'token':
                                if first_token is None:
                                    first_token = time.perf_counter() - started
                                tokens.append(event.get('text', ''))
                            if event['type'] == 'error':
                                error = event.get('text', 'stream error')
                            done |= event['type'] == 'done'
                except Exception as exc:
                    error = type(exc).__name__ + ': ' + str(exc)[:200]
                rows.append({'user_id': user.pk, 'course_id': course.pk, 'capacity': capacity, 'question': question, 'ok': status == 200 and done and not error and bool(tokens), 'seconds': round(time.perf_counter() - started, 3), 'first_token_seconds': round(first_token, 3) if first_token is not None else None, 'http_status': status, 'error': error, 'answer_preview': ''.join(tokens)[:350]})
            return rows
        finally:
            connections.close_all()

    def upload(self, session, user, level, index, sections, barrier):
        try:
            with institution_context(user.institution_id):
                course = user.courses_taught.first()
            connections.close_all()
            kind = ['txt', 'pdf', 'docx'][index % 3] if self.file_format == 'mixed' else self.file_format
            content, content_type = upload_document(material_text(240 if course.code == 'LOAD-A' else 975, sections), kind)
            title = f'Load {self.run_id} L{level} upload {index}'
            barrier.wait(timeout=30)
            started = time.perf_counter()
            error = ''
            status = None
            ok = False
            try:
                response = session.post(self.base + '/manage/materials/new/', data={'material-course': course.pk, 'material-title': title, 'material-source_type': 'file', 'csrfmiddlewaretoken': session.cookies.get('csrftoken', '')}, files={'material-file': (f'{self.run_id}-{level}-{index}.{kind}', content, content_type)}, headers={'Referer': self.base + '/manage/materials/new/'}, allow_redirects=False, timeout=self.timeout)
                status = response.status_code
                ok = status == 302 and response.headers.get('Location') == '/manage/jobs/'
                if not ok:
                    error = f'Unexpected upload response: {status}'
            except Exception as exc:
                error = type(exc).__name__ + ': ' + str(exc)[:200]
            return {'user_id': user.pk, 'title': title, 'bytes': len(content), 'file_format': kind, 'http_status': status, 'ok': ok, 'seconds': round(time.perf_counter() - started, 3), 'error': error}
        finally:
            connections.close_all()

    def wait_for_jobs(self, level, timeout):
        started = time.monotonic()
        while True:
            jobs = list(IngestionJob.all_institutions.filter(material__title__startswith=f'Load {self.run_id} L{level} upload ').values('id', 'status', 'chunk_count', 'created_at', 'finished_at'))
            drained = all(job['status'] in {'ready', 'failed'} for job in jobs)
            if drained or time.monotonic() - started > timeout:
                for job in jobs:
                    job['end_to_end_seconds'] = round((job['finished_at'] - job['created_at']).total_seconds(), 3) if job['finished_at'] else None
                    job['created_at'] = job['created_at'].isoformat()
                    job['finished_at'] = job['finished_at'].isoformat() if job['finished_at'] else None
                    job['embedding_backends'] = list(ContentChunk.all_institutions.filter(material__ingestion_jobs__pk=job['id']).order_by().values_list('embedding_backend', flat=True).distinct())
                    job['unembedded_chunks'] = ContentChunk.all_institutions.filter(material__ingestion_jobs__pk=job['id'], embedding=[]).count()
                return jobs, drained
            time.sleep(.5)
