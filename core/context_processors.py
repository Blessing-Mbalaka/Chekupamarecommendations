from django.conf import settings


def feature_flags(request):
    return {'quizzes_enabled': getattr(settings, 'QUIZZES_ENABLED', False)}
