# The sign designs the seller makes for a customer (the owner, 2026-11-21): four variants shown as one numbered picture,
# and the one the customer liked, which goes with their lead.

import django.db.models.deletion
from django.db import migrations, models

from agentco.apps.core.db import length_between


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0011_lead_notify'),
    ]

    operations = [
        migrations.CreateModel(
            name='SellerDesign',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('customer', models.ForeignKey(db_column='customer_id', on_delete=django.db.models.deletion.CASCADE,
                                               related_name='designs', to='seller.sellercustomer')),
                ('text', models.TextField()),
                ('details', models.TextField(blank=True, default='')),
                ('variants', models.JSONField(default=list)),
                ('collage', models.TextField(blank=True, default='')),
                ('chosen', models.SmallIntegerField(blank=True, null=True)),
                ('created_at', models.DateTimeField()),
                ('chosen_at', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'db_table': 'seller_designs',
                'indexes': [models.Index(fields=['customer', 'id'], name='seller_designs_customer')],
                'constraints': [
                    models.CheckConstraint(condition=length_between('text', 1, 200), name='seller_designs_text_check'),
                    models.CheckConstraint(condition=models.Q(('chosen__isnull', True), ('chosen__gte', 1),
                                                              _connector='OR'),
                                           name='seller_designs_chosen_check'),
                ],
            },
        ),
    ]
