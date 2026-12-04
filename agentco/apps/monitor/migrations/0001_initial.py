"""The monitor's database views (question_answers, activity, flagged_messages) as read-only models: managed = False,
so Django never creates or changes them; core.0001 made them (runtime migrations 0006 and 0009)."""

import django.contrib.postgres.fields
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '0001_legacy_schema'),
    ]

    operations = [
        migrations.CreateModel(
            name='Activity',
            fields=[
                ('pk', models.CompositePrimaryKey('month', 'department', 'agent', 'employee', blank=True, editable=False, primary_key=True, serialize=False)),
                ('month', models.TextField()),
                ('department', models.TextField()),
                ('agent', models.TextField()),
                ('employee', models.TextField()),
                ('questions', models.BigIntegerField()),
                ('answered', models.BigIntegerField()),
                ('failed', models.BigIntegerField()),
                ('refused', models.BigIntegerField()),
                ('avg_answer_seconds', models.IntegerField(null=True)),
                ('cost_usd', models.DecimalField(decimal_places=4, max_digits=18, null=True)),
                ('last_asked_at', models.DateTimeField()),
            ],
            options={
                'verbose_name_plural': 'activity',
                'db_table': 'activity',
                'ordering': ['-month', 'department', 'agent', 'employee'],
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='FlaggedMessage',
            fields=[
                ('message_id', models.BigIntegerField(primary_key=True, serialize=False)),
                ('asked_at', models.DateTimeField()),
                ('department', models.TextField()),
                ('agent', models.TextField()),
                ('employee', models.TextField()),
                ('chat', models.TextField()),
                ('chat_title', models.TextField(null=True)),
                ('reason', models.TextField()),
                ('message', models.TextField()),
                ('answer', models.TextField(null=True)),
            ],
            options={
                'db_table': 'flagged_messages',
                'ordering': ['-asked_at'],
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='QuestionAnswer',
            fields=[
                ('message_id', models.BigIntegerField(primary_key=True, serialize=False)),
                ('asked_at', models.DateTimeField()),
                ('department', models.TextField()),
                ('agent', models.TextField()),
                ('employee', models.TextField()),
                ('employee_kind', models.TextField()),
                ('front', models.TextField()),
                ('chat', models.TextField()),
                ('chat_title', models.TextField(null=True)),
                ('question', models.TextField()),
                ('answer', models.TextField(null=True)),
                ('status', models.TextField()),
                ('error', models.TextField(null=True)),
                ('answer_seconds', models.IntegerField(null=True)),
                ('cost_usd', models.DecimalField(decimal_places=4, max_digits=18, null=True)),
                ('tools', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), null=True, size=None)),
            ],
            options={
                'db_table': 'question_answers',
                'ordering': ['-asked_at'],
                'managed': False,
            },
        ),
    ]
