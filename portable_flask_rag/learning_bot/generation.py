from __future__ import annotations

import json
from urllib import error, parse, request

from .bot_configs import BotSettings
from .bot_speed import estimate_tokens, fit_context
from .retrieval import SearchResult


SYSTEM_INSTRUCTION = (
    "You are a retrieval-only learning assistant. Answer only from the supplied indexed excerpts. "
    "Cite factual statements as [Source N]. If the excerpts are insufficient, say so plainly. "
    "Do not invent sources, page numbers, or facts."
)


class AnswerGenerator:
    def __init__(self, *, settings: BotSettings):
        self.settings = settings

    def _context(self, query: str, results: list[SearchResult]) -> tuple[str, int]:
        blocks = [
            f"[Source {number}: {item.title}]\n{item.text}"
            for number, item in enumerate(results, start=1)
        ]
        fitted, used = fit_context(blocks, self.settings.context_token_budget)
        return f"Question: {query}\n\nIndexed excerpts:\n\n" + "\n\n".join(fitted), used

    def _ollama(self, prompt: str) -> str:
        payload = json.dumps(
            {
                "model": self.settings.ollama_text_model,
                "prompt": f"{SYSTEM_INSTRUCTION}\n\n{prompt}",
                "stream": False,
                "options": {"temperature": 0.2, "num_predict": self.settings.output_token_budget},
            }
        ).encode("utf-8")
        call = request.Request(
            f"{self.settings.ollama_base_url}/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(call, timeout=self.settings.request_timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8")).get("response", "").strip()

    def _gemini(self, prompt: str) -> str:
        if not self.settings.gemini_api_key:
            return ""
        model = parse.quote(self.settings.gemini_text_model, safe="-._")
        key = parse.quote(self.settings.gemini_api_key, safe="")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        payload = json.dumps(
            {
                "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "maxOutputTokens": self.settings.output_token_budget,
                },
            }
        ).encode("utf-8")
        call = request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with request.urlopen(call, timeout=self.settings.request_timeout_seconds) as response:
            data = json.loads(response.read().decode("utf-8"))
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return " ".join(part.get("text", "") for part in parts).strip()

    @staticmethod
    def _extractive(results: list[SearchResult]) -> str:
        if not results:
            return "The selected module's indexed library does not contain a matching passage."
        lines = ["The closest indexed material contains the following relevant passages:"]
        for number, item in enumerate(results[:3], start=1):
            excerpt = item.text.strip().replace("\n", " ")
            if len(excerpt) > 420:
                excerpt = excerpt[:420].rsplit(" ", 1)[0] + " …"
            lines.append(f"\n- {excerpt} [Source {number}]")
        lines.append("\nThis is an extractive response; inspect the cited sources before relying on it.")
        return "".join(lines)

    def answer(self, query: str, results: list[SearchResult]) -> dict:
        prompt, context_tokens = self._context(query, results)
        provider = self.settings.provider
        answer = ""
        used_provider = "extractive"
        try_order = [provider] if provider != "auto" else ["gemini", "ollama"]
        for candidate in try_order:
            try:
                if candidate == "gemini":
                    answer = self._gemini(prompt)
                elif candidate == "ollama":
                    answer = self._ollama(prompt)
            except (error.URLError, TimeoutError, ValueError, OSError):
                answer = ""
            if answer:
                used_provider = candidate
                break
        if not answer:
            answer = self._extractive(results)
        return {
            "text": answer,
            "provider": used_provider,
            "estimated_context_tokens": context_tokens,
            "estimated_prompt_tokens": estimate_tokens(SYSTEM_INSTRUCTION + prompt),
            "output_token_budget": self.settings.output_token_budget,
        }

