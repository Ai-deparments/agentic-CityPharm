# How long the desk waits for a customer's next message before answering them all at once, set on the page (the
# owner, 2026-11-21: «odatda javob berish 15 sekundlarda bo'lsin»): the setting `reply_delay` in seller_settings.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0012_designs'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='sellersetting',
            name='seller_settings_name_check',
        ),
        migrations.AddConstraint(
            model_name='sellersetting',
            constraint=models.CheckConstraint(condition=models.Q(('name__in', ['test_mode', 'lead_notify', 'reply_delay'])),
                                              name='seller_settings_name_check'),
        ),
    ]
