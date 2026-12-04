# Odoo as the main source (02.12): a department's parent (Odoo's parent_id; Settings → Departments already reads it once
# the column is there), an employee's work phone, and hr_odoo_sync — the last synchronisation's state. Only adds: going
# back drops the three (the data in them comes back with the next sync).

import django.db.models.deletion
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0037_recruiting_tg_search_switch'),
    ]

    operations = [
        migrations.AddField(
            model_name='department',
            name='parent',
            field=models.ForeignKey(blank=True, help_text="the department above (Settings → Departments; Odoo's parent_id when linked)", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='children', to='hr.department'),
        ),
        migrations.AddField(
            model_name='employeeprofile',
            name='work_phone',
            field=models.TextField(blank=True, default='', db_default='', help_text='the work phone (a work contact, not personal)'),
        ),
        migrations.AlterField(
            model_name='externalref',
            name='model',
            field=models.TextField(help_text='hr.employee | hr.department | hr.job | hr.work.location | res.company | hr.employee.job_title | hr.leave.type | hr.leave'),
        ),
        migrations.CreateModel(
            name='OdooSync',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.TextField(default='odoo', unique=True)),
                ('running_since', models.DateTimeField(blank=True, help_text='a sync is running (stale after 15 minutes)', null=True)),
                ('last_at', models.DateTimeField(blank=True, help_text='when the last sync finished', null=True)),
                ('last_ok', models.BooleanField(blank=True, null=True)),
                ('last_trigger', models.TextField(blank=True, default='', help_text='timer | button | cli')),
                ('last_result', models.JSONField(blank=True, default=dict, help_text='the counts of the last sync that worked')),
                ('last_ok_at', models.DateTimeField(blank=True, null=True)),
                ('last_error', models.TextField(blank=True, default='')),
                ('last_error_code', models.TextField(blank=True, default='')),
                ('history', models.JSONField(blank=True, default=list, help_text='the last 20 runs: [{at, ok, trigger, …}]')),
                ('fields_cache', models.JSONField(blank=True, default=dict, help_text="{model: [field names]} — Odoo's own lists")),
                ('fields_cached_at', models.DateTimeField(blank=True, null=True)),
                ('backup_day', models.DateField(blank=True, help_text='the company day of the last backup a sync made', null=True)),
                ('backup_name', models.TextField(blank=True, default='')),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'hr_odoo_sync',
            },
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first (_back_guard.py)
    ]
