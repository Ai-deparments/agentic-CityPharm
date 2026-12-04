# The page's test mode and its testers (the owner, 2026-11-21): seller_settings (one row per switch) and seller_testers.

from django.db import migrations, models

from agentco.apps.core.db import length_between


class Migration(migrations.Migration):

    dependencies = [
        ('seller', '0009_lead_details'),
    ]

    operations = [
        migrations.CreateModel(
            name='SellerSetting',
            fields=[
                ('name', models.TextField(primary_key=True, serialize=False)),
                ('active', models.BooleanField()),
                ('changed_by', models.TextField()),
                ('changed_at', models.DateTimeField()),
            ],
            options={
                'db_table': 'seller_settings',
                'constraints': [
                    models.CheckConstraint(condition=models.Q(('name__in', ['test_mode'])),
                                           name='seller_settings_name_check'),
                    models.CheckConstraint(condition=length_between('changed_by', 1, 80),
                                           name='seller_settings_changed_by_check'),
                ],
            },
        ),
        migrations.CreateModel(
            name='SellerTester',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('scope', models.TextField()),
                ('who', models.TextField()),
                ('added_by', models.TextField()),
                ('added_at', models.DateTimeField()),
            ],
            options={
                'db_table': 'seller_testers',
                'constraints': [
                    models.UniqueConstraint(fields=('scope', 'who'), name='seller_testers_one_each'),
                    models.CheckConstraint(condition=models.Q(('scope__in', ['telegram', 'instagram'])),
                                           name='seller_testers_scope_check'),
                    models.CheckConstraint(condition=length_between('who', 1, 80), name='seller_testers_who_check'),
                    models.CheckConstraint(condition=length_between('added_by', 1, 80),
                                           name='seller_testers_added_by_check'),
                ],
            },
        ),
    ]
