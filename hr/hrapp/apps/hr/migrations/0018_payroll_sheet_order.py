"""The sheet's column order chosen in "Ustunlar" (owner 20.11: drag to reorder). Only a new column with a default. As
the newest HR migration it holds the check of the way back last (_back_guard.py, like 0013-0017)."""

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):
    dependencies = [("hr", "0017_payroll_sheet")]

    operations = [
        migrations.AddField(
            model_name="sheetconfig",
            name="order",
            field=models.JSONField(blank=True, default=list, help_text="column keys in the order shown; the rest keep their place after"),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
