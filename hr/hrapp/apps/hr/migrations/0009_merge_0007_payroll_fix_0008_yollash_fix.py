# The fixes after the independent review of 2026-11-18 (decision 018): payroll (0007) and recruiting (0008) each
# build on 0006. Their changes do not overlap, so this merge joins the graph — and (18.11, second round, M1) holds the
# one check of the way back over all three HR lines: undone first, it refuses before anything changes when the rollback
# would reach a 0005 whose data the older schema cannot hold (_back_guard.py).

from django.db import migrations

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0007_payroll_fix'),
        ('hr', '0008_yollash_fix'),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
