import io
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from azure.core.exceptions import ResourceNotFoundError, ServiceRequestError
from django.test import SimpleTestCase
from django.urls import reverse
from institutions.blob_storage import PrivateMaterialAzureStorage
from institutions.file_responses import material_file_response


class FakeMaterial:
    def __init__(self):
        self.file = io.BytesIO(b'%PDF-1.4\n%%EOF')
        self.file.name = 'institutions/1/modules/1/materials/notes.pdf'
        self.file.open = lambda mode: self.file


class BlobMediaTests(SimpleTestCase):
    def test_parallel_same_filename_uploads_receive_distinct_blob_names(self):
        storage = PrivateMaterialAzureStorage(account_name='test', azure_container='private')
        with patch.object(storage, 'exists', return_value=False):
            with ThreadPoolExecutor(max_workers=8) as executor:
                names = list(executor.map(lambda _: storage.get_available_name('institutions/1/modules/1/materials/notes.pdf', max_length=100), range(8)))
        self.assertEqual(len(set(names)), 8)
        self.assertTrue(all(len(name) <= 100 and name.endswith('.pdf') for name in names))

    def test_private_urls_use_authenticated_application_route_without_sas(self):
        storage = PrivateMaterialAzureStorage(account_name='test', azure_container='private')
        name = 'institutions/1/modules/1/materials/lecture notes.pdf'
        url = storage.url(name, expire=600)
        self.assertEqual(url, reverse('protected_media', kwargs={'path': name}))
        self.assertNotIn('sig=', url)
        self.assertNotIn('blob.core.windows.net', url)

    def test_pdf_response_is_inline_and_same_origin(self):
        response = material_file_response(FakeMaterial())
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response['Content-Disposition'].startswith('inline;'))
        self.assertEqual(response['Content-Security-Policy'], "frame-ancestors 'self'")
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        response.close()

    def test_missing_blob_becomes_not_found(self):
        from django.http import Http404
        material = FakeMaterial()
        material.file.open = lambda mode: (_ for _ in ()).throw(ResourceNotFoundError('missing'))
        with self.assertRaises(Http404):
            material_file_response(material)

    def test_blob_outage_is_retryable(self):
        material = FakeMaterial()
        material.file.open = lambda mode: (_ for _ in ()).throw(ServiceRequestError('unavailable'))
        response = material_file_response(material)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Retry-After'], '5')
