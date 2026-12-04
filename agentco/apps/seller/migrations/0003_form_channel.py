# A person who filled a Meta instant form (lead ads) as a seller desk customer, channel "form" (docs/seller-desk.md →
# Lead forms): only the customers' channel check; the chat channels' switches stay tg, ig and amo.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0002_amocrm_channel'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='sellercustomer',
            name='seller_customers_channel_check',
        ),
        migrations.AddConstraint(
            model_name='sellercustomer',
            constraint=models.CheckConstraint(condition=models.Q(('channel__in', ['tg', 'ig', 'amo', 'form'])),
                                              name='seller_customers_channel_check'),
        ),
    ]
