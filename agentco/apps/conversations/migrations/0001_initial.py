"""The conversations tables as Django sees them. They exist already: core.0001 made them (the runtime's SQL migrations,
agentco/runtime/migrations/), so this migration only tells Django what they are (state_operations) and changes
nothing in the database. Later changes to these models are Django migrations (decisions/015 says from when)."""

import django.contrib.postgres.fields
import django.contrib.postgres.indexes
import django.contrib.postgres.search
import django.db.models.deletion
import django.db.models.functions.datetime
import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '0001_legacy_schema'),
        ('people', '0001_initial'),
    ]

    state_operations = [
        migrations.CreateModel(
            name='Chat',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('front', models.TextField()),
                ('external_id', models.TextField()),
                ('kind', models.TextField(choices=[('private', 'Private'), ('group', 'Group'), ('api', 'Api')])),
                ('title', models.TextField(blank=True, null=True)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
            ],
            options={
                'db_table': 'chats',
                'constraints': [models.UniqueConstraint(fields=('front', 'external_id'), name='chats_front_external_id_key'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('external_id'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('external_id'), 200)), name='chats_external_id_check'), models.CheckConstraint(condition=models.Q(('kind__in', ['private', 'group', 'api'])), name='chats_kind_check')],
            },
        ),
        migrations.CreateModel(
            name='Conversation',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('agent', models.TextField()),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('context_from', models.DateTimeField(blank=True, null=True)),
                ('chat', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='conversations', to='conversations.chat')),
            ],
            options={
                'db_table': 'conversations',
            },
        ),
        migrations.CreateModel(
            name='Message',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('direction', models.TextField(choices=[('in', 'In'), ('out', 'Out')])),
                ('status', models.TextField(choices=[('received', 'Received'), ('answered', 'Answered'), ('failed', 'Failed'), ('refused', 'Refused'), ('sent', 'Sent'), ('undelivered', 'Undelivered')])),
                ('body', models.TextField()),
                ('media', models.JSONField(blank=True, null=True)),
                ('external_id', models.TextField(blank=True, null=True)),
                ('error', models.TextField(blank=True, null=True)),
                ('search', models.GeneratedField(db_persist=True, null=True, expression=models.Func(models.Value('simple'), models.Func(models.F('body'), models.Value(100000), function='left'), function='to_tsvector', output_field=django.contrib.postgres.search.SearchVectorField()), output_field=django.contrib.postgres.search.SearchVectorField())),
                ('conversation', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='messages', to='conversations.conversation')),
                ('participant', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='messages', to='people.participant')),
            ],
            options={
                'db_table': 'messages',
            },
        ),
        migrations.CreateModel(
            name='InboxItem',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('front', models.TextField()),
                ('key', models.TextField()),
                ('fingerprint', models.TextField(blank=True, null=True)),
                ('payload', models.JSONField(blank=True, null=True)),
                ('status', models.TextField(choices=[('pending', 'Pending'), ('processing', 'Processing'), ('done', 'Done'), ('failed', 'Failed'), ('interrupted', 'Interrupted')], db_default='pending')),
                ('attempts', models.SmallIntegerField(db_default=0)),
                ('received_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('error', models.TextField(blank=True, null=True)),
                ('reply', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='conversations.message')),
            ],
            options={
                'verbose_name': 'inbox item',
                'db_table': 'inbox',
            },
        ),
        migrations.CreateModel(
            name='Run',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('agent', models.TextField()),
                ('kind', models.TextField(choices=[('question', 'Question'), ('delegation', 'Delegation'), ('schedule', 'Schedule'), ('followup', 'Followup'), ('console', 'Console')])),
                ('status', models.TextField(choices=[('running', 'Running'), ('done', 'Done'), ('refused', 'Refused'), ('stopped', 'Stopped'), ('failed', 'Failed'), ('interrupted', 'Interrupted')], db_default='running')),
                ('task', models.TextField(blank=True, null=True)),
                ('started_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('steps', models.IntegerField(db_default=0)),
                ('tools', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, default=list, size=None)),
                ('input_tokens', models.BigIntegerField(db_default=0)),
                ('output_tokens', models.BigIntegerField(db_default=0)),
                ('cost_usd', models.DecimalField(db_default=0, decimal_places=6, max_digits=14)),
                ('error', models.TextField(blank=True, null=True)),
                ('conversation', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='runs', to='conversations.conversation')),
                ('parent', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='children', to='conversations.run')),
                ('root', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='descendants', to='conversations.run')),
            ],
            options={
                'db_table': 'runs',
            },
        ),
        migrations.AddField(
            model_name='message',
            name='run',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='messages', to='conversations.run'),
        ),
        migrations.AddConstraint(
            model_name='conversation',
            constraint=models.UniqueConstraint(fields=('chat', 'agent'), name='conversations_chat_id_agent_key'),
        ),
        migrations.AddIndex(
            model_name='inboxitem',
            index=models.Index(condition=models.Q(('status__in', ['pending', 'processing'])), fields=['front', 'id'], name='inbox_open'),
        ),
        migrations.AddIndex(
            model_name='inboxitem',
            index=models.Index(fields=['received_at'], name='inbox_received'),
        ),
        migrations.AddIndex(
            model_name='inboxitem',
            index=models.Index(condition=models.Q(('reply__isnull', False)), fields=['reply'], name='inbox_reply'),
        ),
        migrations.AddConstraint(
            model_name='inboxitem',
            constraint=models.UniqueConstraint(fields=('front', 'key'), name='inbox_front_key_key'),
        ),
        migrations.AddConstraint(
            model_name='inboxitem',
            constraint=models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('key'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('key'), 300)), name='inbox_key_check'),
        ),
        migrations.AddConstraint(
            model_name='inboxitem',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['pending', 'processing', 'done', 'failed', 'interrupted'])), name='inbox_status_check'),
        ),
        migrations.AddIndex(
            model_name='run',
            index=models.Index(fields=['started_at'], name='runs_started'),
        ),
        migrations.AddIndex(
            model_name='run',
            index=models.Index(condition=models.Q(('conversation__isnull', False)), fields=['conversation', 'started_at'], name='runs_conversation'),
        ),
        migrations.AddIndex(
            model_name='run',
            index=models.Index(condition=models.Q(('parent__isnull', False)), fields=['parent'], name='runs_parent'),
        ),
        migrations.AddIndex(
            model_name='run',
            index=models.Index(condition=models.Q(('root__isnull', False)), fields=['root'], name='runs_root'),
        ),
        migrations.AddIndex(
            model_name='run',
            index=models.Index(condition=models.Q(('status', 'running')), fields=['started_at'], name='runs_running'),
        ),
        migrations.AddConstraint(
            model_name='run',
            constraint=models.CheckConstraint(condition=models.Q(('kind__in', ['question', 'delegation', 'schedule', 'followup', 'console'])), name='runs_kind_check'),
        ),
        migrations.AddConstraint(
            model_name='run',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['running', 'done', 'refused', 'stopped', 'failed', 'interrupted'])), name='runs_status_check'),
        ),
        migrations.AddConstraint(
            model_name='run',
            constraint=models.CheckConstraint(condition=models.Q(('steps__gte', 0)), name='runs_steps_check'),
        ),
        migrations.AddConstraint(
            model_name='run',
            constraint=models.CheckConstraint(condition=models.Q(('finished_at__isnull', True), ('finished_at__gte', models.F('started_at')), _connector='OR'), name='runs_check'),
        ),
        migrations.AddConstraint(
            model_name='run',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('parent__isnull', True), ('root__isnull', True)), models.Q(models.Q(('parent__isnull', True), _negated=True), models.Q(('root__isnull', True), _negated=True)), _connector='OR'), name='runs_check1'),
        ),
        migrations.AddIndex(
            model_name='message',
            index=models.Index(fields=['conversation', '-created_at', '-id'], name='messages_conversation'),
        ),
        migrations.AddIndex(
            model_name='message',
            index=models.Index(condition=models.Q(('participant__isnull', False)), fields=['participant', '-created_at'], name='messages_participant'),
        ),
        migrations.AddIndex(
            model_name='message',
            index=models.Index(condition=models.Q(('run__isnull', False)), fields=['run'], name='messages_run'),
        ),
        migrations.AddIndex(
            model_name='message',
            index=models.Index(condition=models.Q(('status', 'received')), fields=['created_at'], name='messages_open'),
        ),
        migrations.AddIndex(
            model_name='message',
            index=models.Index(fields=['created_at'], name='messages_created'),
        ),
        migrations.AddIndex(
            model_name='message',
            index=django.contrib.postgres.indexes.GinIndex(fields=['search'], name='messages_search'),
        ),
        migrations.AddConstraint(
            model_name='message',
            constraint=models.CheckConstraint(condition=models.Q(('direction__in', ['in', 'out'])), name='messages_direction_check'),
        ),
        migrations.AddConstraint(
            model_name='message',
            constraint=models.CheckConstraint(condition=models.Q(django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('body'), 200000)), name='messages_body_check'),
        ),
        migrations.AddConstraint(
            model_name='message',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('direction', 'in'), ('participant__isnull', False)), models.Q(models.Q(('direction', 'in'), _negated=True), models.Q(('participant__isnull', False), _negated=True)), _connector='OR'), name='messages_check'),
        ),
        migrations.AddConstraint(
            model_name='message',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('direction', 'in'), ('status__in', ['received', 'answered', 'failed', 'refused'])), models.Q(('direction', 'out'), ('status__in', ['sent', 'undelivered'])), _connector='OR'), name='messages_status_check'),
        ),
    ]
    operations = [migrations.SeparateDatabaseAndState(state_operations=state_operations)]
