from django.core.management.color import no_style
from django.db import migrations


def reset_sequence(apps, schema_editor):
    # The initial fixture reserves institution ID 1 explicitly. PostgreSQL does
    # not advance its identity sequence when an explicit primary key is inserted.
    institution = apps.get_model('institutions', 'Institution')
    for sql in schema_editor.connection.ops.sequence_reset_sql(no_style(), [institution]):
        schema_editor.execute(sql)


class Migration(migrations.Migration):
    dependencies = [('institutions', '0002_name_johannesburg_business_school')]
    operations = [migrations.RunPython(reset_sequence, migrations.RunPython.noop)]
