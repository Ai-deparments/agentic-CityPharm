# A lead's link to where it came from, to open from the Leads sheet: a form lead's ad as people saw it (its Instagram
# post, else Meta's shareable preview; the owner, 2026-11-15: «reklamasini urlini ham … bossa o'shanga kirib ketadigan»).

import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0006_customer_amo_brand'),
    ]

    operations = [
        migrations.AddField(
            model_name='sellerorder',
            name='link',
            field=models.TextField(blank=True, db_default=''),
        ),
        migrations.AddConstraint(
            model_name='sellerorder',
            constraint=models.CheckConstraint(
                condition=models.Q(django.db.models.lookups.LessThanOrEqual(
                    django.db.models.functions.text.Length('link'), 500)),
                name='seller_orders_link_check'),
        ),
    ]
