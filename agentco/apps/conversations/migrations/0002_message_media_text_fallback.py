"""Answers keep what a tool handed back in-process (a Path, a date) as text, as before Django: no change in the database."""

import agentco.apps.core.db
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('conversations', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='message',
            name='media',
            field=models.JSONField(blank=True, encoder=agentco.apps.core.db.TextFallbackEncoder, null=True),
        ),
    ]
