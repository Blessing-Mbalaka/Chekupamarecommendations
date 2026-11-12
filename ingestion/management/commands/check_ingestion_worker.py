from django.core.management.base import BaseCommand, CommandError
from ingestion.services.worker_health import worker_is_recent


class Command(BaseCommand):
    help = 'Check this container has a recent ingestion-worker heartbeat.'

    def handle(self, *args, **options):
        if not worker_is_recent():
            raise CommandError('Worker heartbeat missing or stale.')
