import socket
import time
from django.core.cache import cache


def heartbeat_key():
    return 'ingestion-worker-heartbeat:' + socket.gethostname()


def heartbeat():
    cache.set(heartbeat_key(), time.time(), timeout=1800)


def worker_is_recent():
    last_seen = cache.get(heartbeat_key())
    return isinstance(last_seen, (int, float)) and 0 <= time.time() - last_seen < 900
