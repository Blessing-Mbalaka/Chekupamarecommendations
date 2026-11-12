# Local Docker test stack

This runs the Django app, its independent ingestion worker, PostgreSQL 17 and private Azurite blob storage together. Quizzes remain disabled for every role, including administration and background generation. This is a local test configuration, not a remote deployment.

## Verified on 12 November 2026

- All four services healthy; the initialization service completed with exit code 0.
- **96 regression tests passed inside a Linux Docker test container** against a separate PostgreSQL test database.
- Two simultaneous same-filename PDF uploads were accepted in **0.225 and 0.217 seconds**, produced distinct blobs, and were ingested by the separate worker with nonempty embeddings.
- Cross-container cache invalidation, private blobs, multiple-module PDF access and denial for unenrolled users passed.
- A real Ollama chat response contained PDF iframes, and saved chat history retained them. This example took **60.269 seconds**; it is a functional check, not a new capacity claim.
- Saved files and chat records survived an app/worker restart and a subsequent restart of **PostgreSQL, Azurite, web and worker together**.
- A pre-Docker PDF and its saved chat iframe still returned identical bytes after the switch.
- The running image uses a non-root user and contains no `.env`, `.env.docker`, Git metadata or wheel-cache files. Quizzes remain disabled.

Host evidence: `load-test-results/docker-smoke.json`. The Docker demo is [the saved module chat](http://127.0.0.1:8001/chatbot/?course=4), using institution `docker-check`, username `docker_student`, password `LocalLoadTest!2026`. Previous `loadtest` accounts remain available too.

## Start

From the project directory, create the ignored local environment file once:

```powershell
python scripts/prepare_docker_env.py
```

If the earlier Windows app and worker are running, stop those recorded processes first to release port 8001 and avoid competing workers:

```powershell
.\scripts\stop_local_runtime.ps1
```

Build and start:

```powershell
docker compose --env-file .env.docker -f compose.local.yml up -d --build --wait
```

Open [the application](http://127.0.0.1:8001/). Existing local PostgreSQL and Azurite volumes are reused, including the earlier test accounts and materials. A fresh installation starts with an empty application database; create an administrator or run the integration check below to add synthetic accounts.

The one-shot `init` service migrates the database and creates the private blob container before `web` and `worker` start. `web` uses Gunicorn with one process and four request threads. App processes run as a non-root user with a read-only image; uploads are blobs, temporary files use `/tmp`, and the cross-process cache uses a shared named volume. Static assets are built into the image and served by WhiteNoise.

## Local models

Ollama remains on the host computer, using `http://host.docker.internal:11434/api`. It must already have `tinyllama:latest` and `nomic-embed-text:latest`. The address and model names are configurable in `.env.docker`. Containerizing the four application services does not change the earlier local inference capacity limits.

The local Docker profile disables paid cloud model calls, external academic discovery and outgoing email. It uses the existing small chat output/context budgets. Remote server model addresses, credentials, external discovery, email and HTTPS must be configured separately before deployment.

## End-to-end check

```powershell
docker compose --env-file .env.docker -f compose.local.yml exec -T web python manage.py smoke_local_stack
```

This uses real authenticated HTTP requests, CSRF, private blobs, database jobs, the separate worker, embeddings and a live model response. It checks two concurrent same-filename PDF uploads, cache invalidation across containers, multiple-module PDF access, denial for an unenrolled student, private blob access, static CSS, embedded PDFs in chat history, and disabled quiz routes/creation. It adds synthetic `docker-check` institution accounts with usernames `docker_lecturer`, `docker_student` and `docker_outside`, all using the local-only password `LocalLoadTest!2026`.

Evidence is saved at `/app/.cache/docker/smoke-latest.json` in the shared cache volume. To retain a host copy:

```powershell
docker compose --env-file .env.docker -f compose.local.yml cp web:/app/.cache/docker/smoke-latest.json load-test-results/docker-smoke.json
```

Check persistence through app and worker restarts:

```powershell
docker compose --env-file .env.docker -f compose.local.yml restart web worker
docker compose --env-file .env.docker -f compose.local.yml up -d --wait
docker compose --env-file .env.docker -f compose.local.yml exec -T web python manage.py smoke_local_stack --verify-existing
```

## Checks, logs and stopping

```powershell
docker compose --env-file .env.docker -f compose.local.yml ps -a
docker compose --env-file .env.docker -f compose.local.yml logs --tail=100 web worker init
docker compose --env-file .env.docker -f compose.local.yml exec -T web python manage.py check
docker compose --env-file .env.docker -f compose.local.yml stop
```

`init` should finish with exit code 0; web, worker, postgres and azurite should be healthy. The web health check verifies the database and blob container. The worker check verifies a recent heartbeat from that worker container; a job may be busy for up to 15 minutes before the heartbeat check becomes stale. Docker sends the worker a shutdown signal, and it finishes its current job when possible within the 180-second grace period. Interrupted active jobs are never silently requeued; after stopping the affected worker, use `recover_ingestion_job JOB_ID --worker-stopped`, then Retry in the jobs page.

Named volumes preserve database records, blob bytes and shared cache. `stop` and ordinary `down` preserve them. **Do not run `down -v` when those materials or accounts are needed.** Local files retained from the earlier storage-copy step are not included in the image. The `.env.docker` secret and dependency cache are not copied into the image either.

The optional `.docker-wheels/` directory is a build-time wheel cache. A checkout contains an empty marker, and the normal build downloads packages from PyPI. Preloaded compatible Linux wheels can accelerate a slow connection; they are mounted only during installation and are excluded from the application image.

For isolated regression tests, the test override allows temporary test files in an ephemeral container without changing the running web service:

```powershell
docker compose --env-file .env.docker -f compose.local.yml -f compose.test.yml run --rm --no-deps -e DJANGO_SETTINGS_MODULE=config.test_settings web python manage.py test core.tests_manage core.test_stack_health chatbot.tests chatbot.test_concurrency chatbot.test_module_pdf_access ingestion.test_jobs ingestion.test_worker_health ingestion.test_vector_store institutions.tests institutions.test_blob_storage learning.test_quiz_disabled --noinput
```

This uses a separate temporary PostgreSQL test database. The test settings can exercise dormant code, but the running app's Docker settings always keep quizzes disabled.

## Before the remote server

Use server-specific secrets, domain names, HTTPS, database credentials and an inference endpoint. Azurite is the emulator for this test; production Azure Blob Storage needs its own endpoint and authentication. Back up PostgreSQL and blob data and test restoration. Repeat mixed upload/chat measurements on the intended hardware before choosing capacity limits. The local Compose file deliberately binds service ports to loopback and uses development-only storage/database credentials.
