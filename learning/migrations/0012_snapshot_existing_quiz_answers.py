from django.db import migrations


def snapshot_answers(apps, schema_editor):
    Answer = apps.get_model('learning', 'QuizAnswer')
    for answer in Answer.objects.using(schema_editor.connection.alias).select_related('question').filter(question_snapshot={}):
        question = answer.question
        if question:
            snapshot = {field: getattr(question, field) for field in ['prompt', 'question_type', 'options', 'correct_answer', 'explanation', 'points', 'source_material_id']}
            Answer.objects.using(schema_editor.connection.alias).filter(pk=answer.pk).update(question_snapshot=snapshot)


class Migration(migrations.Migration):
    dependencies = [('learning', '0011_quizanswer_question_snapshot_and_more')]
    operations = [migrations.RunPython(snapshot_answers, migrations.RunPython.noop)]
