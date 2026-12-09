from __future__ import annotations

import unittest
from pathlib import Path

from learning_bot import BotSettings, create_app
from learning_bot.bot_embedding import local_embedding


ROOT = Path(__file__).resolve().parents[1]


def settings(**overrides):
    values = {
        "package_root": ROOT,
        "content_path": ROOT / "content" / "catalog.json.gz",
        "provider": "extractive",
        "embedding_provider": "local",
    }
    values.update(overrides)
    return BotSettings(**values)


class EmbeddingTests(unittest.TestCase):
    def test_local_embedding_is_deterministic_and_normalized(self):
        first = local_embedding("feedback loops and system behaviour", 64)
        second = local_embedding("feedback loops and system behaviour", 64)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        self.assertAlmostEqual(sum(value * value for value in first), 1.0, places=6)


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(settings())
        cls.client = cls.app.test_client()

    def test_health_reports_packaged_modules_and_chunks(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["modules"], 2)
        self.assertEqual(body["materials"], 7)
        self.assertEqual(body["chunks"], 432)
        self.assertEqual(body["original_chunks"], 430)
        self.assertEqual(body["metadata_derived_chunks"], 2)

    def test_basic_retrieval_page_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Learning content assistant", response.data)
        self.assertIn(b"SYS101", response.data)

    def test_feedback_loop_query_returns_only_selected_module(self):
        response = self.client.post(
            "/api/search",
            json={"module_id": 2, "query": "feedback loops system behaviour"},
        )
        self.assertEqual(response.status_code, 200)
        results = response.get_json()["results"]
        self.assertTrue(results)
        self.assertTrue(all(result["module_id"] == 2 for result in results))
        self.assertTrue(any("feedback" in result["excerpt"].lower() for result in results))

    def test_chat_returns_sources_and_token_diagnostics(self):
        response = self.client.post(
            "/api/chat",
            json={"module_id": 1, "query": "What physics lecture notes are indexed?"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["answer"]["provider"], "extractive")
        self.assertGreaterEqual(body["answer"]["output_token_budget"], 1)
        self.assertTrue(body["sources"])

    def test_unknown_module_is_rejected(self):
        response = self.client.post(
            "/api/chat",
            json={"module_id": 9999, "query": "test"},
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()

