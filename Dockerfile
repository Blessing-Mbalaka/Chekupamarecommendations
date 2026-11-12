FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /app
COPY requirements.txt requirements-docker.txt ./
RUN --mount=type=bind,source=.docker-wheels,target=/wheels \
    set -- /wheels/*.whl; \
    if [ -f "$1" ]; then pip install --no-cache-dir "$@" -r requirements-docker.txt; \
    else pip install --no-cache-dir -r requirements-docker.txt; fi
RUN pip check
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --create-home app
COPY --chown=app:app manage.py ./
COPY --chown=app:app config/ config/
COPY --chown=app:app accounts/ accounts/
COPY --chown=app:app institutions/ institutions/
COPY --chown=app:app core/ core/
COPY --chown=app:app learning/ learning/
COPY --chown=app:app ingestion/ ingestion/
COPY --chown=app:app chatbot/ chatbot/
COPY --chown=app:app recommendations/ recommendations/
COPY --chown=app:app analytics_app/ analytics_app/
COPY --chown=app:app templates/ templates/
COPY --chown=app:app static/ static/
RUN mkdir -p /app/.cache/docker /app/staticfiles && chown -R app:app /app
USER app
RUN DJANGO_SECRET_KEY=build-only-static-assets-not-a-runtime-secret \
    DJANGO_SETTINGS_MODULE=config.container_build python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind=0.0.0.0:8000", "--workers=1", "--threads=4", "--timeout=120", "--graceful-timeout=120", "--access-logfile=-", "--error-logfile=-"]
