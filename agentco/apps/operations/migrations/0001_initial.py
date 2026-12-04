"""The operations tables as Django sees them. They exist already: core.0001 made them (the runtime's SQL migrations,
agentco/runtime/migrations/), so this migration only tells Django what they are (state_operations) and changes
nothing in the database. Later changes to these models are Django migrations (decisions/015 says from when)."""

import django.contrib.postgres.indexes
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '0001_legacy_schema'),
    ]

    state_operations = [
        migrations.CreateModel(
            name='Invite',
            fields=[
                ('code', models.TextField(primary_key=True, serialize=False)),
                ('name', models.TextField(blank=True, null=True)),
                ('role', models.TextField(blank=True, null=True)),
                ('approver_for', models.TextField(blank=True, null=True)),
                ('created', models.FloatField(blank=True, null=True)),
                ('expires', models.FloatField(blank=True, null=True)),
                ('used_by', models.BigIntegerField(blank=True, null=True)),
                ('used_at', models.FloatField(blank=True, null=True)),
                ('fronts', models.TextField(blank=True, null=True)),
                ('can_ask', models.TextField(blank=True, null=True)),
            ],
            options={
                'db_table': 'invites',
            },
        ),
        migrations.CreateModel(
            name='Memory',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('ts', models.FloatField(blank=True, null=True)),
                ('agent', models.TextField(blank=True, null=True)),
                ('department', models.TextField(blank=True, null=True)),
                ('text', models.TextField(blank=True, null=True)),
            ],
            options={
                'verbose_name_plural': 'memory',
                'db_table': 'memory',
            },
        ),
        migrations.CreateModel(
            name='ScheduleRun',
            fields=[
                ('key', models.TextField(primary_key=True, serialize=False)),
                ('last_run', models.TextField(blank=True, null=True)),
            ],
            options={
                'db_table': 'schedule_runs',
            },
        ),
        migrations.CreateModel(
            name='Approval',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('ts', models.FloatField(blank=True, null=True)),
                ('agent', models.TextField(blank=True, null=True)),
                ('approver', models.TextField(blank=True, null=True)),
                ('action', models.TextField(blank=True, null=True)),
                ('amount_uzs', models.BigIntegerField(blank=True, null=True)),
                ('reason', models.TextField(blank=True, null=True)),
                ('status', models.TextField(blank=True, db_default='pending', null=True)),
                ('decided_by', models.TextField(blank=True, null=True)),
                ('decided_ts', models.FloatField(blank=True, null=True)),
                ('payload', models.TextField(blank=True, null=True)),
            ],
            options={
                'db_table': 'approvals',
                'indexes': [models.Index(fields=['status'], name='approvals_status')],
            },
        ),
        migrations.CreateModel(
            name='AuditEntry',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('ts', models.FloatField(blank=True, null=True)),
                ('agent', models.TextField(blank=True, null=True)),
                ('kind', models.TextField(blank=True, null=True)),
                ('detail', models.TextField(blank=True, null=True)),
                ('run_id', models.BigIntegerField(blank=True, null=True)),
            ],
            options={
                'verbose_name': 'audit entry',
                'verbose_name_plural': 'audit',
                'db_table': 'audit',
                'indexes': [models.Index(condition=models.Q(('run_id__isnull', False)), fields=['run_id'], name='audit_run'), django.contrib.postgres.indexes.BrinIndex(fields=['ts'], name='audit_ts')],
            },
        ),
        migrations.CreateModel(
            name='Followup',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('ts', models.FloatField(blank=True, null=True)),
                ('agent', models.TextField(blank=True, null=True)),
                ('due', models.TextField(blank=True, null=True)),
                ('task', models.TextField(blank=True, null=True)),
                ('done', models.IntegerField(blank=True, db_default=0, null=True)),
                ('allowed', models.TextField(blank=True, null=True)),
            ],
            options={
                'db_table': 'followups',
                'indexes': [models.Index(condition=models.Q(('done', 0)), fields=['due'], name='followups_due')],
            },
        ),
        migrations.CreateModel(
            name='UsageRecord',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('ts', models.FloatField(blank=True, null=True)),
                ('day', models.TextField(blank=True, null=True)),
                ('agent', models.TextField(blank=True, null=True)),
                ('model', models.TextField(blank=True, null=True)),
                ('input_tokens', models.BigIntegerField(blank=True, null=True)),
                ('output_tokens', models.BigIntegerField(blank=True, null=True)),
                ('cache_read', models.BigIntegerField(blank=True, null=True)),
                ('cache_write', models.BigIntegerField(blank=True, null=True)),
                ('cost_usd', models.FloatField(blank=True, null=True)),
                ('run_id', models.BigIntegerField(blank=True, null=True)),
            ],
            options={
                'verbose_name': 'usage record',
                'verbose_name_plural': 'usage',
                'db_table': 'usage',
                'indexes': [models.Index(condition=models.Q(('run_id__isnull', False)), fields=['run_id'], name='usage_run'), django.contrib.postgres.indexes.BrinIndex(fields=['ts'], name='usage_ts'), models.Index(fields=['day'], include=('cost_usd',), name='usage_day_cost')],
            },
        ),
    ]
    operations = [migrations.SeparateDatabaseAndState(state_operations=state_operations)]
