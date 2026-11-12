"""Serve stored files with the same permissions and origin for either backend."""
from azure.core.exceptions import AzureError, ResourceNotFoundError
from django.http import FileResponse, Http404, HttpResponse


def material_file_response(material):
    opened = None
    is_pdf = material.file.name.lower().endswith('.pdf')
    try:
        opened = material.file.open('rb')
        response = FileResponse(
            opened,
            content_type='application/pdf' if is_pdf else None,
            as_attachment=not is_pdf,
            filename=material.file.name.rsplit('/', 1)[-1],
        )
    except (ResourceNotFoundError, OSError, ValueError):
        if opened:
            opened.close()
        raise Http404('File not available.')
    except AzureError:
        if opened:
            opened.close()
        response = HttpResponse('Document storage is temporarily unavailable. Please try again.', status=503)
        response['Retry-After'] = '5'
    response['Content-Security-Policy'] = "frame-ancestors 'self'"
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response
