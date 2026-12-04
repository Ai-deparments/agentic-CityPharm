"""The people tables as Django sees them. They exist already: core.0001 made them (the runtime's SQL migrations,
agentco/runtime/migrations/), so this migration only tells Django what they are (state_operations) and changes
nothing in the database. Later changes to these models are Django migrations (decisions/015 says from when)."""

import django.db.models.deletion
import django.db.models.functions.datetime
import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '0001_legacy_schema'),
    ]

    state_operations = [
        migrations.CreateModel(
            name='Participant',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('kind', models.TextField(choices=[('member', 'Member'), ('guest', 'Guest'), ('app', 'App')])),
                ('member_name', models.TextField(blank=True, null=True, unique=True)),
                ('display_name', models.TextField()),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
            ],
            options={
                'db_table': 'participants',
                'constraints': [models.CheckConstraint(condition=models.Q(('kind__in', ['member', 'guest', 'app'])), name='participants_kind_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('display_name'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('display_name'), 200)), name='participants_display_name_check'), models.CheckConstraint(condition=models.Q(models.Q(('kind', 'member'), ('member_name__isnull', False)), models.Q(models.Q(('kind', 'member'), _negated=True), models.Q(('member_name__isnull', False), _negated=True)), _connector='OR'), name='participants_check')],
            },
        ),
        migrations.CreateModel(
            name='TelegramContact',
            fields=[
                ('telegram_id', models.BigIntegerField(primary_key=True, serialize=False)),
                ('username', models.TextField(blank=True, null=True)),
                ('first_name', models.TextField(blank=True, db_default='')),
                ('last_name', models.TextField(blank=True, db_default='')),
                ('language', models.TextField(blank=True, null=True)),
                ('front', models.TextField()),
                ('messages', models.IntegerField(db_default=1)),
                ('first_seen', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('last_seen', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('hidden_at', models.DateTimeField(blank=True, null=True)),
                ('hidden_by', models.TextField(blank=True, null=True)),
                ('told_at', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'db_table': 'telegram_contacts',
                'indexes': [models.Index(fields=['last_seen'], name='telegram_contacts_last_seen'), models.Index(django.db.models.functions.text.Lower('username'), name='telegram_contacts_username')],
                'constraints': [models.CheckConstraint(condition=models.Q(('username__isnull', True), models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('username'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('username'), 64)), _connector='OR'), name='telegram_contacts_username_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('first_name'), 200)), name='telegram_contacts_first_name_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('last_name'), 200)), name='telegram_contacts_last_name_check'), models.CheckConstraint(condition=models.Q(('language__isnull', True), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('language'), 16), _connector='OR'), name='telegram_contacts_language_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('front'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('front'), 64)), name='telegram_contacts_front_check'), models.CheckConstraint(condition=models.Q(('messages__gte', 0)), name='telegram_contacts_messages_check'), models.CheckConstraint(condition=models.Q(('hidden_by__isnull', True), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('hidden_by'), 200), _connector='OR'), name='telegram_contacts_hidden_by_check')],
            },
        ),
        migrations.CreateModel(
            name='ParticipantIdentity',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('channel', models.TextField(choices=[('telegram', 'Telegram'), ('api', 'Api')])),
                ('external_id', models.TextField()),
                ('username', models.TextField(blank=True, null=True)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('participant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='identities', to='people.participant')),
            ],
            options={
                'verbose_name_plural': 'participant identities',
                'db_table': 'participant_identities',
                'indexes': [models.Index(fields=['participant'], name='identities_participant')],
                'constraints': [models.UniqueConstraint(fields=('channel', 'external_id'), name='participant_identities_channel_external_id_key'), models.CheckConstraint(condition=models.Q(('channel__in', ['telegram', 'api'])), name='participant_identities_channel_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('external_id'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('external_id'), 200)), name='participant_identities_external_id_check')],
            },
        ),
    ]
    operations = [migrations.SeparateDatabaseAndState(state_operations=state_operations)]
