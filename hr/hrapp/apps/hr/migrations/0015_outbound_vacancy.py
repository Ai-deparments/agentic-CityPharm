# The recruiter searches for the company's OWN open vacancies (the owner, 2026-11-19: «по нашим вакансиям, а не
# рандом»): an outbound lead keeps the vacancy it was found for and why (`vacancy`, `match_reason`; the lead stays in the
# reserve — `candidate.job` stays empty, it is not an application), and the switch for the groups the discovery finds
# (`auto_join_found`, on = as before: they start enabled and the account joins them). Undoing it drops the three
# columns. As the newest HR migration it holds the check of the way back first (_back_guard.py, like 0013/0014).

import django.db.models.deletion
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0014_candidate_file_bytes'),
    ]

    operations = [
        migrations.AddField(
            model_name='candidatecard',
            name='vacancy',
            field=models.ForeignKey(blank=True, help_text='outbound: the open vacancy this lead was found for (not an application)',
                                    null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='found_cards',
                                    to='hr.job'),
        ),
        migrations.AddField(
            model_name='candidatecard',
            name='match_reason',
            field=models.TextField(blank=True, default='', help_text='outbound: why the lead fits that vacancy'),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='auto_join_found',
            field=models.BooleanField(default=True, help_text="groups the discovery finds start enabled (the account joins "
                                      "them); off = they wait for HR's switch"),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
