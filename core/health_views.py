import logging
from django.conf import settings
from django.core.files.storage import storages
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


@require_GET
def stack_readiness_view(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        if settings.MATERIAL_STORAGE == 'azure':
            storages['default'].client.get_container_properties()
        if getattr(settings, 'LOCAL_DOCKER_STACK', False) and settings.QUIZZES_ENABLED:
            raise RuntimeError('Quizzes must remain disabled in the local stack.')
    except Exception:
        logger.exception('Stack readiness check failed')
        return JsonResponse({'status': 'unavailable'}, status=503)
    return JsonResponse({'status': 'ready', 'quizzes_enabled': settings.QUIZZES_ENABLED})
