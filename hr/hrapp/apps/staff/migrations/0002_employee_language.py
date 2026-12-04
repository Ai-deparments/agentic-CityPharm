"""The bot's language for each person on the staff list (docs/staff.md): set with /til by someone known only through the
staff list, or on the Staff page; NULL = the company's language."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('staff', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='language',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name='employee',
            constraint=models.CheckConstraint(condition=models.Q(('language__isnull', True), ('language__in', ('uz', 'ru', 'en')), _connector='OR'), name='employees_language_check'),
        ),
    ]
