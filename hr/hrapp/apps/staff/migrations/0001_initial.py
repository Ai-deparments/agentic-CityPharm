"""The staff list (docs/staff.md): the table employees, and the Staff page's two permissions for the admin role, as
the owners' and admins' other pages (the owner has '*': every permission already)."""

import django.db.models.functions.datetime
import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '0001_legacy_schema'),
        ('accounts', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Employee',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('full_name', models.TextField()),
                ('position', models.TextField(blank=True, db_default='')),
                ('department', models.TextField(blank=True, null=True)),
                ('branch', models.TextField(blank=True, null=True)),
                ('phone', models.TextField(blank=True, null=True)),
                ('start_date', models.DateField(blank=True, null=True)),
                ('end_date', models.DateField(blank=True, null=True)),
                ('status', models.TextField(choices=[('active', 'Active'), ('left', 'Left')], db_default='active')),
                ('telegram_id', models.BigIntegerField(blank=True, null=True)),
                ('telegram_name', models.TextField(blank=True, null=True)),
                ('invite_token_hash', models.TextField(blank=True, null=True)),
                ('invite_expires', models.DateTimeField(blank=True, null=True)),
                ('schedule', models.JSONField(blank=True, null=True)),
                ('roles', models.JSONField(blank=True, db_default=[])),
                ('notes', models.TextField(blank=True, db_default='')),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
            ],
            options={
                'db_table': 'employees',
                'indexes': [models.Index(fields=['branch', 'full_name'], name='employees_branch_name'), models.Index(django.db.models.functions.text.Lower('full_name'), name='employees_name')],
                'constraints': [models.UniqueConstraint(condition=models.Q(('telegram_id__isnull', False)), fields=('telegram_id',), name='employees_telegram_id'), models.UniqueConstraint(condition=models.Q(('invite_token_hash__isnull', False)), fields=('invite_token_hash',), name='employees_invite_token'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('full_name'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('full_name'), 200)), name='employees_full_name_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('position'), 100)), name='employees_position_check'), models.CheckConstraint(condition=models.Q(('department__isnull', True), ('department__regex', '^[a-z0-9][a-z0-9_-]{0,63}$'), _connector='OR'), name='employees_department_check'), models.CheckConstraint(condition=models.Q(('branch__isnull', True), ('branch__regex', '^[a-z0-9][a-z0-9-]{0,39}$'), _connector='OR'), name='employees_branch_check'), models.CheckConstraint(condition=models.Q(('phone__isnull', True), ('phone__regex', '^\\+?[0-9]{7,15}$'), _connector='OR'), name='employees_phone_check'), models.CheckConstraint(condition=models.Q(('start_date__isnull', True), ('end_date__isnull', True), ('end_date__gte', models.F('start_date')), _connector='OR'), name='employees_dates_check'), models.CheckConstraint(condition=models.Q(('status__in', ['active', 'left'])), name='employees_status_check'), models.CheckConstraint(condition=models.Q(('telegram_name__isnull', True), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('telegram_name'), 200), _connector='OR'), name='employees_telegram_name_check'), models.CheckConstraint(condition=models.Q(('invite_token_hash__isnull', True), ('invite_token_hash__regex', '^[0-9a-f]{64}$'), _connector='OR'), name='employees_invite_token_hash_check'), models.CheckConstraint(condition=models.Q(models.Q(('invite_token_hash__isnull', True), ('invite_expires__isnull', True)), models.Q(models.Q(('invite_token_hash__isnull', True), _negated=True), models.Q(('invite_expires__isnull', True), _negated=True)), _connector='OR'), name='employees_invite_check'), models.CheckConstraint(condition=models.Q(('status', 'active'), models.Q(('telegram_id__isnull', True), ('invite_token_hash__isnull', True)), _connector='OR'), name='employees_left_check'), models.CheckConstraint(condition=models.Q(('schedule__isnull', True), django.db.models.lookups.Exact(models.Func(models.F('schedule'), function='jsonb_typeof', output_field=models.TextField()), 'object'), _connector='OR'), name='employees_schedule_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.Exact(models.Func(models.F('roles'), function='jsonb_typeof', output_field=models.TextField()), 'array')), name='employees_roles_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('notes'), 1000)), name='employees_notes_check')],
            },
        ),
        migrations.RunSQL(
            sql="INSERT INTO web_role_permissions (role_id, permission) "
                "SELECT id, p FROM web_roles, (VALUES ('staff.view'), ('staff.manage')) AS g(p) WHERE key = 'admin' "
                "ON CONFLICT DO NOTHING",
            reverse_sql="DELETE FROM web_role_permissions WHERE permission IN ('staff.view', 'staff.manage') "
                        "AND role_id = (SELECT id FROM web_roles WHERE key = 'admin')",
        ),
    ]
