import time
from unittest.mock import patch
from django.core.cache import cache
from django.test import SimpleTestCase
from ingestion.services.worker_health import heartbeat, heartbeat_key, worker_is_recent


class WorkerHeartbeatTests(SimpleTestCase):
    def setUp(self):
        cache.delete(heartbeat_key())

    def test_missing_and_stale_heartbeat_are_unhealthy(self):
        self.assertFalse(worker_is_recent())
        now = time.time()
        with patch('ingestion.services.worker_health.time.time', return_value=now):
            heartbeat()
            self.assertTrue(worker_is_recent())
        with patch('ingestion.services.worker_health.time.time', return_value=now + 901):
            self.assertFalse(worker_is_recent())
