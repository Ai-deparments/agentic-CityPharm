# The second round after the independent review of 2026-11-18 (decision 018): payroll (0010), recruiting (0011) and
# materials/onboarding (0012) each build on 0009. Their changes do not overlap, so this merge joins the graph — and,
# as the newest HR migration, holds the one check of the way back over all three lines (_back_guard.py): undone
# first, it refuses before 0011/0012 or anything else changes when the rollback would reach a 0005 with data.

from django.db import migrations

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0010_payroll_fix2'),
        ('hr', '0011_yollash_fix2'),
        ('hr', '0012_onboarding_fix2'),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
