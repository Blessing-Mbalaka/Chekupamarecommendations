from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import User
from chatbot.models import ChatMessage, ChatSession
from chatbot.services.chat_engine import _material_payload
from learning.models import Course, Material
from institutions.models import Institution


class MultiModulePDFTests(TransactionTestCase):
    def test_enrolled_modules_keep_separate_chat_iframes_and_accessible_pdfs(self):
        folder = TemporaryDirectory(dir=settings.BASE_DIR)
        self.addCleanup(folder.cleanup)
        override = override_settings(MEDIA_ROOT=folder.name)
        override.enable()
        self.addCleanup(override.disable)
        institution = Institution.objects.create(name='Multi-module PDF test', slug='multi-pdf')
        student = User.objects.create_user(username='multi-pdf', email='multi-pdf@example.invalid', institution=institution)
        courses = [Course.objects.create(code=f'PDF{i}', title=f'Module {i}', institution=institution) for i in range(3)]
        student.courses_enrolled.set(courses[:2])
        materials = []
        for index, course in enumerate(courses):
            material = Material.objects.create(course=course, institution=institution, title=f'PDF material {index}', is_validated=True, file=SimpleUploadedFile(f'notes-{index}.pdf', b'%PDF-1.4\n%%EOF', content_type='application/pdf'))
            materials.append(material)
            if index < 2:
                session = ChatSession.objects.create(student=student, course=course, institution=institution)
                ChatMessage.objects.create(session=session, sender='bot', content=f'Source for module {index}', institution=institution, metadata={'sources': [_material_payload(material, number=1)]})
        self.client.force_login(student)
        for index in range(2):
            page = self.client.get(reverse('chatbot:chat'), {'course': courses[index].pk})
            self.assertContains(page, '<iframe')
            self.assertContains(page, materials[index].preview_url)
            self.assertNotContains(page, materials[1 - index].preview_url)
        # Selecting module B does not revoke access to module A's saved iframe.
        for material in materials[:2]:
            response = self.client.get(material.preview_url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'application/pdf')
            response.close()
        self.assertEqual(self.client.get(materials[2].preview_url).status_code, 404)
