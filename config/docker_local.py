"""Explicit local Compose profile; all service addresses come from Compose."""
import os
from .settings import *  # noqa: F403

LOCAL_DOCKER_STACK = True
DEBUG = False
ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'web', 'testserver']
QUIZZES_ENABLED = False
CHAT_ACADEMIC_DISCOVERY_ENABLED = False
CHAT_CONTEXT_CHARACTER_LIMIT = 2400
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
STORAGES['staticfiles'] = {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'}
