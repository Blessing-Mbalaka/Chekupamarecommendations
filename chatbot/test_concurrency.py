from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import threading

from django.db import connections
from django.test import RequestFactory, SimpleTestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils.functional import SimpleLazyObject

from accounts.models import User
from chatbot.models import ChatSession
from chatbot.services.chat_engine import _refresh_academic_discovery
from chatbot.views import _resolve_session
from institutions.models import Institution
from institutions.tenancy import institution_context
from learning.models import Course


class LocalDiscoveryConfigurationTests(SimpleTestCase):
    @override_settings(CHAT_ACADEMIC_DISCOVERY_ENABLED=False)
    @patch('chatbot.services.chat_engine.discover_curated_content')
    def test_local_capacity_profile_does_not_call_external_discovery(self, discover):
        payload = _refresh_academic_discovery('negative feedback')
        discover.assert_not_called()
        self.assertEqual(payload['query_backend'], 'disabled')


class ChatSessionConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_simultaneous_first_requests_reuse_one_session(self):
        institution = Institution.objects.create(name='Concurrency test', slug='chat-concurrency')
        with institution_context(institution):
            user = User.objects.create_user(username='parallel-chat', email='parallel@example.invalid')
            course = Course.objects.create(code='CONCURRENT', title='Concurrent systems')
            course.students.add(user)
        barrier = threading.Barrier(4)

        def open_session(_):
            try:
                actor = User.all_institutions.get(pk=user.pk)
                request = RequestFactory().get('/chatbot/', {'course': course.pk})
                request.user = SimpleLazyObject(lambda: actor)
                barrier.wait(timeout=10)
                with institution_context(institution.pk, actor):
                    session, _ = _resolve_session(request)
                    return session.pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as executor:
            ids = list(executor.map(open_session, range(4)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(ChatSession.all_institutions.filter(student=user, course=course).count(), 1)
