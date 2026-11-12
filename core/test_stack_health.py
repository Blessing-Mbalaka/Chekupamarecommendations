from unittest.mock import patch
from django.test import SimpleTestCase, RequestFactory, override_settings
from core.health_views import stack_readiness_view


@override_settings(QUIZZES_ENABLED=False, MATERIAL_STORAGE='filesystem')
class StackHealthTests(SimpleTestCase):
    @patch('core.health_views.connection')
    def test_readiness_responds_without_exposing_configuration(self, connection):
        response = stack_readiness_view(RequestFactory().get('/health/ready/'))
        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {'status': 'ready', 'quizzes_enabled': False})

    @patch('core.health_views.connection')
    def test_database_failure_returns_503_without_error_details(self, connection):
        connection.cursor.side_effect = RuntimeError('private connection detail')
        response = stack_readiness_view(RequestFactory().get('/health/ready/'))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b'private connection detail', response.content)

    @override_settings(LOCAL_DOCKER_STACK=True, QUIZZES_ENABLED=True)
    @patch('core.health_views.connection')
    def test_local_stack_does_not_report_ready_with_quizzes_enabled(self, connection):
        self.assertEqual(stack_readiness_view(RequestFactory().get('/health/ready/')).status_code, 503)
