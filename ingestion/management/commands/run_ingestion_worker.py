import time
import signal
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, connection, connections, OperationalError, InterfaceError
from ingestion.services.jobs import claim_job, process_job
from learning.services.quiz_jobs import claim_quiz_job, process_quiz_job
from ingestion.services.worker_health import heartbeat


class Command(BaseCommand):
    help = "Process durable ingestion jobs; run multiple workers with PostgreSQL."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--poll", type=float, default=2)

    def handle(self, *args, **options):
        if connection.vendor != "postgresql" and not options["once"]:
            raise CommandError("Continuous workers require PostgreSQL. --once is available for SQLite development.")
        stopping = False

        def stop_after_current_job(*args):
            nonlocal stopping
            stopping = True

        previous_handler = signal.signal(signal.SIGTERM, stop_after_current_job)
        try:
            while not stopping:
                heartbeat()
                close_old_connections()
                try:
                    job = claim_job()
                    if job:
                        process_job(job)
                    else:
                        job = claim_quiz_job()
                        if job:
                            process_quiz_job(job)
                except (OperationalError, InterfaceError):
                    if options["once"]:
                        raise
                    connections.close_all()
                    self.stderr.write("Database unavailable; retrying. An interrupted active job may need recovery after the database returns.")
                    time.sleep(max(1, options["poll"]))
                    continue
                if options["once"]:
                    return
                if not job:
                    time.sleep(max(0.1, options["poll"]))
        except KeyboardInterrupt:
            self.stdout.write("Worker stopped. Check jobs interrupted during processing before restarting.")
        finally:
            signal.signal(signal.SIGTERM, previous_handler)
