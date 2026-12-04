# The Telegram account told of new leads, chosen on the page (the owner, 2026-11-21): seller_settings gets a value
# beside its switch, and the setting `lead_notify`.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0010_testing'),
    ]

    operations = [
        migrations.AddField(
            model_name='sellersetting',
            name='value',
            field=models.TextField(blank=True, db_default=''),
        ),
        migrations.RemoveConstraint(
            model_name='sellersetting',
            name='seller_settings_name_check',
        ),
        migrations.AddConstraint(
            model_name='sellersetting',
            constraint=models.CheckConstraint(condition=models.Q(('name__in', ['test_mode', 'lead_notify'])),
                                              name='seller_settings_name_check'),
        ),
    ]
