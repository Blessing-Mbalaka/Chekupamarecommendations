"""Create a local-only Docker environment file without printing its secret."""
from pathlib import Path
import secrets

target = Path(__file__).resolve().parents[1] / '.env.docker'
if target.exists():
    print('Existing .env.docker retained.')
else:
    target.write_text(
        'DJANGO_SECRET_KEY=' + secrets.token_urlsafe(48) + '\n'
        'DOCKER_WEB_PORT=8001\n'
        'OLLAMA_BASE_URL=http://host.docker.internal:11434/api\n'
        'OLLAMA_TEXT_MODEL=tinyllama:latest\n'
        'OLLAMA_EMBED_MODEL=nomic-embed-text:latest\n', encoding='utf-8'
    )
    print('Created .env.docker for local container testing. Secret was not printed.')
