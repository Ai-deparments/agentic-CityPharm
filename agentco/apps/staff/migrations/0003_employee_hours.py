"""Working hours with the date each applies from (docs/staff.md → Working hours): the table employee_hours. Until now a
person's hours were one value (employees.schedule) and every past day was counted with the hours as they were then
set, so a change rewrote their lateness. Each person's current hours become the first row of their history, dated
hours.SINCE_ALWAYS (2000-01-01: every earlier day); from here on the history is what is read, and employees.schedule is
neither read nor written (it stays one release for an older `-web` unit during the upgrade, then goes).

Going back copies the hours in force today (the company's clock) into employees.schedule again."""

import datetime

import django.db.models.deletion
import django.db.models.functions.datetime
import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models

FIRST = """
INSERT INTO employee_hours (employee_id, valid_from, start_time, end_time, days_off, changed_at, changed_by)
SELECT id, DATE '2000-01-01', (schedule->>'start')::time, (schedule->>'end')::time,
       COALESCE(schedule->'days_off', '[]'::jsonb), now(), 'migration 0003'
  FROM employees
 WHERE schedule IS NOT NULL
   AND schedule->>'start' ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'
   AND schedule->>'end' ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'
   AND schedule->>'start' <> schedule->>'end'
   AND jsonb_typeof(COALESCE(schedule->'days_off', '[]'::jsonb)) = 'array'
   AND COALESCE(schedule->'days_off', '[]'::jsonb) <@ '["mon", "tue", "wed", "thu", "fri", "sat", "sun"]'::jsonb
"""


def back(apps, schema_editor):
    """employees.schedule = the hours in force today, for the version before this one."""
    from agentco.runtime.clock import company_date
    with schema_editor.connection.cursor() as c:
        c.execute("""
            UPDATE employees e SET schedule = CASE WHEN h.start_time IS NULL THEN NULL ELSE jsonb_build_object(
                     'start', to_char(h.start_time, 'HH24:MI'), 'end', to_char(h.end_time, 'HH24:MI'),
                     'days_off', h.days_off) END
              FROM (SELECT DISTINCT ON (employee_id) employee_id, start_time, end_time, days_off FROM employee_hours
                     WHERE valid_from <= %s ORDER BY employee_id, valid_from DESC) h
             WHERE h.employee_id = e.id""", [company_date()])


class Migration(migrations.Migration):

    dependencies = [
        ('staff', '0002_employee_language'),
    ]

    operations = [
        migrations.CreateModel(
            name='EmployeeHours',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('valid_from', models.DateField()),
                ('start_time', models.TimeField(blank=True, null=True)),
                ('end_time', models.TimeField(blank=True, null=True)),
                ('days_off', models.JSONField(blank=True, null=True)),
                ('changed_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('changed_by', models.TextField()),
                ('employee', models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.DO_NOTHING, related_name='hours', to='staff.employee')),
            ],
            options={
                'db_table': 'employee_hours',
                'constraints': [models.UniqueConstraint(fields=('employee', 'valid_from'), name='employee_hours_in_force'), models.CheckConstraint(condition=models.Q(('valid_from__gte', datetime.date(2000, 1, 1))), name='employee_hours_from_check'), models.CheckConstraint(condition=models.Q(models.Q(models.Q(('start_time__isnull', True), ('end_time__isnull', True)), models.Q(models.Q(('start_time__isnull', True), _negated=True), models.Q(('end_time__isnull', True), _negated=True)), _connector='OR'), models.Q(models.Q(('start_time__isnull', True), ('days_off__isnull', True)), models.Q(models.Q(('start_time__isnull', True), _negated=True), models.Q(('days_off__isnull', True), _negated=True)), _connector='OR')), name='employee_hours_whole_check'), models.CheckConstraint(condition=models.Q(('start_time__isnull', True), models.Q(('start_time', models.F('end_time')), _negated=True), _connector='OR'), name='employee_hours_span_check'), models.CheckConstraint(condition=models.Q(('days_off__isnull', True), models.Q(django.db.models.lookups.Exact(models.Func(models.F('days_off'), function='jsonb_typeof', output_field=models.TextField()), 'array'), ('days_off__contained_by', ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'])), _connector='OR'), name='employee_hours_days_off_check'), models.CheckConstraint(condition=models.Q(django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('changed_by'), 1), django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('changed_by'), 200)), name='employee_hours_changed_by_check')],
            },
        ),
        migrations.RunSQL(FIRST, reverse_sql=migrations.RunSQL.noop),
        migrations.RunPython(migrations.RunPython.noop, back),
    ]
