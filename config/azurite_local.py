"""Local PostgreSQL + private Azurite blobs, with real local model inference."""
import os

os.environ['MATERIAL_STORAGE'] = 'azure'
os.environ['AZURE_STORAGE_CONTAINER'] = 'materials-local'
# Public emulator credentials, usable only against the loopback-only container.
os.environ['AZURE_STORAGE_CONNECTION_STRING'] = (
    'DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;'
    'AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;'
    'BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;'
)

from .postgres_runtime import *  # noqa: F403
