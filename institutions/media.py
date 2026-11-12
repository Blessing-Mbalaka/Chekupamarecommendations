from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.views.decorators.clickjacking import xframe_options_exempt
from learning.models import Material
from .file_responses import material_file_response

@login_required
@xframe_options_exempt
def protected_media(request, path):
    material = Material.objects.filter(file=path).first()
    if not material or (not material.is_validated and request.user.role not in {'admin', 'lecturer'} and not request.user.is_superuser):
        raise Http404('File not available.')
    return material_file_response(material)
