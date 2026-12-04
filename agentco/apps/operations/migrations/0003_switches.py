"""The company's switches (docs/permissions.md → Freeze): one row per switch, `freeze` the first. Agents read it before
anything that changes the outside world, asks for money, runs an approved call or spends; `agentco freeze` and the
owner's /freeze flip it."""

import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('operations', '0002_approval_asked_by'),
    ]

    operations = [
        migrations.CreateModel(
            name='Switch',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('name', models.TextField()),
                ('active', models.BooleanField()),
                ('changed_by', models.TextField()),
                ('changed_at', models.DateTimeField()),
            ],
            options={
                'db_table': 'switches',
                'constraints': [
                    models.UniqueConstraint(fields=('name',), name='switches_one_per_name'),
                    models.CheckConstraint(condition=models.Q(('name__in', ['freeze'])), name='switches_name_check'),
                    models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('changed_by'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('changed_by'), 200)), name='switches_changed_by_check'),
                ],
            },
        ),
    ]
