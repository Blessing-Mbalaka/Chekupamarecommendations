"""No database, credentials or services needed to collect static assets."""
from .settings import *  # noqa: F403
STORAGES['staticfiles'] = {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'}
