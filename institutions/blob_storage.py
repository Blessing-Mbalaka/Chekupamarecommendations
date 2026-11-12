"""Private blobs keep authenticated, same-origin application URLs."""
from azure.storage.blob import BlobServiceClient
from django.urls import reverse
from storages.backends.azure_storage import AzureStorage
import posixpath
import uuid


class PrivateMaterialAzureStorage(AzureStorage):
    def get_available_name(self, name, max_length=None):
        # Separate uploads must not race on the same lecturer-supplied filename.
        directory, filename = posixpath.split(name.replace('\\', '/'))
        unique_name = posixpath.join(directory, f'{uuid.uuid4().hex}-{filename}')
        return super().get_available_name(unique_name, max_length=max_length)

    def _get_service_client(self):
        if self.connection_string is not None:
            return BlobServiceClient.from_connection_string(self.connection_string, **self.client_options)
        return super()._get_service_client()

    def url(self, name, expire=None, parameters=None, mode='r'):
        # Never persist expiring SAS URLs or expose private blob endpoints in UI.
        return reverse('protected_media', kwargs={'path': self._get_valid_path(name)})
