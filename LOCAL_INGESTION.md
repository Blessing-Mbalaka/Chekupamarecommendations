# Local PostgreSQL and background ingestion

The app previously ran document extraction and embeddings inside the management upload request. Chat requests run independently and stream responses; retrieval uses existing semantic chunks with page/section metadata, JSON embeddings and a cached in-memory scoring corpus. This stage moves management file uploads and reindexing to a durable database queue. Discovery and transcript-fetch flows are unchanged.

## Run locally (PowerShell)

Use the project virtual environment (Django 5.2.1), not the system Python.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose -f compose.local.yml up -d --wait
.\.venv\Scripts\python.exe manage.py migrate --settings=config.postgres_local
.\.venv\Scripts\python.exe manage.py createsuperuser --settings=config.postgres_local
.\.venv\Scripts\python.exe manage.py runserver --settings=config.postgres_local
```

In another terminal:

```powershell
.\.venv\Scripts\python.exe manage.py run_ingestion_worker --settings=config.postgres_local
```

Open Manage materials > Background jobs (`/manage/jobs/`). Upload material and continue adding files. Queued, extracting, chunking, embedding, ready and failed states refresh every three seconds. Progress is stage-based, not a measured percentage. The initial browser upload still waits for the file transfer; extraction and embeddings run in the worker. One worker processes one document at a time; run additional worker processes for concurrent ingestion. PostgreSQL uses short row-lock transactions and skip-locked claims. Each process has a bounded connection pool (default maximum 5). Total database connections depend on process count.

A partial unique constraint prevents multiple active jobs per material. Retries create a new history record and atomically replace chunks on success. Existing chunks remain available if reindexing fails. Editing a material is blocked while its ingestion is active. Institution context is restored in workers, and lecturer job access is restricted to their own managed uploads. Failed-job details stay in worker logs; the UI shows a safe message.

## Existing SQLite data

The local PostgreSQL profile uses a new, isolated database and leaves SQLite and `.env` unchanged. Create representative test accounts/courses or migrate a backup explicitly. Do not point this profile at a remote production database. To copy existing data: stop local web/worker processes, back up `db.sqlite3` and `media`, export with Django dumpdata using the original settings (exclude contenttypes and auth.permission), migrate the empty PostgreSQL database, then loaddata using the PostgreSQL profile. Verify institution ownership, account counts, materials, chunks and file access before switching. Uploaded files remain in the existing media folder; database migration does not copy files.

## Interrupted workers

Jobs are not automatically requeued on a timer, preventing a slow worker from duplicating active work. If a worker crashes, stop that worker and recover its job explicitly:

```powershell
.\.venv\Scripts\python.exe manage.py recover_ingestion_job JOB_ID --worker-stopped --settings=config.postgres_local
```

Then use Retry on the jobs page. Never recover a job while its original worker is still running.

## Checks

```powershell
.\.venv\Scripts\python.exe manage.py test core.tests_manage ingestion.test_vector_store chatbot.tests --settings=config.test_settings --noinput
```

To run the same deterministic tests on PostgreSQL, set DB_ENGINE=postgresql, DB_NAME=recommendation_local, DB_USER=recommendation_local, DB_PASSWORD=local-development-only, DB_HOST=127.0.0.1 and DB_PORT=55432 in the terminal before running them. The local container user can create the temporary test database. No remote deployment, Azurite, or capacity claim is part of this stage.

## Verified results (12 November 2026)

- Local PostgreSQL 17 container started on 127.0.0.1:55432; all migrations applied successfully.
- 77 tests passed on SQLite, covering management, semantic chunking, chatbot behavior and institution boundaries.
- 53 tests passed on PostgreSQL, covering management uploads, background processing, retrieval after ingestion, chat behavior and concurrent job claiming.
- Four concurrent claimers claimed 12 queued jobs exactly once, with no duplicate claims. This verifies queue coordination, not end-to-end production throughput.
- Migration consistency and whitespace checks passed.
- Chat and embedding tests use deterministic local/fallback behavior; live model-provider capacity and answer quality were not load-tested.

The PostgreSQL container is left running. The web app and continuous ingestion worker are not started automatically; use the two terminals above. Existing SQLite data is not imported into the isolated PostgreSQL database. The new jobs-table migration was also applied to SQLite so the existing app can display jobs; existing records were preserved.

## Live local runtime and test accounts

The subsequent live test uses `config.postgres_runtime`, real local Ollama inference and embeddings, a 16-thread Waitress web server, one ingestion worker, and PostgreSQL. It binds only to `127.0.0.1:8001`. External academic discovery and Gemini are disabled in this local profile, and email uses an in-memory backend. Other application profiles retain their existing behavior.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-load.txt
docker compose -f compose.local.yml up -d --wait
.\.venv\Scripts\python.exe manage.py migrate --settings=config.postgres_runtime
.\.venv\Scripts\python.exe manage.py seed_load_test --settings=config.postgres_runtime
.\scripts\start_local_runtime.ps1
```

Open `http://127.0.0.1:8001/login/`. Institution code: **loadtest**. Local-only password for all synthetic accounts: **LocalLoadTest!2026**.

- Administrator: `load_admin_01`.
- Lecturers: `load_lecturer_01` through `load_lecturer_08`.
- Students: `load_student_01` through `load_student_64`.
- Modules: `LOAD-A` and `LOAD-B`. Their synthetic reservoir capacities differ (240 and 975 litres), allowing source isolation and basic answer checks.
- Jobs: `http://127.0.0.1:8001/manage/jobs/`.
- Logs and process IDs: `.uat/local-runtime/`. Stop the recorded app and worker with `scripts/stop_local_runtime.ps1`.

Fixture creation is restricted to the isolated local PostgreSQL database and is repeatable. The fixture accounts do not establish a user-capacity claim.

## Measured mixed workload: 12 November 2026

Hardware: Windows 11, 10 physical/16 logical CPU cores, 7.67 GiB RAM, shared with desktop applications and Docker. Model: `tinyllama:latest`; embeddings: `nomic-embed-text:latest`. Live requests were not mocked. The local profile limits generated output to 120 tokens and source context to 2,400 characters to fit the small model. The PostgreSQL pool is bounded at 16 connections per process. Authentication is real HTTP with CSRF and separate accounts, and its cost is excluded from steady-state request measurements.

Completed stages in `load-test-results/concurrency-f866961084.json`:

| Simultaneous chat users | Simultaneous lecturer uploads | Chat replies measured | Slowest chat response | Slowest upload acknowledgement | Last ingestion completion |
| --- | --- | --- | --- | --- | --- |
| 1 | 8 | 2 | 20.272 s | 0.355 s | 48.385 s |
| 2 | 8 | 4 | 43.087 s | 0.591 s | 60.326 s |
| 4 | 8 | 8 | 63.065 s | 0.733 s | 46.122 s |

Each lecturer uploaded a roughly 10 KB synthetic text document with 12 sections. Each chat user asked two distinct questions sequentially, with no think time. Unique question identifiers avoided answer-cache hits. There was one upload burst per stage. All 24 uploads extracted and produced chunks, but subsequent inspection found missing embeddings in two jobs at the two-user stage and three jobs at the four-user stage. The old readiness check incorrectly accepted fallback embeddings; this is now fixed and the affected local documents were queued for repair. All 14 chat streams completed and persisted replies, and every recorded source belonged to the student's module. The last-ingestion column measures elapsed time from job creation and includes queue waiting; historical completion times do not guarantee semantic readiness.

These are short tests with few samples, so the table shows observed maxima rather than a statistically established production percentile. The first one-user stage overlapped a deterministic regression run; the two- and four-user stages did not. An earlier four-upload baseline (`concurrency-6ef35c142b.json`, 8,000-character context) also completed, with slowest chat times of 18.529 seconds at one active user and 32.769 seconds at two.

Using the provisional targets of 30 seconds for a complete chat response and 5 seconds for upload acknowledgement, only the one-user stage met the latency targets. Even that is **not a production-capacity recommendation**: RAM has insufficient headroom, and this small model's answers are unreliable. Only 7 of the 14 answers in the eight-upload run included the expected numeric capacity. Source permissions passed, but source access alone does not guarantee an accurate answer.

CPU reached 100%, and available RAM fell to 9 MiB (99.9% RAM usage) during the four-user stage. The subsequent eight-user stress attempt lost its PostgreSQL connections and Docker's engine became unavailable; the jobs-page observer timed out too. This is consistent with host resource exhaustion, but the exact failure cause was not proven. No valid eight-user capacity figure was obtained. An earlier attempt at the eight-user stage also exposed a load-generator connection/barrier issue, which was corrected; it is not counted as an application failure.

Docker and PostgreSQL were restored without deleting the database volume. The single interrupted active job was explicitly marked failed after its original worker stopped and was requeued; pending uploads then finished. The local worker now retries transient database outages. Student retrieval caches now use an institution-wide revision so ingestion by a background worker invalidates already-warm student caches immediately. Simultaneous first chat requests now reuse a single session through a short per-user database lock.

The PostgreSQL regression suite passed all 82 tests before the final strict-embedding check, including parallel worker claims, parallel first chat requests, worker database recovery and cross-actor retrieval cache invalidation. The SQLite run passed with the two PostgreSQL-specific checks skipped. Migration consistency and whitespace checks passed.

A final small live run (`concurrency-572e5d383b.json`) uploaded TXT (10,153 bytes), PDF (12,362 bytes) and DOCX (37,116 bytes) simultaneously with one chat user. Upload acknowledgements were at most 0.269 seconds. All extracted text; two lacked embeddings under pressure. The two chat responses took 27.422 and 65.102 seconds, and RAM again approached 100%. This means even one active chat cannot reliably meet the 30-second target on this shared machine. The harness correctly stopped at its memory floor. Seven local documents across the runs were selected for semantic reprocessing after the idle text model was released.

Background ingestion now requires nonempty embeddings by default (`INGESTION_REQUIRE_EMBEDDINGS=True`). If the embedding provider is unavailable or overloaded, the job fails with a retryable service message before replacing existing chunks. Deterministic tests opt out except for the explicit strict-readiness regression. All 83 PostgreSQL regression tests passed after this final fix. The local text model now unloads after 30 seconds idle rather than being retained for 30 minutes; the measured runs above used the previous idle retention.

Final recovery verification: PostgreSQL healthy; app and worker running; **49 synthetic materials and 583 chunks with nonempty embeddings**; zero queued or active jobs; zero chunks missing embeddings. Nine failed job attempts remain as history, including interrupted and superseded embedding attempts. The last document succeeded on retry after competing tests finished. The authenticated jobs page rendered and its latest five status polls completed in 0.047-0.093 seconds. The eight-user outage is also recorded in `load-test-results/eight-user-incident.json`.

### Repeating a bounded measurement

```powershell
.\.venv\Scripts\python.exe -u manage.py test_local_concurrency --settings=config.postgres_runtime --levels=1,2,4 --turns=2 --uploads=8
```

Results are written under `load-test-results/` (ignored by Git). The default ramp stops on failed requests, an undrained ingestion queue, a chat latency target breach or available RAM below 256 MiB. `--continue-on-slo` permits exceeding the latency target but does not bypass the memory floor. `--file-format=mixed` exercises TXT, PDF and DOCX extraction. The local runner refuses remote URLs and non-local databases. `scripts/check_local_jobs.py` independently measures the authenticated jobs page and its polling endpoint.

### Readiness decision and Azurite

Eight concurrent small-file uploads are accepted through the background queue. Under mixed load, embedding generation also proved unreliable, so acceptance alone must not be presented as completed semantic ingestion. This machine does not demonstrate acceptable generative-chat capacity, even consistently at one active user. The next performance step is to isolate model inference from the web/database workload and repeat the same measurements on the intended server, with a model that also passes answer-quality checks. Larger documents, a large distinct corpus, long-running traffic, multiple app instances, live external discovery, and remote network latency still require tests.

Azurite remains the requested next storage stage. These measurements used the local filesystem; no Azure cloud resources were created. Repeat the upload, worker read, protected preview and chat tests against Azurite before making an Azure Blob Storage readiness claim. Moving files to the storage emulator will not, by itself, resolve the measured model-inference and host-memory limits.

## Azurite storage integration: completed locally

The local app and worker now run with **`config.azurite_local`**, using PostgreSQL and private Azurite blob storage. The earlier load measurements above used the filesystem; their performance conclusions remain separate from these storage checks. No Azure cloud account or cloud resource was used.

Azurite replaces the location of uploaded file bytes. Material records, ingestion jobs and chunk embeddings remain in PostgreSQL. PDFs continue to use stable, authenticated, same-origin app URLs (`/learning/materials/<id>/preview/` and `/media/...`) so saved chatbot iframes do not depend on expiring blob URLs. The same storage integration can use a real Azure connection string later, with separate production deployment and identity configuration.

### Start or restore the Azurite environment

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-load.txt
docker compose -f compose.local.yml up -d --wait
# For the first move, stop the recorded local app/worker before copying:
.\scripts\stop_local_runtime.ps1
.\.venv\Scripts\python.exe manage.py copy_media_to_blob --settings=config.azurite_local --create-container
.\scripts\start_local_runtime.ps1 -Settings config.azurite_local
```

The container is `materials-local`, served only on `127.0.0.1:10000`, with a named Docker volume for persistence and a 256 MiB container memory limit. Only the blob emulator runs; ingestion continues to use the existing PostgreSQL job queue. The published emulator key is confined to the explicit local profile. Static files remain local.

The copy command uploaded the original 49 referenced files, verified their SHA-256 checksums and retained every local original. Existing material IDs and stored file names were preserved, keeping old previews and chatbot source references valid. A repeat run verified the 49 local copies again, retained the new blob-only PDF, and copied zero files. Never delete the `azurite_local` Docker volume while it contains required materials. New uploads now go directly to blobs, so switching back to filesystem storage requires copying those newer blobs back first.

### Live storage and PDF checks

Evidence: `load-test-results/azurite-pdf-58a65203.json`.

- A new PDF uploaded through the normal lecturer form directly into Azurite, with no corresponding file written under local `media/`.
- The independent worker read it from blob storage, observed queued/extracting/chunking/embedding/ready stages and generated a real Ollama embedding.
- An authenticated student received byte-identical PDF data with inline disposition, `application/pdf`, and same-origin framing headers.
- A real Ollama chatbot response included the PDF iframe. It remained in the persisted chat history. The measured short example took 8.076 seconds; this single storage check does not revise the earlier capacity findings.
- Anonymous app access redirected to sign-in. A student outside the module received 404 for both preview and stored-copy URLs. Anonymous access to the underlying blob returned 403.
- After restarting Azurite, the same PDF checksum and saved chat iframe still worked.
- A student enrolled in two modules could switch to the other module and still open the first module's saved PDF. Each module's chat history stayed separate, and retrieval for the other module did not return the PDF's unique marker.
- Three simultaneous uploads using the same original PDF filename produced distinct, byte-identical blobs. The temporary test copies were removed. New upload names receive independent identifiers to avoid filename races.

The final combined PostgreSQL regression run passed **all 116 checks**, including multi-module PDF access, separate chat histories and collision-safe blob filenames. Storage errors return a retryable 503, and missing blobs return 404. Blob downloads spool beyond 512 KiB to temporary disk rather than retaining the whole file in memory.

### Open the PDF demo

Sign in at `http://127.0.0.1:8001/login/` using institution **loadtest**, student **load_student_01**, password **LocalLoadTest!2026**. Open `http://127.0.0.1:8001/chatbot/?course=3` to view the saved response with the Azurite-backed PDF. The module selector also includes the student's other module. PDF visibility follows current module enrollment; removing that enrollment revokes file access on the next request.

To rerun the live upload-to-chat check:

```powershell
.\.venv\Scripts\python.exe -u manage.py verify_azurite_media --settings=config.azurite_local
```

Reference implementation guidance: [django-storages Azure backend](https://django-storages.readthedocs.io/en/latest/backends/azure.html), [official Azurite documentation](https://github.com/Azure/Azurite/blob/main/README.md).

## Quizzes temporarily withdrawn

At the user's request on 12 November 2026, `QUIZZES_ENABLED = False` disables quizzes for every role. Navigation, dashboard actions, material-to-quiz buttons and guided-tour quiz links are hidden. Quiz pages and creation endpoints return 404, and quiz records are hidden and inaccessible in Django administration even for superusers. The worker does not claim quiz-generation jobs while disabled. Existing quiz records and code are retained; the unfinished quiz-generation work should receive further validation before any future reactivation. Material ingestion, Azurite PDF previews and the chatbot remain enabled.

## Current runtime: Docker

The app and ingestion worker now run in Docker with PostgreSQL and Azurite. The earlier Windows-host app and worker have been stopped. Existing database and blob volumes were retained, and quizzes remain disabled. See [DOCKER.md](DOCKER.md) for the current start/stop commands, test accounts, integrated smoke test and the 96 passing container regression checks. Ollama remains on the host computer. The application is still available at `http://127.0.0.1:8001/`.
