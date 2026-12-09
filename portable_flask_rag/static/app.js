const form = document.querySelector("#query-form");
const searchOnly = document.querySelector("#search-only");
const answerPanel = document.querySelector("#answer-panel");
const sourcesPanel = document.querySelector("#sources-panel");
const answerNode = document.querySelector("#answer");
const sourcesNode = document.querySelector("#sources");
const metricsNode = document.querySelector("#metrics");
const providerNode = document.querySelector("#provider");
const statusNode = document.querySelector("#status");
const countNode = document.querySelector("#result-count");

function setBusy(busy) {
  form.querySelectorAll("button, select, textarea").forEach((item) => item.disabled = busy);
  statusNode.textContent = busy ? "Retrieving…" : "Index ready";
  statusNode.classList.toggle("busy", busy);
}

function payload() {
  return {
    module_id: Number(document.querySelector("#module").value),
    query: document.querySelector("#query").value.trim(),
  };
}

function renderSources(sources) {
  sourcesNode.replaceChildren();
  countNode.textContent = `${sources.length} passage${sources.length === 1 ? "" : "s"}`;
  for (const source of sources) {
    const article = document.createElement("article");
    article.className = "source";
    const heading = document.createElement("div");
    heading.className = "source-heading";
    const title = document.createElement("h3");
    title.textContent = `[Source ${source.rank}] ${source.title}`;
    const score = document.createElement("span");
    score.className = "score";
    score.textContent = `hybrid ${source.score.toFixed(3)}`;
    heading.append(title, score);
    const excerpt = document.createElement("p");
    excerpt.textContent = source.excerpt;
    const detail = document.createElement("p");
    detail.className = "source-detail";
    detail.textContent = [source.topic, source.section_title, source.page_number ? `page ${source.page_number}` : ""]
      .filter(Boolean).join(" · ");
    article.append(heading, excerpt, detail);
    if (source.source_url) {
      const link = document.createElement("a");
      link.href = source.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "Open source";
      article.append(link);
    }
    sourcesNode.append(article);
  }
  sourcesPanel.classList.remove("hidden");
}

function renderDiagnostics(data) {
  const d = data.diagnostics;
  const answer = data.answer || {};
  metricsNode.textContent = [
    `${d.latency_ms} ms`,
    d.cache_hit ? "cache hit" : "fresh retrieval",
    answer.estimated_prompt_tokens ? `~${answer.estimated_prompt_tokens} prompt tokens` : "",
    answer.output_token_budget ? `${answer.output_token_budget} max output tokens` : "",
    `${d.chunks} packaged chunks`,
  ].filter(Boolean).join(" · ");
}

async function submit(mode) {
  const body = payload();
  if (!body.query) return;
  setBusy(true);
  answerPanel.classList.add("hidden");
  sourcesPanel.classList.add("hidden");
  try {
    const response = await fetch(mode === "chat" ? "/api/chat" : "/api/search", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Request failed");
    const sources = data.sources || data.results || [];
    renderSources(sources);
    renderDiagnostics(data);
    if (data.answer) {
      answerNode.textContent = data.answer.text;
      providerNode.textContent = data.answer.provider;
      answerPanel.classList.remove("hidden");
    }
  } catch (error) {
    answerNode.textContent = error.message;
    providerNode.textContent = "error";
    answerPanel.classList.remove("hidden");
  } finally {
    setBusy(false);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  submit("chat");
});
searchOnly.addEventListener("click", () => submit("search"));

fetch("/api/health")
  .then((response) => response.json())
  .then((data) => {
    statusNode.textContent = `${data.modules} modules · ${data.chunks} chunks ready`;
  })
  .catch(() => statusNode.textContent = "Index unavailable");

