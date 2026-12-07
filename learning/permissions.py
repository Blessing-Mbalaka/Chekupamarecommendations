"""Material visibility for recommendations and review."""
from django.db.models import Q


def visible_suggestions(queryset, user=None):
    if not user or not user.is_authenticated:
        return queryset.filter(is_validated=True)
    if user.is_superuser or user.role == "admin":
        return queryset
    if user.role == "lecturer":
        return queryset.filter(Q(is_validated=True) | Q(course__lecturers=user)).distinct()
    return queryset.filter(is_validated=True)
