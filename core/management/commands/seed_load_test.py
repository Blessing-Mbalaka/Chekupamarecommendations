"""Synthetic fixtures confined to the isolated local PostgreSQL database."""
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.conf import settings
from accounts.models import User, StudentProfile
from institutions.models import Institution
from institutions.tenancy import institution_context
from learning.models import Course, Material
from ingestion.services.jobs import enqueue_material

PASSWORD = 'LocalLoadTest!2026'


def require_local_database():
    config = connection.settings_dict
    hosts = {'127.0.0.1', 'localhost'}
    if getattr(settings, 'LOCAL_DOCKER_STACK', False):
        hosts.add('postgres')
    if connection.vendor != 'postgresql' or config['NAME'] != 'recommendation_local' or config['HOST'] not in hosts:
        raise CommandError('This command only supports the isolated local recommendation_local PostgreSQL database.')


def material_text(capacity, sections=12):
    intro = f'The training reservoir has a target capacity of {capacity} litres. '
    paragraph = (
        intro + 'The reservoir system uses negative feedback to stabilize its water level. '
        'A sensor compares the measured water level with the target level. '
        'When the water level falls below the target, the controller opens the inlet valve. '
        'When the level rises above the target, the controller closes the inlet valve. '
        'This balancing feedback loop reduces the difference between the measured level and the target. '
        'A delay between sensing and changing the valve can cause overshoot and oscillation. '
        'Increasing inflow increases the water stock; increasing outflow decreases the stock. '
        'A causal loop diagram represents links among the sensor, controller, valve and water level. '
        'The system boundary includes the reservoir and its controller, while rainfall is an external disturbance. '
    )
    return '\n\n'.join(f'RESERVOIR SECTION {i + 1}\n\n{paragraph}' for i in range(sections))


class Command(BaseCommand):
    help = 'Create 8 synthetic lecturers, 64 students, 2 modules and 2 queued seed materials locally.'

    def handle(self, *args, **options):
        require_local_database()
        institution, _ = Institution.objects.get_or_create(slug='loadtest', defaults={'name': 'Local concurrency test institution'})
        with institution_context(institution):
            courses = []
            for code, capacity in [('LOAD-A', 240), ('LOAD-B', 975)]:
                course, _ = Course.objects.get_or_create(code=code, defaults={'title': f'Systems Thinking - Reservoir {capacity}'})
                courses.append(course)
            for role, count in [('admin', 1), ('lecturer', 8), ('student', 64)]:
                for i in range(count):
                    username = f'load_{role}_{i + 1:02}'
                    user, created = User.objects.get_or_create(username=username, defaults={'email': f'{username}@example.invalid', 'role': role, 'first_name': 'Local test', 'last_name': f'{role} {i + 1}'})
                    if created or not user.check_password(PASSWORD):
                        user.set_password(PASSWORD)
                        user.save()
                    course = courses[i % 2]
                    if role == 'lecturer':
                        course.lecturers.add(user)
                    elif role == 'student':
                        course.students.add(user)
                        StudentProfile.objects.get_or_create(user=user)
            for i, course in enumerate(courses):
                material, created = Material.objects.get_or_create(course=course, title=f'Load-test seed {course.code}', defaults={'is_validated': True, 'uploaded_by': User.objects.get(username=f'load_lecturer_{i + 1:02}'), 'source_provider': 'Synthetic local capacity fixture'})
                if created:
                    material.file.save(f'seed-{course.code}.txt', ContentFile(material_text([240, 975][i]).encode()), save=True)
                    enqueue_material(material, material.uploaded_by)
        self.stdout.write('Seeded local fixtures. Institution: loadtest; usernames: load_lecturer_01..08, load_student_01..64, load_admin_01. Password: ' + PASSWORD)
