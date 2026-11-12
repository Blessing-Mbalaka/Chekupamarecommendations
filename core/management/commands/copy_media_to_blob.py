"""Copy and verify file bytes without changing material IDs or stored names."""
import hashlib
import json
import mimetypes
from pathlib import Path

from azure.core.exceptions import ResourceExistsError
from azure.storage.blob import ContentSettings
from django.conf import settings
from django.core.files.storage import FileSystemStorage, storages
from django.core.management.base import BaseCommand, CommandError
from institutions.blob_storage import PrivateMaterialAzureStorage
from learning.models import Material


def digest(stream):
    checksum = hashlib.sha256()
    for block in iter(lambda: stream.read(512 * 1024), b''):
        checksum.update(block)
    return checksum.hexdigest()


class Command(BaseCommand):
    help = 'Copy referenced local media into the configured private blob container, verifying SHA-256. Local originals are retained.'

    def add_arguments(self, parser):
        parser.add_argument('--create-container', action='store_true')

    def handle(self, *args, **options):
        target = storages['default']
        if not isinstance(target, PrivateMaterialAzureStorage):
            raise CommandError('Select an Azure/Azurite storage settings profile first.')
        if options['create_container']:
            try:
                target.client.create_container()  # No public access: private by default.
            except ResourceExistsError:
                pass
        policy = target.client.get_container_access_policy()
        if policy.get('public_access'):
            raise CommandError('The target container must be private.')
        source = FileSystemStorage(location=settings.MEDIA_ROOT)
        names = Material.all_institutions.exclude(file='').order_by('file').values_list('file', flat=True).distinct()
        manifest = []
        for name in names.iterator(chunk_size=100):
            blob = target.client.get_blob_client(target._get_valid_path(name))
            if not source.exists(name):
                if not blob.exists():
                    raise CommandError(f'File is missing from both local and blob storage: {name}. No original files or database paths were changed.')
                checksum = hashlib.sha256()
                for block in blob.download_blob(max_concurrency=1).chunks():
                    checksum.update(block)
                manifest.append({'name': name, 'sha256': checksum.hexdigest(), 'uploaded': False, 'verified_against_local': False})
                continue
            with source.open(name, 'rb') as local:
                expected = digest(local)
                local.seek(0)
                uploaded = False
                if not blob.exists():
                    blob.upload_blob(local, overwrite=False, max_concurrency=1, content_settings=ContentSettings(content_type=mimetypes.guess_type(name)[0] or 'application/octet-stream'))
                    uploaded = True
            actual = hashlib.sha256()
            for block in blob.download_blob(max_concurrency=1).chunks():
                actual.update(block)
            if actual.hexdigest() != expected:
                raise CommandError(f'Blob verification failed for {name}; existing blobs were not overwritten.')
            manifest.append({'name': name, 'sha256': expected, 'uploaded': uploaded, 'verified_against_local': True})
        output = Path(settings.BASE_DIR) / '.uat' / 'materials-blob-copy.json'
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        self.stdout.write(f'Checked {len(manifest)} private blobs; {sum(row["uploaded"] for row in manifest)} copied; {sum(row["verified_against_local"] for row in manifest)} verified against local originals. Blob-only uploads retained. Local originals and database names unchanged. Manifest: {output}')
