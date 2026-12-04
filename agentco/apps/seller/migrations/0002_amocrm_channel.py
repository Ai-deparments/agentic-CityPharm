# amoCRM's chats as a third channel of the seller desk (docs/seller-desk.md → amoCRM): "amo" in the two channel checks.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0001_initial'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='sellerchannel',
            name='seller_channels_channel_check',
        ),
        migrations.AddConstraint(
            model_name='sellerchannel',
            constraint=models.CheckConstraint(condition=models.Q(('channel__in', ['tg', 'ig', 'amo'])),
                                              name='seller_channels_channel_check'),
        ),
        migrations.RemoveConstraint(
            model_name='sellercustomer',
            name='seller_customers_channel_check',
        ),
        migrations.AddConstraint(
            model_name='sellercustomer',
            constraint=models.CheckConstraint(condition=models.Q(('channel__in', ['tg', 'ig', 'amo'])),
                                              name='seller_customers_channel_check'),
        ),
    ]
