# Bot answer relevance and VPS verification

The fix changes both synchronous and streamed chat:

- FAQ answers require the same question (case and punctuation ignored), the same module and generation profile, current indexed content, and approved sources. Old semantic FAQ entries are ignored automatically; a definition cannot reuse a similar hospital assignment answer.
- Answer cache keys include actual source text, instructions, model and generation options. Editing sources or changing provider/model bypasses old answers.
- TinyLlama receives at most 2,400 source characters, a short conversation history, and the question after the excerpts. Its Ollama context window is explicit (`OLLAMA_NUM_CTX`, default 2,048).
- Instructions ask the model to carry out the student's task directly using citations. A short named topic does not inherit a previous unrelated question.
- Failed or incomplete streams are not cached. A model outage is labelled as unavailable rather than presenting a copied passage as a generated answer.
- Gemini text and embedding failures have separate cooldowns. Error logs identify the operation, error type, HTTP status and model without printing keys or authenticated URLs.

## Configuration

The running VPS container reads `.env.vps`, not the workstation's `.env`. A locally configured key does not establish whether the VPS has that key or whether the account can call the model.

Set real secrets privately on the VPS. Suggested TinyLlama values:

```dotenv
CHAT_TEXT_PROVIDER=ollama
CHAT_CONTEXT_CHARACTER_LIMIT=2400
OLLAMA_NUM_CTX=2048
OLLAMA_NUM_PREDICT=300
OLLAMA_TEXT_TIMEOUT_SECONDS=90
GEMINI_API_KEY=<your real key, only in the private environment file>
GEMINI_TEXT_MODEL=gemini-3.6-flash
GEMINI_TEXT_TIMEOUT_SECONDS=30
```

`CHAT_TEXT_PROVIDER=ollama` keeps chat on the local model even with a Gemini key present. `gemini` uses Gemini only; `auto` tries Gemini then Ollama. The diagnostic command overrides this selection temporarily for each comparison and never silently substitutes Ollama for a failed Gemini answer. Embedding selection remains unchanged.

After transferring the updated code to the existing VPS checkout, rebuild and recreate only the application services from that directory:

```bash
docker compose --env-file .env.vps -f compose.vps.yml up -d --build recommendation-web recommendation-worker
docker compose --env-file .env.vps -f compose.vps.yml ps
```

This does not require database migrations or deleting cache/data volumes. Environment changes require recreating containers; a restart alone preserves the old container environment.

## Compare fresh answers on the server

Use the appropriate institution slug and module code (the local dataset uses `jbs` and `SYS101`):

```bash
docker compose --env-file .env.vps -f compose.vps.yml exec -T recommendation-web python manage.py diagnose_chat --institution jbs --course SYS101 --provider all --query "What is a causal loop diagram?"
```

The JSON output includes whether a Gemini key is set (never its value), installed Ollama models, configured model names and budgets, retrieved excerpts, fresh answers, actual backends and latency. It bypasses both answer caches and disables external discovery. It does not create chat messages, recommendations or question analytics. Normal retrieval caches and provider calls are still used.

Repeat with:

- `Explain reinforcing and balancing feedback loops with an example.`
- `Develop a causal loop diagram for hospital diagnostic underutilisation.`
- `How do feedback delays affect clinician trust in diagnostic results?`

Check that each answer addresses its own task, agrees with the supplied excerpts, and cites supporting sources. Gemini agreement is a comparison, not an independent accuracy score. No accuracy percentage is claimed by this diagnostic.

If generation fails, inspect sanitized provider errors:

```bash
docker compose --env-file .env.vps -f compose.vps.yml logs --tail=100 recommendation-web
```

An HTTP 401/403 suggests credentials or access; 404 suggests model/endpoint availability; 429 suggests quota; 5xx suggests a provider failure. Connection errors and timeouts require checking network reachability and the inference endpoint. An installed model list without the configured text model is not sufficient for successful generation.

## Verification performed here

The regression suite tests definition-versus-assignment FAQ rejection, same-question reuse, source approval/revision changes, provider/model changes, prompt bounds, follow-up handling, generation outages, incomplete stream caching, and isolated Gemini failures.

The workstation's `.env` contains a nonempty Gemini key. A live check could not reach Gemini or local Ollama from this execution environment, and SSH to the VPS was denied. The production key, running model and live answer quality remain unverified until the server-side check succeeds.
