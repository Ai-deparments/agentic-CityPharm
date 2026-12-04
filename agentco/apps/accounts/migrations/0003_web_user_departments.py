"""A web account may be limited to some departments (docs/web-access.md → Departments): `departments` NULL is every
department, as every account was before; a list of company.yaml department ids is only those. Never an empty list:
nothing chosen is NULL."""

import django.contrib.postgres.fields
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_installer_role'),
    ]

    operations = [
        migrations.AddField(
            model_name='webuser',
            name='departments',
            field=django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, null=True, size=None),
        ),
        migrations.AddConstraint(
            model_name='webuser',
            constraint=models.CheckConstraint(condition=models.Q(('departments__isnull', True), models.Q(django.db.models.lookups.GreaterThanOrEqual(models.Func(models.F('departments'), function='cardinality', output_field=models.IntegerField()), 1), django.db.models.lookups.LessThanOrEqual(models.Func(models.F('departments'), function='cardinality', output_field=models.IntegerField()), 100)), _connector='OR'), name='web_users_departments_check'),
        ),
    ]
