"""Who asked for an approval (docs/permissions.md → Approvals): the person whose question made it, so that an approval
with an amount is never decided by them. NULL for the approvals from before, and for those nobody asked for (a
schedule, a follow-up, the console)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('operations', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='approval',
            name='asked_by',
            field=models.TextField(blank=True, null=True),
        ),
    ]
