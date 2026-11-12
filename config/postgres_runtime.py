"""Loopback-only local capacity-test profile with real Ollama inference."""
import os

# Explicit local values avoid accidentally benchmarking a remote paid provider.
os.environ['GEMINI_API_KEY'] = ''
os.environ['OLLAMA_BASE_URL'] = 'http://127.0.0.1:11434/api'
os.environ['OLLAMA_TEXT_MODEL'] = 'tinyllama:latest'
os.environ['OLLAMA_FAST_TEXT_MODEL'] = 'tinyllama:latest'
os.environ['OLLAMA_EMBED_MODEL'] = 'nomic-embed-text:latest'
os.environ['OLLAMA_TEXT_TIMEOUT_SECONDS'] = '90'
os.environ['OLLAMA_EMBED_TIMEOUT_SECONDS'] = '30'
os.environ['OLLAMA_NUM_PREDICT'] = '120'
os.environ['OLLAMA_KEEP_ALIVE'] = '30s'
os.environ['DB_POOL_MAX_SIZE'] = '16'
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')

from .postgres_local import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ['127.0.0.1', 'localhost', 'testserver']
CHAT_ACADEMIC_DISCOVERY_ENABLED = False
# TinyLlama has a 2k-token context window. Leave room for instructions and output.
CHAT_CONTEXT_CHARACTER_LIMIT = 2400
QUIZ_OLLAMA_MODEL = 'llama3.2:1b'
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
CACHES['default']['LOCATION'] = str(BASE_DIR / '.cache' / 'local-capacity')
