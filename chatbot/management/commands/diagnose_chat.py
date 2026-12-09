"""Read-only, uncached answer checks using the deployed application's configuration."""
import json
from time import monotonic

from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.test.utils import override_settings

from chatbot.services.chat_engine import generate_grounded_response_for_query
from chatbot.services.chat_engine import _context_character_limit
from ingestion.services.vector_store import retrieve_chunks
from institutions.models import Institution
from institutions.tenancy import institution_context
from learning.models import Course
from recommendations.services import gemini, ollama


class Command(BaseCommand):
    help = "Check model/key configuration and compare fresh module answers without saving chats."

    def add_arguments(self, parser):
        parser.add_argument("--institution", required=True, help="Institution slug")
        parser.add_argument("--course", required=True, help="Module code")
        parser.add_argument("--query", default="What is a causal loop diagram?")
        parser.add_argument("--provider", choices=["auto", "ollama", "gemini", "all"], default="all")

    def handle(self, *args, **options):
        try:
            institution = Institution.objects.get(slug=options["institution"], is_active=True)
        except Institution.DoesNotExist:
            raise CommandError("Choose an active institution slug.")
        with institution_context(institution):
            try:
                course = Course.objects.get(code=options["course"])
            except Course.DoesNotExist:
                raise CommandError("Module code not found in this institution.")
            report = {
                "institution": institution.slug,
                "course": course.code,
                "query": options["query"],
                "configuration": {
                    "settings_module": settings.SETTINGS_MODULE,
                    "gemini_key_set": bool(gemini.GEMINI_API_KEY),
                    "gemini_text_model": gemini.GEMINI_TEXT_MODEL,
                    "gemini_text_timeout_seconds": gemini.GEMINI_TEXT_TIMEOUT,
                    "gemini_embedding_model": gemini.GEMINI_EMBED_MODEL,
                    "ollama_text_model": ollama.OLLAMA_TEXT_MODEL,
                    "ollama_context_tokens": ollama.OLLAMA_NUM_CTX,
                    "ollama_output_tokens": ollama.OLLAMA_NUM_PREDICT,
                    "configured_provider": settings.CHAT_TEXT_PROVIDER,
                    "installed_ollama_models": [m.get("name") for m in ollama.list_models()],
                },
            }
            matches = retrieve_chunks(options["query"], course=course, limit=6)
            report["retrieval"] = [{
                "chunk_id": m["chunk"].pk,
                "material": m["material"].title,
                "semantic_score": m["semantic_score"],
                "bm25_score": m["bm25_score"],
                "excerpt": m["text"][:500],
            } for m in matches]
            providers = ["ollama", "gemini"] if options["provider"] == "all" else [options["provider"]]
            report["answers"] = []
            # Hold excerpts to the same budget for a meaningful provider comparison.
            with override_settings(CHAT_TEXT_PROVIDER="ollama"):
                comparison_context_limit = _context_character_limit()
            report["configuration"]["comparison_context_characters"] = comparison_context_limit
            for provider in providers:
                if provider == "gemini" and not gemini.GEMINI_API_KEY:
                    report["answers"].append({"provider": provider, "status": "key-missing"})
                    continue
                started = monotonic()
                with override_settings(
                    CHAT_TEXT_PROVIDER=provider, CHAT_ANSWER_CACHE_ENABLED=False,
                    CHAT_FAQ_CACHE_ENABLED=False, CHAT_ACADEMIC_DISCOVERY_ENABLED=False,
                    CHAT_CONTEXT_CHARACTER_LIMIT=comparison_context_limit,
                ):
                    payload = generate_grounded_response_for_query(
                        options["query"], course=course, use_faq_cache=False,
                    )
                report["answers"].append({
                    "provider": provider,
                    "seconds": round(monotonic() - started, 2),
                    "backend": payload["metadata"].get("response_backend"),
                    "text": payload["text"],
                    "sources": [s["title"] for s in payload["metadata"].get("sources", [])],
                })
            report["evaluation_note"] = (
                "Compare each answer with the excerpts for correctness, directness, and supported citations. "
                "A model response or a Gemini comparison is not an independently measured accuracy score."
            )
            self.stdout.write(json.dumps(report, indent=2))
