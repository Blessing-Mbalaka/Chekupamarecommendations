"""Real local HTTP quiz workflow; generation and review are separate phases."""
import json
import re
import time
import uuid
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from learning.models import Quiz, QuizAttempt, QuizGenerationJob
from .seed_load_test import PASSWORD, require_local_database


class Command(BaseCommand):
    help = 'Generate a local LLM quiz for inspection; --complete --quiz-id then exercises review, publish, taking, grading and manual creation.'

    def add_arguments(self, parser):
        parser.add_argument('--quiz-id', type=int)
        parser.add_argument('--complete', action='store_true')

    def handle(self, *args, **options):
        require_local_database()
        self.base = 'http://127.0.0.1:8001'
        self.sessions = []
        self.lecturer = self.login('load_lecturer_01')
        self.student = self.login('load_student_01')
        self.other = self.login('load_student_02')
        self.course_id = 3
        self.material_id = 50
        if options['complete']:
            if not options['quiz_id']:
                raise CommandError('Supply the inspected test quiz ID with --complete.')
            self.complete(options['quiz_id'])
        else:
            self.generate()
        for session in self.sessions:
            session.close()

    def login(self, username):
        session = requests.Session()
        session.trust_env = False
        session.get(self.base + '/login/', timeout=15).raise_for_status()
        response = self.post(session, '/login/', {'username': username, 'password': PASSWORD, 'institution_code': 'loadtest'})
        if response.status_code != 302 or not session.cookies.get('sessionid'):
            raise CommandError('Local test login failed: ' + username)
        self.sessions.append(session)
        return session

    def post(self, session, path, data):
        return session.post(self.base + path, data={**data, 'csrfmiddlewaretoken': session.cookies.get('csrftoken', '')}, headers={'Referer': self.base + path}, timeout=30, allow_redirects=False)

    def create(self, title):
        response = self.post(self.lecturer, '/learning/quizzes/builder/', {'course': self.course_id, 'title': title, 'source_material': self.material_id, 'description': 'Synthetic local end-to-end quiz check', 'instructions': 'Answer from the reservoir notes.'})
        assert response.status_code == 302, 'Quiz creation failed'
        return Quiz.all_institutions.get(title=title, course_id=self.course_id)

    def output_path(self, quiz):
        path = Path(settings.BASE_DIR) / 'load-test-results' / f'quiz-flow-{quiz.pk}.json'
        path.parent.mkdir(exist_ok=True)
        return path

    def publish(self, quiz):
        return self.post(self.lecturer, f'/learning/quizzes/builder/{quiz.pk}/', {'action': 'update_quiz', 'quiz-course': quiz.course_id, 'quiz-title': quiz.title, 'quiz-description': quiz.description, 'quiz-instructions': quiz.instructions, 'quiz-is_published': 'on'})

    def generate(self):
        quiz = self.create('Live LLM quiz ' + uuid.uuid4().hex[:8])
        path = f'/learning/quizzes/builder/{quiz.pk}/'
        data = {'action': 'generate_questions', 'generate-materials': self.material_id, 'generate-question_count': 2, 'generate-question_type': 'mixed'}
        started = time.perf_counter()
        response = self.post(self.lecturer, path, data)
        elapsed = time.perf_counter() - started
        assert response.status_code == 302
        job = QuizGenerationJob.all_institutions.get(quiz=quiz)
        if job.status in {'queued', 'generating'}:
            duplicate = self.post(self.lecturer, path, data)
            assert duplicate.status_code == 302
            assert QuizGenerationJob.all_institutions.filter(quiz=quiz).count() == 1
        self.publish(quiz)
        quiz.refresh_from_db()
        assert not quiz.is_published
        assert self.student.get(self.base + f'/learning/quizzes/{quiz.pk}/', timeout=15).status_code == 404
        result = {'quiz_id': quiz.pk, 'queue_acknowledgement_seconds': round(elapsed, 3), 'status': 'generating', 'progress': []}
        deadline = time.monotonic() + 240
        last = None
        self.stdout.write(f'Quiz {quiz.pk} queued in {elapsed:.3f}s; waiting for real local LLM drafts.')
        while True:
            status = self.lecturer.get(self.base + f'/learning/quizzes/builder/{quiz.pk}/generation-status/', timeout=15)
            status.raise_for_status()
            payload = status.json()['job']
            state = (payload['status'], payload['generated'])
            if state != last:
                result['progress'].append(payload)
                self.stdout.write(f'{payload["label"]}: {payload["generated"]}/{payload["requested"]}')
                last = state
            if payload['status'] == 'failed':
                result['status'] = 'failed'
                result['error'] = payload['error']
                self.output_path(quiz).write_text(json.dumps(result, indent=2), encoding='utf-8')
                raise CommandError(payload['error'])
            if payload['status'] == 'ready':
                break
            if time.monotonic() > deadline:
                raise CommandError('Generation is still pending; inspect the worker before continuing.')
            time.sleep(1)
        questions = list(quiz.questions.order_by('order'))
        assert len(questions) == 2 and {q.question_type for q in questions} == {'mcq', 'text'}
        assert all(q.is_ai_generated and q.generation_backend.startswith('ollama') and not q.is_reviewed and q.source_material_id == self.material_id for q in questions)
        result['status'] = 'drafts_ready_for_inspection'
        result['model'] = settings.QUIZ_OLLAMA_MODEL
        result['questions'] = list(quiz.questions.order_by('order').values('id', 'prompt', 'question_type', 'options', 'correct_answer', 'explanation', 'source_material_id', 'generation_backend'))
        self.output_path(quiz).write_text(json.dumps(result, indent=2), encoding='utf-8')
        self.stdout.write(json.dumps(result, indent=2))

    def review(self, quiz, question):
        response = self.post(self.lecturer, f'/learning/quizzes/builder/{quiz.pk}/questions/{question.pk}/', {
            'source_material': self.material_id, 'prompt': question.prompt, 'question_type': question.question_type,
            'options_text': '\n'.join(question.options), 'correct_answer': question.correct_answer,
            'explanation': question.explanation, 'points': question.points, 'order': question.order,
        })
        assert response.status_code == 302, 'Question review/save failed'
        question.refresh_from_db()
        assert question.is_reviewed

    def take(self, quiz, answers):
        response = self.student.get(self.base + f'/learning/quizzes/{quiz.pk}/', timeout=15)
        assert response.status_code == 200
        revision = re.search(r'name="revision"[^>]*value="([^"]+)"', response.text)
        assert revision, 'Quiz revision field missing'
        response = self.post(self.student, f'/learning/quizzes/{quiz.pk}/', {'revision': revision.group(1), **answers})
        assert response.status_code == 302 and '/results/' in response.headers.get('Location', '')
        result = self.student.get(self.base + response.headers['Location'], timeout=15)
        assert result.status_code == 200
        attempt = QuizAttempt.all_institutions.filter(quiz=quiz, student__username='load_student_01').latest('pk')
        assert all(answer.question_snapshot for answer in attempt.answers.all())
        return attempt, result

    def complete(self, quiz_id):
        quiz = Quiz.all_institutions.get(pk=quiz_id, course_id=self.course_id, title__startswith='Live LLM quiz ')
        result = json.loads(self.output_path(quiz).read_text(encoding='utf-8'))
        questions = list(quiz.questions.order_by('order'))
        assert len(questions) == 2
        assert self.publish(quiz).status_code == 200
        quiz.refresh_from_db()
        assert not quiz.is_published
        for index, question in enumerate(questions):
            question.points = 3 if question.question_type == 'mcq' else 2
            self.review(quiz, question)
            if index == 0:
                assert self.publish(quiz).status_code == 200, 'Partially reviewed quiz was published'
        assert self.publish(quiz).status_code == 302
        quiz.refresh_from_db()
        assert quiz.is_published
        assert self.other.get(self.base + f'/learning/quizzes/{quiz.pk}/', timeout=15).status_code == 404
        correct = {f'question_{q.pk}': q.correct_answer for q in questions}
        wrong = {f'question_{q.pk}': next(option for option in q.options if option != q.correct_answer) if q.question_type == 'mcq' else 'zzzxxyy' for q in questions}
        correct_attempt, correct_page = self.take(quiz, correct)
        wrong_attempt, _ = self.take(quiz, wrong)
        partial = {**wrong, **{f'question_{q.pk}': q.correct_answer for q in questions if q.question_type == 'mcq'}}
        partial_attempt, _ = self.take(quiz, partial)
        assert correct_attempt.score == 5 and correct_attempt.max_score == 5
        assert wrong_attempt.score == 0 and partial_attempt.score == 3
        assert self.other.get(self.base + f'/learning/quizzes/results/{correct_attempt.pk}/', timeout=15).status_code == 404
        old_form = self.student.get(self.base + f'/learning/quizzes/{quiz.pk}/', timeout=15)
        old_revision = re.search(r'name="revision"[^>]*value="([^"]+)"', old_form.text).group(1)
        old_prompt = questions[0].prompt
        questions[0].prompt = 'According to the uploaded notes: ' + old_prompt
        self.review(quiz, questions[0])
        quiz.refresh_from_db()
        assert not quiz.is_published, 'Editing published questions did not restore draft status'
        assert self.publish(quiz).status_code == 302
        stale = self.post(self.student, f'/learning/quizzes/{quiz.pk}/', {'revision': old_revision, **correct})
        assert stale.status_code == 200 and 'quiz changed while you were answering' in stale.text
        assert QuizAttempt.all_institutions.filter(quiz=quiz).count() == 3
        saved_result = self.student.get(self.base + f'/learning/quizzes/results/{correct_attempt.pk}/', timeout=15)
        assert old_prompt in saved_result.text and questions[0].prompt not in saved_result.text

        manual = self.create('Live manual quiz ' + uuid.uuid4().hex[:8])
        manual_data = [
            {'question-prompt': 'What is the reservoir target volume?', 'question-question_type': 'mcq', 'question-options_text': '240 litres\n500 litres', 'question-correct_answer': '240 litres', 'question-explanation': 'The notes specify a target of 240 litres.', 'question-points': 2},
            {'question-prompt': 'Which feedback process regulates the reservoir level?', 'question-question_type': 'text', 'question-options_text': '', 'question-correct_answer': 'negative feedback', 'question-explanation': 'Negative feedback uses the inlet valve to reduce the level error.', 'question-points': 3},
        ]
        for index, data in enumerate(manual_data):
            response = self.post(self.lecturer, f'/learning/quizzes/builder/{manual.pk}/', {'action': 'add_question', 'question-source_material': self.material_id, 'question-order': index + 1, **data})
            assert response.status_code == 302
        assert self.publish(manual).status_code == 302
        manual_answers = {f'question_{q.pk}': q.correct_answer.replace('negative feedback', 'Negative\nfeedback') for q in manual.questions.all()}
        manual_attempt, _ = self.take(manual, manual_answers)
        assert manual_attempt.score == 5 and manual_attempt.max_score == 5
        result.update({'status': 'full_workflow_passed', 'correct_score': '5/5', 'wrong_score': '0/5', 'partial_score': '3/5', 'manual_quiz_id': manual.pk, 'manual_score': '5/5', 'stale_submission_rejected': True, 'result_snapshots_preserved_after_edit': True, 'outside_module_access_denied': True, 'ai_quiz_url': self.base + f'/learning/quizzes/{quiz.pk}/', 'manual_quiz_url': self.base + f'/learning/quizzes/{manual.pk}/'})
        self.output_path(quiz).write_text(json.dumps(result, indent=2), encoding='utf-8')
        self.stdout.write(json.dumps(result, indent=2))
