# The brand whose account an amoCRM chat came through, kept on the customer once the desk found it from the chat's
# source, so the pages can show and filter leads by brand (the owner, 2026-11-14). `brand` stays "" for amoCRM: it is
# part of the customer's key.

import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0005_customer_evening'),
    ]

    operations = [
        migrations.AddField(
            model_name='sellercustomer',
            name='amo_brand',
            field=models.TextField(blank=True, db_default=''),
        ),
        migrations.AddConstraint(
            model_name='sellercustomer',
            constraint=models.CheckConstraint(
                condition=models.Q(django.db.models.lookups.LessThanOrEqual(
                    django.db.models.functions.text.Length('amo_brand'), 60)),
                name='seller_customers_amo_brand_check'),
        ),
    ]
