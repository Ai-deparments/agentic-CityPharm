# HR's own switches for when the recruiter writes (27.11): the quiet window on/off, the hard night 22:00–08:00 on/off.
# Both on by default: nothing changes for a company until HR switches one off.

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0035_outreach_hozir'),
    ]

    operations = [
        migrations.AddField(
            model_name='recruitingsettings',
            name='quiet_on',
            field=models.BooleanField(default=True, help_text='the quiet window quiet_from–quiet_to holds first messages'),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='hard_night_on',
            field=models.BooleanField(default=True, help_text='nothing first-written 22:00–08:00 (limits.HARD_NIGHT)'),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first (_back_guard.py)
    ]
