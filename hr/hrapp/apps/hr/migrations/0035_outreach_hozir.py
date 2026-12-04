# «Hozir yubor / Отправить сейчас» on a first message (27.11): who asked for it now, and when. Two nullable columns,
# nothing rewritten; undone by dropping them.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0034_candidate_search_index'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='outreachmessage',
            name='hozir_at',
            field=models.DateTimeField(blank=True, help_text='a person pressed «send now»: not held by the night', null=True),
        ),
        migrations.AddField(
            model_name='outreachmessage',
            name='hozir_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first (_back_guard.py)
    ]
