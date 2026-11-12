from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from learning.models import QuizGenerationJob


class Command(BaseCommand):
    help = 'Mark an interrupted quiz-generation job failed after stopping its worker.'

    def add_arguments(self, parser):
        parser.add_argument('job_id', type=int)
        parser.add_argument('--worker-stopped', action='store_true', required=True)

    def handle(self, *args, **options):
        changed = QuizGenerationJob.all_institutions.filter(pk=options['job_id'], status='generating').update(status='failed', error_message='Worker interrupted. Generate the questions again.', finished_at=timezone.now(), updated_at=timezone.now())
        if not changed:
            raise CommandError('No generating quiz job with that ID.')
        self.stdout.write('Quiz job marked failed. Generate again from the quiz builder.')
