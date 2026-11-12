from functools import wraps
from django.conf import settings
from django.http import Http404


def quiz_route(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not getattr(settings, 'QUIZZES_ENABLED', False):
            raise Http404('Page not available.')
        return view(request, *args, **kwargs)
    return wrapped
