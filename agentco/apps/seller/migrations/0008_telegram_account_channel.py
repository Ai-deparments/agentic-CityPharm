# The company's own Telegram account (an ordinary account, a phone number) as a channel of the seller desk, "tga"
# (docs/seller-desk.md → The Telegram account): services/telegram-account hands its private chats to the desk and sends
# the desk's answers. "tga" in the two channel checks.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0007_order_link'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='sellerchannel',
            name='seller_channels_channel_check',
        ),
        migrations.AddConstraint(
            model_name='sellerchannel',
            constraint=models.CheckConstraint(condition=models.Q(('channel__in', ['tg', 'ig', 'amo', 'tga'])),
                                              name='seller_channels_channel_check'),
        ),
        migrations.RemoveConstraint(
            model_name='sellercustomer',
            name='seller_customers_channel_check',
        ),
        migrations.AddConstraint(
            model_name='sellercustomer',
            constraint=models.CheckConstraint(condition=models.Q(('channel__in', ['tg', 'ig', 'amo', 'tga', 'form'])),
                                              name='seller_customers_channel_check'),
        ),
    ]
