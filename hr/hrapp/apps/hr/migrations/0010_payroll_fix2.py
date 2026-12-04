# Payroll, second round of fixes (2026-11-18, decision 018 → "Payroll: second round 18.11"):
#   * a month pays each salary for the calendar days it was in force, up to the last working day: the record says how
#     (base_reason, Uzbek; base_reason_ru), the payslip's base line shows it;
#   * a period's stale reasons also name a person's change (employee), the cycle, attendance and `inputs` (found by
#     the freeze's own recalculation): only the help text changes, the column is the same JSON list.
# Adding a column fires no row trigger, so the closed months' guards of 0005/0007 are untouched. Undone first, it
# runs the check of the way back over the three HR lines before anything changes (_back_guard.py, M1).

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0009_merge_0007_payroll_fix_0008_yollash_fix'),
    ]

    operations = [
        migrations.AddField(
            model_name='payrollrecord',
            name='base_reason',
            field=models.TextField(blank=True, default='', help_text='the base split by days (Uzbek); empty: one salary, whole period'),
        ),
        migrations.AddField(
            model_name='payrollrecord',
            name='base_reason_ru',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AlterField(
            model_name='payrollperiod',
            name='stale_reasons',
            field=models.JSONField(blank=True, default=list, help_text='what changed: adjustment, correction, advance, sales, manual, salary, rules, employee, cycle, attendance, inputs'),
        ),
        # the newest HR migration is undone first: the check of the way back over the three 0005 lines runs here
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),
    ]
