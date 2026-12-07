from django.test import TestCase
from accounts.models import User
from learning.models import Course, Material
from chatbot.models import ChatMessage, ChatSession
from chatbot.services.chat_engine import _external_suggestions
from chatbot.views import _hide_unapproved_materials


class SuggestionVisibilityTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code="SYS", title="Systems")
        self.student = User.objects.create_user(username="reader", email="reader@example.com")
        self.lecturer = User.objects.create_user(username="teacher", email="teacher@example.com", role="lecturer")
        self.course.lecturers.add(self.lecturer)
        self.pending = Material.objects.create(course=self.course, title="Systems pending", source_origin="external")
        self.approved = Material.objects.create(course=self.course, title="Systems approved", source_origin="external", is_validated=True)

    def test_pending_suggestions_require_review_permission_for_module(self):
        for role, assigned, superuser, expected in [
            ("student", False, False, False),
            ("ta", False, False, False),
            ("lecturer", True, False, True),
            ("lecturer", False, False, False),
            ("admin", False, False, True),
            ("student", False, True, True),
        ]:
            with self.subTest(role=role, assigned=assigned, superuser=superuser):
                self.lecturer.role = role
                self.lecturer.is_superuser = superuser
                self.course.lecturers.set([self.lecturer] if assigned else [])
                results = _external_suggestions("systems", course=self.course, viewer=self.lecturer, limit=10)
                ids = {item["material_id"] for item in results}
                self.assertEqual(self.pending.pk in ids, expected)
                self.assertIn(self.approved.pk, ids)

    def test_history_keeps_pending_review_suggestions_but_never_pending_evidence(self):
        session = ChatSession.objects.create(student=self.lecturer, course=self.course)
        pending = {"material_id": self.pending.pk}
        approved = {"material_id": self.approved.pk}
        message = ChatMessage.objects.create(session=session, sender="bot", content="Test", metadata={"sources": [pending, approved], "external_suggestions": [pending, approved]})
        for viewer, expected in [(self.lecturer, [pending, approved]), (self.student, [approved])]:
            with self.subTest(viewer=viewer.username):
                message.refresh_from_db()
                result = _hide_unapproved_materials([message], viewer)[0]
                self.assertEqual(result.metadata["external_suggestions"], expected)
                self.assertEqual(result.metadata["sources"], [approved])
