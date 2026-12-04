"""The accounts tables as Django sees them. They exist already: core.0001 made them (the runtime's SQL migrations,
agentco/runtime/migrations/), so this migration only tells Django what they are (state_operations) and changes
nothing in the database. Later changes to these models are Django migrations (decisions/015 says from when)."""

import django.core.validators
import django.db.models.deletion
import django.db.models.functions.comparison
import django.db.models.functions.datetime
import django.db.models.functions.text
import django.db.models.lookups
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '0001_legacy_schema'),
        ('people', '0001_initial'),
    ]

    state_operations = [
        migrations.CreateModel(
            name='WebUser',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('username', models.TextField(unique=True, validators=[django.core.validators.RegexValidator('^[a-z0-9][a-z0-9._-]{1,62}$')])),
                ('email', models.TextField(blank=True, null=True)),
                ('display_name', models.TextField()),
                ('password', models.TextField(blank=True, db_column='password_hash', null=True, verbose_name='password')),
                ('status', models.TextField(choices=[('active', 'Active'), ('disabled', 'Disabled')], db_default='active')),
                ('must_change_password', models.BooleanField(db_default=False)),
                ('failed_logins', models.IntegerField(db_default=0)),
                ('locked_until', models.DateTimeField(blank=True, null=True)),
                ('last_login', models.DateTimeField(blank=True, db_column='last_login_at', null=True, verbose_name='last sign-in')),
                ('password_changed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'web account',
                'db_table': 'web_users',
            },
        ),
        migrations.CreateModel(
            name='Role',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('key', models.TextField(unique=True)),
                ('name', models.TextField()),
                ('description', models.TextField(blank=True, db_default='')),
                ('builtin', models.BooleanField(db_default=False)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
            ],
            options={
                'db_table': 'web_roles',
                'constraints': [models.CheckConstraint(condition=models.Q(('key__regex', '^[a-z][a-z0-9_-]{1,40}$')), name='web_roles_key_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('name'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('name'), 100)), name='web_roles_name_check')],
            },
        ),
        migrations.CreateModel(
            name='RolePermission',
            fields=[
                ('pk', models.CompositePrimaryKey('role_id', 'permission', blank=True, editable=False, primary_key=True, serialize=False)),
                ('permission', models.TextField()),
                ('role', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='grants', to='accounts.role')),
            ],
            options={
                'db_table': 'web_role_permissions',
            },
        ),
        migrations.CreateModel(
            name='UserRole',
            fields=[
                ('pk', models.CompositePrimaryKey('user_id', 'role_id', blank=True, editable=False, primary_key=True, serialize=False)),
                ('granted_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('granted_by', models.ForeignKey(blank=True, db_column='granted_by', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('role', models.ForeignKey(on_delete=django.db.models.deletion.RESTRICT, related_name='member_links', to='accounts.role')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='role_links', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'web_user_roles',
            },
        ),
        migrations.CreateModel(
            name='WebSession',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('token_hash', models.BinaryField(unique=True)),
                ('realm', models.TextField(choices=[('staff', 'Staff'), ('member', 'Member')])),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('last_seen_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('expires_at', models.DateTimeField()),
                ('revoked_at', models.DateTimeField(blank=True, null=True)),
                ('ip', models.TextField(blank=True, null=True)),
                ('user_agent', models.TextField(blank=True, null=True)),
                ('data', models.JSONField(blank=True, default=dict)),
                ('participant', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='web_sessions', to='people.participant')),
                ('user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='sessions', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'web session',
                'db_table': 'web_sessions',
            },
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower('email'), condition=models.Q(('email__isnull', False)), name='web_users_email'),
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.CheckConstraint(condition=models.Q(('username__regex', '^[a-z0-9][a-z0-9._-]{1,62}$')), name='web_users_username_check'),
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.CheckConstraint(condition=models.Q(('email__isnull', True), models.Q(django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('email'), 254), ('email__regex', '^[^@[:space:]]+@[^@[:space:]]+$')), _connector='OR'), name='web_users_email_check'),
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('display_name'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('display_name'), 200)), name='web_users_display_name_check'),
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.CheckConstraint(condition=models.Q(('password__isnull', True), ('password__regex', '^[a-z][a-z0-9_]*\\$[a-z0-9-]+\\$'), _connector='OR'), name='web_users_password_hash_check'),
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['active', 'disabled'])), name='web_users_status_check'),
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.CheckConstraint(condition=models.Q(('failed_logins__gte', 0)), name='web_users_failed_logins_check'),
        ),
        migrations.AddConstraint(
            model_name='rolepermission',
            constraint=models.CheckConstraint(condition=models.Q(('permission', '*'), ('permission__regex', '^[a-z][a-z_]*\\.([a-z_]+|\\*)$'), _connector='OR'), name='web_role_permissions_permission_check'),
        ),
        migrations.AddIndex(
            model_name='userrole',
            index=models.Index(fields=['role'], name='web_user_roles_role'),
        ),
        migrations.AddIndex(
            model_name='websession',
            index=models.Index(condition=models.Q(('user__isnull', False)), fields=['user'], name='web_sessions_user'),
        ),
        migrations.AddIndex(
            model_name='websession',
            index=models.Index(condition=models.Q(('participant__isnull', False)), fields=['participant'], name='web_sessions_participant'),
        ),
        migrations.AddIndex(
            model_name='websession',
            index=models.Index(fields=['expires_at'], name='web_sessions_expires'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(django.db.models.lookups.Exact(django.db.models.functions.text.Length('token_hash'), 32)), name='web_sessions_token_hash_check'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(('realm__in', ['staff', 'member'])), name='web_sessions_realm_check'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('realm', 'staff'), ('user__isnull', False)), models.Q(models.Q(('realm', 'staff'), _negated=True), models.Q(('user__isnull', False), _negated=True)), _connector='OR'), name='web_sessions_check'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('realm', 'member'), ('participant__isnull', False)), models.Q(models.Q(('realm', 'member'), _negated=True), models.Q(('participant__isnull', False), _negated=True)), _connector='OR'), name='web_sessions_check1'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(('expires_at__gt', models.F('created_at'))), name='web_sessions_check2'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(('ip__isnull', True), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('ip'), 64), _connector='OR'), name='web_sessions_ip_check'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(('user_agent__isnull', True), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('user_agent'), 400), _connector='OR'), name='web_sessions_user_agent_check'),
        ),
        migrations.AddConstraint(
            model_name='websession',
            constraint=models.CheckConstraint(condition=models.Q(django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length(django.db.models.functions.comparison.Cast('data', models.TextField())), 16384)), name='web_sessions_data_check'),
        ),
    ]
    operations = [migrations.SeparateDatabaseAndState(state_operations=state_operations)]
