# The three HR lines of 2026-11-17 (decision 018) each added a 0005 on top of 0004_workspace: materials and lessons,
# payroll v2, recruiting. Their tables do not overlap, so this merge only joins the graph. 18.11 (M1): the one check of
# the way back over the three lines runs here too, for a database at 0006 (_back_guard.py).

from django.db import migrations

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0005_materiallar'),
        ('hr', '0005_payroll_v2'),
        ('hr', '0005_yollash'),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),
    ]
