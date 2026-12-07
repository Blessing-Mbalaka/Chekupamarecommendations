from django.core import mail
from django.test import TestCase, RequestFactory
from accounts.models import User
from accounts.services.invitations import send_account_setup_email, send_module_allocation_email


class InvitationSignInDetailsTests(TestCase):
    def test_both_emails_include_actual_login_details_in_text_and_html(self):
        user = User.objects.create_user(username="lecturer.login", email="different@example.com", role="lecturer")
        request = RequestFactory().get("/", HTTP_HOST="testserver")
        for send in (send_account_setup_email, send_module_allocation_email):
            with self.subTest(sender=send.__name__):
                self.assertEqual(send(user, request), 1)
                message = mail.outbox[-1]
                for content in (message.body, message.alternatives[0].content):
                    self.assertIn(user.username, content)
                    self.assertIn(user.institution.slug, content)
                    self.assertIn("http://testserver/login/", content)
                self.assertEqual(message.to, [user.email])

