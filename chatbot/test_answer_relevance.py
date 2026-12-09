from unittest.mock import patch
import json
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.conf import settings
from django.test import TestCase, override_settings

from accounts.models import User
from chatbot.models import ChatMessage, ChatSession
from chatbot.services.chat_engine import (
    _contextualized_retrieval_query, generate_bot_response, stream_bot_response,
)
from core.services.temp_functions.commonquestions import (
    COMMON_QUESTIONS_INDEX_CACHE_KEY, find_common_question,
)
from ingestion.models import ContentChunk
from ingestion.services.vector_store import _corpus_revision_key, invalidate_retrieval_cache
from learning.models import Course, Material
from recommendations.services.llm import chat_generation_signature


@override_settings(CHAT_ACADEMIC_DISCOVERY_ENABLED=False)
class AnswerRelevanceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user(username="answer-check")
        self.course = Course.objects.create(code="CLD101", title="Systems Thinking")
        self.material = Material.objects.create(
            course=self.course, title="Causal loop diagram notes", is_validated=True,
        )
        self.chunk = ContentChunk.objects.create(
            material=self.material, ordinal=0,
            text="A causal loop diagram represents causal relationships and feedback loops between system variables.",
        )
        self.session = ChatSession.objects.create(student=self.student, course=self.course)

    def message(self, text="What is a causal loop diagram?"):
        return ChatMessage.objects.create(session=self.session, sender="student", content=text)

    def faq(self, question="What is a causal loop diagram?"):
        entry = {
            "question": question, "course_id": self.course.pk,
            "corpus_revision": cache.get(_corpus_revision_key(), "initial"),
            "generation_signature": chat_generation_signature(),
            "embedding": [1.0, 0.0], "embedding_backend": "test",
            "payload": {"text": "Cached diagram answer", "metadata": {
                "grounded": True, "sources": [{"material_id": self.material.pk}],
            }},
        }
        cache.set("test-faq", entry)
        cache.set(COMMON_QUESTIONS_INDEX_CACHE_KEY, ["test-faq"])
        return entry

    @patch("core.services.temp_functions.commonquestions.embed_text", return_value=([1.0, 0.0], "test"))
    def test_definition_never_reuses_similar_assignment_answer(self, embed):
        self.faq("Develop individual causal loop diagrams for hospital diagnostic subsystems using Vensim")
        self.assertIsNone(find_common_question("What is a causal loop diagram?", course=self.course))
        embed.assert_not_called()

    def test_faq_preserves_negation(self):
        self.faq("Why is this a balancing loop?")
        self.assertIsNone(find_common_question("Why is this not a balancing loop?", course=self.course))

    def test_faq_rejected_after_source_revision(self):
        self.faq()
        self.assertIsNotNone(find_common_question("What is a causal loop diagram?", course=self.course))
        invalidate_retrieval_cache(self.course.pk)
        self.assertIsNone(find_common_question("What is a causal loop diagram?", course=self.course))

    def test_faq_rejected_after_model_change(self):
        self.faq()
        with patch("recommendations.services.llm.ollama.OLLAMA_TEXT_MODEL", "different-model"):
            self.assertIsNone(find_common_question("What is a causal loop diagram?", course=self.course))

    def test_faq_rejected_after_material_unapproved_without_reindex(self):
        self.faq()
        self.material.is_validated = False
        self.material.save(update_fields=["is_validated"])
        self.assertIsNone(find_common_question("What is a causal loop diagram?", course=self.course))

    def test_short_named_topic_does_not_inherit_previous_question(self):
        self.message("Explain hospital diagnostic governance failures")
        message = self.message("Causal loop diagram")
        self.assertEqual(_contextualized_retrieval_query(message.content, message), "Causal loop diagram")
        followup = self.message("Explain it further")
        self.assertIn("Causal loop diagram", _contextualized_retrieval_query(followup.content, followup))

    @patch("chatbot.services.chat_engine.generate_chat_text", return_value=("Fresh definition [Source 1]", "ollama"))
    def test_same_topic_faq_cannot_override_sync_or_stream_answer(self, generate):
        self.faq("Develop individual causal loop diagrams for hospital subsystems")
        sync = generate_bot_response(self.message())
        self.assertEqual(sync["text"], "Fresh definition [Source 1]")
        with override_settings(CHAT_ANSWER_CACHE_ENABLED=False), patch(
            "chatbot.services.chat_engine.generate_chat_text_stream",
            return_value=(iter(["Fresh streamed definition [Source 1]"]), "ollama"),
        ):
            events = list(stream_bot_response(self.message()))
        self.assertEqual(events[-1]["payload"]["text"], "Fresh streamed definition [Source 1]")
        self.assertNotEqual(events[-1]["payload"]["metadata"]["response_backend"], "faq-cache")

    @patch("chatbot.services.chat_engine.generate_chat_text", return_value=("Definition [Source 1]", "ollama"))
    def test_editing_source_in_place_invalidates_answer_cache(self, generate):
        generate_bot_response(self.message())
        self.chunk.text = "A causal loop diagram shows cause and effect links and reinforcing or balancing feedback loops."
        self.chunk.save(update_fields=["text"])
        generate_bot_response(self.message())
        self.assertEqual(generate.call_count, 2)

    @patch("chatbot.services.chat_engine.generate_chat_text", return_value=("Definition [Source 1]", "ollama"))
    def test_model_change_invalidates_answer_cache(self, generate):
        generate_bot_response(self.message())
        with patch("recommendations.services.llm.ollama.OLLAMA_TEXT_MODEL", "new-model"):
            generate_bot_response(self.message())
        self.assertEqual(generate.call_count, 2)

    @override_settings(CHAT_TEXT_PROVIDER="ollama", CHAT_CONTEXT_CHARACTER_LIMIT=8000)
    @patch("recommendations.services.ollama.OLLAMA_TEXT_MODEL", "tinyllama:latest")
    @patch("chatbot.services.chat_engine.generate_chat_text", return_value=("Definition [Source 1]", "ollama"))
    def test_tinyllama_prompt_keeps_question_after_bounded_sources(self, generate):
        self.chunk.text = self.chunk.text * 100
        self.chunk.save(update_fields=["text"])
        generate_bot_response(self.message())
        contents = generate.call_args.args[1]
        self.assertEqual(contents[-1], "Question: What is a causal loop diagram?")
        self.assertLess(len("\n".join(contents)), 2600)

    @patch("chatbot.services.chat_engine.generate_chat_text", return_value=("", "fallback"))
    def test_generation_outage_is_not_labelled_a_grounded_answer(self, generate):
        payload = generate_bot_response(self.message())
        self.assertEqual(payload["metadata"]["response_backend"], "inference-unavailable")
        self.assertFalse(payload["metadata"]["grounded"])
        self.assertIn("not a generated answer", payload["text"])

    def test_failed_stream_is_never_cached_as_completed_answer(self):
        def broken():
            yield "Incomplete definition"
            raise RuntimeError("Stream interrupted")

        with patch("chatbot.services.chat_engine.generate_chat_text_stream", return_value=(broken(), "ollama")):
            with self.assertRaises(RuntimeError):
                list(stream_bot_response(self.message()))
        with patch(
            "chatbot.services.chat_engine.generate_chat_text_stream",
            return_value=(iter(["Complete definition [Source 1]"]), "ollama"),
        ) as generate:
            events = list(stream_bot_response(self.message()))
        generate.assert_called_once()
        self.assertEqual(events[-1]["payload"]["text"], "Complete definition [Source 1]")

    @patch("recommendations.services.gemini.GEMINI_API_KEY", "private-test-key")
    @patch("recommendations.services.ollama.list_models", return_value=[])
    def test_diagnostic_uses_uncached_explicit_providers_without_saving_chats(self, models):
        from chatbot.management.commands import diagnose_chat

        observed = []

        def answer(*args, **kwargs):
            observed.append((settings.CHAT_TEXT_PROVIDER, settings.CHAT_ANSWER_CACHE_ENABLED, settings.CHAT_CONTEXT_CHARACTER_LIMIT))
            return {"text": "Fresh definition", "metadata": {"response_backend": settings.CHAT_TEXT_PROVIDER, "sources": []}}

        before = ChatMessage.objects.count()
        output = StringIO()
        with patch.object(diagnose_chat, "generate_grounded_response_for_query", side_effect=answer), patch(
            "ingestion.services.vector_store.embed_text", return_value=([], "disabled"),
        ):
            call_command("diagnose_chat", institution=self.course.institution.slug, course=self.course.code, provider="all", stdout=output)
        report = json.loads(output.getvalue())
        self.assertEqual([p for p, _, _ in observed], ["ollama", "gemini"])
        self.assertTrue(all(not enabled for _, enabled, _ in observed))
        self.assertEqual(observed[0][2], observed[1][2])
        self.assertEqual(ChatMessage.objects.count(), before)
        self.assertTrue(report["configuration"]["gemini_key_set"])
        self.assertNotIn("private-test-key", output.getvalue())
