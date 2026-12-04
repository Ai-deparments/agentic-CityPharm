# The amoCRM customer's lead kept on the customer, the evening question that went to them and their lead closed as not
# sold when they stayed silent until the next evening (SELLER_EVENING; docs/seller-desk.md → The evening question).

import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0004_order_assignee'),
    ]

    operations = [
        migrations.AddField(
            model_name='sellercustomer',
            name='lead',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='sellercustomer',
            name='nudged_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='sellercustomer',
            name='closed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name='sellercustomer',
            constraint=models.CheckConstraint(
                condition=models.Q(('lead__isnull', True), models.Q(
                    django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('lead'), 1),
                    django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('lead'), 40)),
                    _connector='OR'),
                name='seller_customers_lead_check'),
        ),
    ]
