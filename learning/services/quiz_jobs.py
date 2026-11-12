"""Durable quiz generation shares the existing local ingestion worker."""
import logging
from django.db import connection, transaction
from django.utils import timezone
from django.conf import settings
from django.core.exceptions import PermissionDenied
from institutions.tenancy import institution_context
from learning.models import Quiz, QuizGenerationJob
from .quizzes import generate_quiz_questions

logger = logging.getLogger(__name__)
ACTIVE = ['queued', 'generating']


@transaction.atomic
def enqueue_quiz(quiz, materials, user, count, question_type):
    if not getattr(settings, 'QUIZZES_ENABLED', False):
        raise PermissionDenied('Quizzes are temporarily disabled.')
    locked = Quiz.objects.select_for_update().get(pk=quiz.pk)
    existing = QuizGenerationJob.objects.filter(quiz=locked, status__in=ACTIVE).first()
    if existing:
        return existing
    job = QuizGenerationJob.objects.create(quiz=locked, created_by=user, question_count=count, question_type=question_type, institution_id=locked.institution_id)
    job.materials.set(materials)
    locked.is_published = False
    locked.save(update_fields=['is_published', 'updated_at'])
    return job


def claim_quiz_job():
    if not getattr(settings, 'QUIZZES_ENABLED', False):
        return None
    with transaction.atomic():
        query = QuizGenerationJob.all_institutions.filter(status='queued').order_by('created_at', 'pk')
        if connection.features.has_select_for_update_skip_locked:
            query = query.select_for_update(skip_locked=True)
        job = query.first()
        if job and QuizGenerationJob.all_institutions.filter(pk=job.pk, status='queued').update(status='generating', updated_at=timezone.now()):
            return job
        return None


def process_quiz_job(job):
    with institution_context(job.institution_id, job.created_by):
        try:
            if not getattr(settings, 'QUIZZES_ENABLED', False):
                raise ValueError('Quizzes are temporarily disabled.')
            user = job.created_by
            quiz = Quiz.objects.get(pk=job.quiz_id)
            allowed = user and user.is_active and user.institution.is_active and (
                user.is_superuser or user.role == 'admin' or
                (user.role == 'lecturer' and quiz.course.lecturers.filter(pk=user.pk).exists()) or
                (user.role == 'ta' and quiz.course.teaching_assistants.filter(pk=user.pk).exists())
            )
            if not allowed:
                raise ValueError('You no longer have permission to generate questions for this module.')

            def progress(count):
                QuizGenerationJob.objects.filter(pk=job.pk).update(generated_count=count, updated_at=timezone.now())

            created, backend = generate_quiz_questions(quiz, job.materials.all(), count=job.question_count, question_type=job.question_type, progress=progress)
            if not created:
                raise ValueError('The model did not return the requested questions in a usable format. Try fewer questions, another style, or create questions manually.')
            QuizGenerationJob.objects.filter(pk=job.pk).update(status='ready', generated_count=len(created), generation_backend=backend, first_question=created[0], finished_at=timezone.now(), updated_at=timezone.now())
        except Exception as exc:
            logger.exception('Quiz generation job %s failed', job.pk)
            message = str(exc) if isinstance(exc, ValueError) else 'Generation stopped unexpectedly. Try again or ask an administrator to check the worker.'
            QuizGenerationJob.all_institutions.filter(pk=job.pk).update(status='failed', error_message=message, finished_at=timezone.now(), updated_at=timezone.now())
