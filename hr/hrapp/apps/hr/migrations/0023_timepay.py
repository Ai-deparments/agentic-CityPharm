# TimePay (Hikvision Face ID turnstiles through the TimePay cloud) attendance, 24.11: the TimePay user ↔ employee map
# (hr_timepay_user), every pass raw (hr_timepay_event: matched or not, never lost, one row per pass) and the session
# source TURNIKET (the day's first pass in → the last pass out, attendance/timepay.py). Only adds; going back drops the
# two tables and refuses while a TURNIKET session exists (the old CHECK cannot hold it). The way back over the HR lines
# is checked first, as the newest migration's last operation (_back_guard.py).

import django.db.models.deletion
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0022_office_geofence_link'),
    ]

    operations = [
        migrations.CreateModel(
            name='TimePayEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.TextField(unique=True)),
                ('timepay_id', models.TextField(blank=True, default='')),
                ('work_date', models.DateField(blank=True, null=True)),
                ('at', models.DateTimeField(blank=True, help_text="the pass, on the company's clock", null=True)),
                ('direction', models.TextField(blank=True, default='', help_text="in | out | '' (TimePay's action IN / OUT)")),
                ('full_name', models.TextField(blank=True, default='')),
                ('branch_name', models.TextField(blank=True, default='')),
                ('mode', models.TextField(blank=True, default='', help_text="TimePay's source, e.g. FACE_ID")),
                ('via', models.TextField(default='pull', help_text='pull | webhook')),
                ('reason', models.TextField(blank=True, default='', help_text="why it is not on anyone's day (unmatched, unreadable)")),
                ('raw', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'hr_timepay_event',
                'ordering': ['at'],
            },
        ),
        migrations.CreateModel(
            name='TimePayUser',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('timepay_id', models.TextField(unique=True)),
                ('full_name', models.TextField(blank=True, default='')),
                ('phone', models.TextField(blank=True, default='')),
                ('matched_by', models.TextField(blank=True, choices=[('', 'Not matched'), ('PHONE', 'By phone'), ('NAME', 'By name'), ('MANUAL', 'By hand')], default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'hr_timepay_user',
                'ordering': ['full_name'],
            },
        ),
        migrations.RemoveConstraint(
            model_name='attendancesession',
            name='hr_attendance_session_source',
        ),
        migrations.AlterField(
            model_name='attendancesession',
            name='source',
            field=models.TextField(choices=[('WEB', 'Web clock button'), ('QR', 'QR code'), ('TELEGRAM', 'Telegram check-in (checkin_marks)'), ('MANUAL', 'Entered by HR'), ('SEED', 'Seed data'), ('TURNIKET', 'Turnstile (TimePay Face ID)')], default='WEB'),
        ),
        migrations.AddConstraint(
            model_name='attendancesession',
            constraint=models.CheckConstraint(condition=models.Q(('source__in', ['WEB', 'QR', 'TELEGRAM', 'MANUAL', 'SEED', 'TURNIKET'])), name='hr_attendance_session_source'),
        ),
        migrations.AddField(
            model_name='timepayevent',
            name='employee',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='timepay_events', to='hr.employeeprofile'),
        ),
        migrations.AddField(
            model_name='timepayuser',
            name='employee',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='timepay_users', to='hr.employeeprofile'),
        ),
        migrations.AddIndex(
            model_name='timepayevent',
            index=models.Index(fields=['work_date'], name='hr_timepay_event_day'),
        ),
        migrations.AddIndex(
            model_name='timepayevent',
            index=models.Index(fields=['employee', 'work_date'], name='hr_timepay_event_emp_day'),
        ),
        migrations.AddIndex(
            model_name='timepayevent',
            index=models.Index(fields=['timepay_id'], name='hr_timepay_event_user'),
        ),
        migrations.AddConstraint(
            model_name='timepayuser',
            constraint=models.CheckConstraint(condition=models.Q(('matched_by__in', ['', 'PHONE', 'NAME', 'MANUAL'])), name='hr_timepay_user_matched_by'),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
