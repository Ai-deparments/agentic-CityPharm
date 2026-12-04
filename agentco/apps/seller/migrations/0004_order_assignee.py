# The amoCRM user each task of the seller went to, so the next one goes to the next person in turn (AMOCRM_TASK_USERS:
# a → b → c → a; docs/seller-desk.md → amoCRM stages and the hand-over).

import django.db.models.functions.text
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0003_form_channel'),
    ]

    operations = [
        migrations.AddField(
            model_name='sellerorder',
            name='assigned_to',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name='sellerorder',
            constraint=models.CheckConstraint(
                condition=models.Q(('assigned_to__isnull', True), models.Q(
                    django.db.models.lookups.GreaterThanOrEqual(django.db.models.functions.text.Length('assigned_to'), 1),
                    django.db.models.lookups.LessThanOrEqual(django.db.models.functions.text.Length('assigned_to'), 40)),
                    _connector='OR'),
                name='seller_orders_assigned_check'),
        ),
    ]
