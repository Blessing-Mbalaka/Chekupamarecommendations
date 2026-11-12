import json
from unittest.mock import patch
from django.test import TestCase, SimpleTestCase
from django.urls import reverse
from accounts.models import User
from ingestion.models import ContentChunk
from learning.models import Course, Material, Quiz, QuizQuestion, QuizAttempt, QuizGenerationJob
from learning.forms import QuizQuestionForm, QuizForm
from learning.services.quizzes import generate_quiz_questions, validate_quiz_json, grade_quiz, quiz_revision
from learning.services.quiz_jobs import enqueue_quiz, claim_quiz_job, process_quiz_job


class QuizFlowRegressionTests(TestCase):
    def setUp(self):
        self.lecturer = User.objects.create_user(username='quiz-owner', email='quiz-owner@example.invalid', role='lecturer')
        self.student = User.objects.create_user(username='quiz-learner', email='quiz-learner@example.invalid')
        self.other = User.objects.create_user(username='quiz-other', email='quiz-other@example.invalid')
        self.course = Course.objects.create(code='QUIZ101', title='Feedback systems')
        self.course.lecturers.add(self.lecturer)
        self.course.students.add(self.student)
        self.material = Material.objects.create(course=self.course, title='Reservoir notes', is_validated=True)
        ContentChunk.objects.create(material=self.material, ordinal=0, text='A feedback controller maintains the reservoir at 240 litres. A balancing loop reduces changes in water level.')
        self.quiz = Quiz.objects.create(course=self.course, title='Reservoir quiz', created_by=self.lecturer, is_published=True)

    def question(self, **overrides):
        values = {'quiz': self.quiz, 'prompt': 'Which level is the target?', 'question_type': 'mcq', 'options': ['240 litres', '500 litres'], 'correct_answer': '240 litres', 'explanation': 'The notes specify 240 litres.', 'points': 2, 'is_reviewed': True}
        values.update(overrides)
        return QuizQuestion.objects.create(**values)

    def payload(self, **overrides):
        values = {'prompt': 'What is the target level?', 'question_type': 'mcq', 'options': ['240 litres', '500 litres'], 'correct_answer': '240 litres', 'explanation': 'The source specifies 240 litres.', 'source_material_id': self.material.pk}
        values.update(overrides)
        return values

    def test_validator_rejects_wrong_type_count_duplicate_options_and_boolean_source(self):
        self.assertEqual(validate_quiz_json([self.payload()], allowed_material_ids={self.material.pk}, count=2), [])
        self.assertEqual(validate_quiz_json([self.payload()], allowed_material_ids={self.material.pk}, count=1, question_type='text'), [])
        self.assertEqual(validate_quiz_json([self.payload(options=['240 litres', '240 LITRES'])], allowed_material_ids={self.material.pk}, count=1), [])
        self.assertEqual(validate_quiz_json([self.payload(source_material_id=True)], allowed_material_ids={1}, count=1), [])

    @patch('learning.services.quizzes.generate_chat_text', return_value=('bad response', 'ollama'))
    def test_invalid_mcq_generation_does_not_create_short_answer_or_publish(self, model):
        existing = self.question()
        created, _ = generate_quiz_questions(self.quiz, [self.material], count=1, question_type='mcq')
        self.assertEqual(created, [])
        self.assertEqual(list(self.quiz.questions.all()), [existing])

    @patch('learning.services.quizzes.generate_chat_text', return_value=('', 'unavailable'))
    def test_source_template_fallback_is_not_labelled_ai(self, model):
        created, backend = generate_quiz_questions(self.quiz, [self.material], count=1, question_type='text')
        self.assertEqual(backend, 'deterministic-fallback')
        self.assertFalse(created[0].is_ai_generated)
        self.assertFalse(created[0].is_reviewed)

    @patch('learning.services.quizzes.generate_chat_text')
    def test_generation_rejects_material_from_other_module(self, model):
        other = Course.objects.create(code='OTHER', title='Other module')
        material = Material.objects.create(course=other, title='Other notes', is_validated=True)
        ContentChunk.objects.create(material=material, ordinal=0, text='Other module evidence.')
        with self.assertRaises(ValueError):
            generate_quiz_questions(self.quiz, [material], count=1)
        model.assert_not_called()

    @patch('learning.services.quizzes.generate_chat_text')
    def test_one_based_model_answer_is_saved_as_the_exact_option_text(self, model):
        model.return_value = (json.dumps([self.payload(correct_answer=1)]), 'ollama')
        created, _ = generate_quiz_questions(self.quiz, [self.material], count=1, question_type='mcq')
        self.assertEqual(created[0].correct_answer, '240 litres')

    @patch('learning.services.quizzes.generate_chat_text')
    def test_background_job_creates_reviewable_exact_type_and_unpublishes(self, model):
        model.return_value = (json.dumps([self.payload()]), 'ollama')
        job = enqueue_quiz(self.quiz, [self.material], self.lecturer, 1, 'mcq')
        self.assertEqual(enqueue_quiz(self.quiz, [self.material], self.lecturer, 1, 'mcq').pk, job.pk)
        self.quiz.refresh_from_db()
        self.assertFalse(self.quiz.is_published)
        claimed = claim_quiz_job()
        self.assertIsNone(claim_quiz_job())
        process_quiz_job(claimed)
        job.refresh_from_db()
        self.assertEqual(job.status, 'ready')
        self.assertEqual(job.first_question.question_type, 'mcq')
        self.assertFalse(job.first_question.is_reviewed)

    @patch('learning.services.quizzes.generate_chat_text', return_value=('', 'unavailable'))
    def test_generation_failure_is_recorded_without_partial_questions(self, model):
        job = enqueue_quiz(self.quiz, [self.material], self.lecturer, 2, 'mcq')
        process_quiz_job(claim_quiz_job())
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertFalse(self.quiz.questions.exists())

    def test_generation_request_returns_queued_without_calling_model(self):
        self.client.force_login(self.lecturer)
        with patch('learning.services.quizzes.generate_chat_text') as model:
            response = self.client.post(reverse('learning:quiz_builder_detail', args=[self.quiz.pk]), {'action': 'generate_questions', 'generate-materials': [self.material.pk], 'generate-question_count': 2, 'generate-question_type': 'mcq'})
        self.assertEqual(response.status_code, 302)
        model.assert_not_called()
        self.assertEqual(QuizGenerationJob.objects.get().status, 'queued')
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('learning:quiz_generation_status', args=[self.quiz.pk])).status_code, 403)

    def test_active_generation_blocks_publication_and_question_changes(self):
        question = self.question()
        enqueue_quiz(self.quiz, [self.material], self.lecturer, 1, 'mcq')
        self.client.force_login(self.lecturer)
        self.client.post(reverse('learning:quiz_builder_detail', args=[self.quiz.pk]), {'action': 'delete_question', 'question_id': question.pk})
        self.assertTrue(QuizQuestion.objects.filter(pk=question.pk).exists())

    def test_quiz_cannot_move_modules_after_questions_exist(self):
        self.question()
        other = Course.objects.create(code='QUIZ102', title='Other module')
        form = QuizForm({'course': other.pk, 'title': self.quiz.title}, instance=self.quiz)
        self.assertFalse(form.is_valid())
        self.assertIn('cannot be moved', str(form.errors))

    def test_manual_question_requires_distinct_options_and_positive_points(self):
        form = QuizQuestionForm({'prompt': 'Target?', 'question_type': 'mcq', 'options_text': '240\n240', 'correct_answer': '240', 'points': 0, 'order': 0}, quiz=self.quiz)
        self.assertFalse(form.is_valid())
        self.assertIn('points', form.errors)
        self.assertIn('options_text', form.errors)

    def test_stale_quiz_submission_does_not_create_attempt(self):
        question = self.question()
        old_revision = quiz_revision([question])
        question.prompt = 'Updated question'
        question.save()
        self.client.force_login(self.student)
        response = self.client.post(reverse('learning:quiz_take', args=[self.quiz.pk]), {'revision': old_revision, f'question_{question.pk}': '240 litres'})
        self.assertContains(response, 'quiz changed while you were answering')
        self.assertFalse(QuizAttempt.objects.exists())

    def test_short_answer_marks_whole_keywords_not_substrings(self):
        question = self.question(question_type='text', options=[], correct_answer='flow')
        wrong = grade_quiz(self.quiz, self.student, {f'question_{question.pk}': 'flower'})
        right = grade_quiz(self.quiz, self.student, {f'question_{question.pk}': 'The flow increases.'})
        self.assertEqual(wrong.score, 0)
        self.assertEqual(right.score, 2)

    def test_attempt_details_survive_question_edit_and_delete(self):
        question = self.question()
        attempt = grade_quiz(self.quiz, self.student, {f'question_{question.pk}': '240 litres'})
        question.prompt = 'Changed question'
        question.points = 9
        question.explanation = 'Changed explanation'
        question.save()
        question.delete()
        answer = attempt.answers.get()
        self.assertIsNone(answer.question_id)
        self.assertEqual(answer.display_prompt, 'Which level is the target?')
        self.assertEqual(answer.display_points, 2)
        self.client.force_login(self.student)
        response = self.client.get(reverse('learning:quiz_result', args=[attempt.pk]))
        self.assertContains(response, 'Which level is the target?')
        self.assertNotContains(response, 'Changed explanation')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('learning:quiz_result', args=[attempt.pk])).status_code, 404)

    def test_published_unreviewed_or_empty_quiz_is_not_student_accessible(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('learning:quiz_take', args=[self.quiz.pk])).status_code, 404)
        self.question(is_reviewed=False)
        self.assertEqual(self.client.get(reverse('learning:quiz_take', args=[self.quiz.pk])).status_code, 404)


class StructuredQuizOutputTests(SimpleTestCase):
    @patch('recommendations.services.ollama.is_available', return_value=True)
    @patch('recommendations.services.ollama._post_json', return_value={'response': '[]'})
    def test_quiz_budget_and_schema_do_not_use_short_chat_output_limit(self, post, available):
        from recommendations.services.ollama import generate_text
        schema = {'type': 'array'}
        generate_text('Generate quiz', 'Source', json_schema=schema, max_output_tokens=768)
        payload = post.call_args.args[1]
        self.assertEqual(payload['format'], schema)
        self.assertEqual(payload['options']['num_predict'], 768)
        self.assertEqual(payload['options']['num_ctx'], 2048)
