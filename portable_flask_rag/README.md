# Portable Learning RAG Flask App

This ZIP is a standalone, module-scoped retrieval application derived from the validated content in the Learning Navigator project. It does **not** include the Django database, user accounts, student profiles, chat history, API keys, or other private records.

The packaged catalog contains:

- every current module with validated indexed content;
- validated material metadata and source links;
- the 430 indexed text chunks used by the original RAG;
- two clearly labelled metadata-derived retrieval records for validated materials that had no formal chunk rows;
- the original 768-dimensional Nomic embeddings;
- deterministic 384-dimensional local embeddings for key-free operation.

## Quick start on Windows

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python run.py
```

Open <http://127.0.0.1:5000>.

On macOS or Linux, activate the environment with `source .venv/bin/activate` instead.

## Operating modes

`BOT_PROVIDER=extractive` is the safe default. It returns short excerpts with source labels and makes no external API request.

- `extractive`: key-free, quickest, and entirely local.
- `ollama`: sends only the bounded question and retrieved excerpts to the configured local Ollama server.
- `gemini`: sends only the bounded question and retrieved excerpts to Gemini; requires `GEMINI_API_KEY`.
- `auto`: tries Gemini, then Ollama, then falls back to extractive output.

For query embeddings, `BOT_EMBEDDING_PROVIDER=auto` first tries the packaged Nomic model through Ollama. If it is unavailable, the app automatically uses the packaged local feature-hashing vectors. Set it to `local` to prevent all embedding network calls.

## How a request moves through the app

```text
Student question + selected module
                |
                v
      input and scope validation
                |
                v
  cached local/Ollama query embedding
                |
                v
 BM25 lexical score + cosine similarity
                |
                v
 weighted hybrid score + MMR diversification
                |
                v
 token-budgeted source context
                |
                v
 extractive / Ollama / Gemini grounded answer
                |
                v
 answer + numbered passages + timing diagnostics
```

Retrieval never searches across modules. The selected module is required by both `/api/search` and `/api/chat`.

## Performance modules

- `learning_bot/bot_speed.py`: TTL/LRU caches, stage timings, and transparent token-budget approximation.
- `learning_bot/bot_embedding.py`: cached Ollama Nomic query embeddings and a deterministic offline fallback.
- `learning_bot/bot_configs.py`: all server, provider, retrieval-weight, timeout, cache, and token settings.
- `learning_bot/retrieval.py`: BM25, cosine similarity, weighted hybrid ranking, material limits, and MMR diversification.
- `learning_bot/generation.py`: bounded grounded-answer calls and extractive fallback.

The content index is loaded and tokenized once at process startup. Query embeddings and completed searches are cached for five minutes by default. Only the top passages enter the generation prompt, and they are clipped to `BOT_CONTEXT_TOKEN_BUDGET`.

## API

### Health and index summary

```http
GET /api/health
```

### Retrieve passages

```http
POST /api/search
Content-Type: application/json

{"module_id": 2, "query": "How do feedback loops affect behaviour?"}
```

### Retrieve and answer

```http
POST /api/chat
Content-Type: application/json

{"module_id": 2, "query": "How do feedback loops affect behaviour?"}
```

Both endpoints return the ranked passages and retrieval diagnostics. `/api/chat` additionally returns the answer provider and estimated prompt/token budgets.

## Verification

```powershell
python -m unittest discover -s tests -v
```

## Deployment notes

- Replace `FLASK_SECRET_KEY` before a public deployment.
- Put the app behind a production WSGI server and HTTPS reverse proxy for public use.
- Keep `.env` out of source control and shared ZIP files.
- Review institutional permission and copyright before redistributing extracted course content.
- Local feature hashing is a compact portability fallback, not a claim of deep semantic equivalence to Nomic. For the original vector space, run Ollama with `nomic-embed-text`.

