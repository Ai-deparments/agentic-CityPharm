# The recruiter's Telegram search behind one HR switch (the owner, 30.11: the reserve from hh only — Telegram groups gave
# junk cards that reached 1C). OFF for every company, the existing settings row included: the column is added with
# default false, so after this migration no Telegram group is found, joined or read until HR switches it on. Who switched
# it last and when are kept beside it. auto_join_found: only its help text.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0036_outreach_quiet_switches'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='recruitingsettings',
            name='tg_search_changed_at',
            field=models.DateTimeField(blank=True, help_text='when the Telegram search was last switched', null=True),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='tg_search_changed_by',
            field=models.ForeignKey(blank=True, help_text='who last switched the Telegram search', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='tg_search_on',
            field=models.BooleanField(default=False, help_text='the recruiter searches Telegram groups and channels too (discovery, joining, reading posts); off = hh only'),
        ),
        migrations.AlterField(
            model_name='recruitingsettings',
            name='auto_join_found',
            field=models.BooleanField(default=True, help_text="groups the discovery finds start enabled (the account joins them); off = they wait for HR's switch. Only while tg_search_on"),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first (_back_guard.py)
    ]
