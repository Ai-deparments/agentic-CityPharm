"""The HR bot tells about leave (03.12, time_off/bot.py): a new request to the HR people who decide it, a decision to the
employee — each event once. What happened before this migration is marked as told, so nobody gets old news."""

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0039_employee_no_cabinet'),
    ]

    operations = [
        migrations.AddField(
            model_name='leaverequestevent',
            name='tell_tries',
            field=models.SmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='leaverequestevent',
            name='told_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunSQL("UPDATE hr_time_off_request_event SET told_at = at WHERE told_at IS NULL", migrations.RunSQL.noop),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first (_back_guard.py)
    ]
