from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings, RequestFactory
from django.urls import reverse
from accounts.models import User
from learning.models import Course, Material, Quiz
from learning.services.quiz_jobs import claim_quiz_job, enqueue_quiz


@override_settings(QUIZZES_ENABLED=False)
class DisabledQuizTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code='HIDE101', title='Visible module')
        self.material = Material.objects.create(course=self.course, title='Visible material', is_validated=True)
        self.quiz = Quiz.objects.create(course=self.course, title='Hidden quiz')

    def test_pages_and_creation_are_disabled_for_every_role(self):
        routes = [reverse('learning:quiz_list'), reverse('learning:quiz_builder'), reverse('learning:quiz_builder_detail', args=[self.quiz.pk]), reverse('learning:quiz_question_edit', args=[self.quiz.pk, 1]), reverse('learning:quiz_take', args=[self.quiz.pk]), reverse('learning:quiz_result', args=[1]), reverse('learning:quiz_generation_status', args=[self.quiz.pk])]
        for role in ['student', 'lecturer', 'ta', 'admin']:
            user = User.objects.create_user(username='hidden-' + role, email=role + '@example.invalid', role=role)
            self.course.students.add(user)
            self.course.lecturers.add(user)
            self.course.teaching_assistants.add(user)
            self.client.force_login(user)
            for route in routes:
                self.assertEqual(self.client.get(route).status_code, 404)
                self.assertEqual(self.client.post(route, {}).status_code, 404)
            page = self.client.get(reverse('learning:material_detail', args=[self.material.pk]))
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, '/learning/quizzes/')
            self.assertNotContains(page, 'Make a quiz')
        self.client.logout()
        self.assertEqual(self.client.get(reverse('learning:quiz_list')).status_code, 404)

    def test_quiz_admin_is_hidden_even_from_superusers(self):
        user = User.objects.create_superuser(username='hidden-root', email='hidden-root@example.invalid', password='test')
        request = RequestFactory().get('/admin/')
        request.user = user
        model_admin = admin.site._registry[Quiz]
        self.assertFalse(model_admin.has_module_permission(request))
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_view_permission(request))
        self.assertFalse(model_admin.has_change_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request))

    def test_background_quiz_work_cannot_start(self):
        self.assertIsNone(claim_quiz_job())
        with self.assertRaises(PermissionDenied):
            enqueue_quiz(self.quiz, [self.material], None, 1, 'mcq')
