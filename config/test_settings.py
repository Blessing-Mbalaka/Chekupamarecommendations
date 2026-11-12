"""Isolated, deterministic settings for local automated tests only."""
import os

os.environ['GEMINI_API_KEY'] = ''
os.environ['MATERIAL_STORAGE'] = 'filesystem'
os.environ['OLLAMA_BASE_URL'] = 'http://127.0.0.1:1/api'
os.environ['OLLAMA_TAGS_TIMEOUT_SECONDS'] = '0.1'
os.environ['OLLAMA_TEXT_TIMEOUT_SECONDS'] = '0.1'
os.environ['OLLAMA_EMBED_TIMEOUT_SECONDS'] = '0.1'
from .settings import *  # noqa: F403

PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
# Most deterministic tests deliberately run without any embedding provider.
# The strict semantic-readiness failure path is covered separately.
INGESTION_REQUIRE_EMBEDDINGS = False
# Keep dormant quiz logic testable; withdrawal checks override this to False.
QUIZZES_ENABLED = True
