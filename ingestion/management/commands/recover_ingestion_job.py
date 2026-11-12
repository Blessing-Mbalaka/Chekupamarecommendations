from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from ingestion.models import IngestionJob


class Command(BaseCommand):
    help = "Mark an interrupted job failed after its worker has been stopped."

    def add_arguments(self, parser):
        parser.add_argument("job_id", type=int)
        parser.add_argument("--worker-stopped", action="store_true", required=True)

    def handle(self, *args, **options):
        count = IngestionJob.all_institutions.filter(pk=options["job_id"], status__in=["extracting", "chunking", "embedding"]).update(status="failed", error_message="Worker interrupted. You can retry this job.", updated_at=timezone.now(), finished_at=timezone.now())
        if not count:
            raise CommandError("No running job with that ID.")
        self.stdout.write("Job marked failed; retry it from Background jobs.")
