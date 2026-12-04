# A candidate's CV, photo and attachment get their bytes (2026-11-18, files that are really kept): `stored_name` names
# the file under hrapp/apps/hr/files.py's folder, `sha256` its digest. Both empty for the rows before (names only),
# whose download answers 404. Undoing it drops the two columns (the files stay on disk, unnamed). As the newest HR
# migration it holds the check of the way back first (_back_guard.py, like 0013): a rollback that would reach a 0005
# with data is refused before these columns go.

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0013_merge_fix2'),
    ]

    operations = [
        migrations.AddField(
            model_name='candidatefile',
            name='stored_name',
            field=models.TextField(blank=True, default='', help_text="the bytes under hr/files.py's folder; '' = a name only"),
        ),
        migrations.AddField(
            model_name='candidatefile',
            name='sha256',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
