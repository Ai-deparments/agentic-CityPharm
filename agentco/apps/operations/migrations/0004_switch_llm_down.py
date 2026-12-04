"""Allow the `llm_down` switch beside `freeze`: it records that the model provider (the Claude subscription or the API
key) is not connected, since when, so the business page shows it and the scheduler tells the owner (provider.py,
scheduler.provider_watch)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('operations', '0003_switches'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='switch',
            name='switches_name_check',
        ),
        migrations.AddConstraint(
            model_name='switch',
            constraint=models.CheckConstraint(condition=models.Q(('name__in', ['freeze', 'llm_down'])), name='switches_name_check'),
        ),
    ]
