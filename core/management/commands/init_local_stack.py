from azure.core.exceptions import ResourceExistsError
from django.conf import settings
from django.core.files.storage import storages
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Migrate the local Compose database and initialize the private blob container.'

    def handle(self, *args, **options):
        if not (getattr(settings, 'LOCAL_DOCKER_STACK', False) or getattr(settings, 'VPS_DOCKER_STACK', False)) or settings.QUIZZES_ENABLED:
            raise CommandError('Use a Docker profile with quizzes disabled.')
        call_command('migrate', interactive=False)
        container = storages['default'].client
        try:
            container.create_container()
        except ResourceExistsError:
            pass
        if container.get_container_access_policy().get('public_access'):
            raise CommandError('Materials container must be private.')
        self.stdout.write('Database and private blob container ready. Quizzes disabled.')
