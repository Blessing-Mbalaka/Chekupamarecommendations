"""VPS staging profile: host PostgreSQL and private Azurite."""
from .settings import *  # noqa: F403

VPS_DOCKER_STACK = True
DEBUG = False
QUIZZES_ENABLED = False
CHAT_ACADEMIC_DISCOVERY_ENABLED = False
STORAGES['staticfiles'] = {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'}
