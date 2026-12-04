# The org chart canvas (hr_org_canvas: one shared drawing — positions, own blocks, arrows, colours, department formulas)
# and hr_external_ref (an HR row and its id in the system it was imported from: Odoo). Only adds two tables; going back
# drops them. Numbered 0031 so it does not collide with the parallel lines 0024–0030 (turniket, nazorat, xodim, nomzod,
# vacancy_expense): when merged, its dependency moves to the newest of them. The way back over the HR lines is checked
# first, as the newest migration's last operation (_back_guard.py).

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0023_timepay'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ExternalRef',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('source', models.TextField(help_text='odoo')),
                ('model', models.TextField(help_text='hr.employee | hr.department | office')),
                ('external_id', models.TextField()),
                ('object_id', models.BigIntegerField(help_text="the HR row's id (EmployeeProfile, Department, Office)")),
                ('data', models.JSONField(blank=True, default=dict, help_text='what the source said last time (parent, company…)')),
                ('synced_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'hr_external_ref',
                'constraints': [models.UniqueConstraint(fields=('source', 'model', 'external_id'), name='hr_external_ref_unique'), models.UniqueConstraint(fields=('source', 'model', 'object_id'), name='hr_external_ref_object')],
            },
        ),
        migrations.CreateModel(
            name='OrgCanvas',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.TextField(default='main', help_text="one drawing per company: 'main'", unique=True)),
                ('layout', models.JSONField(blank=True, default=dict, help_text='{node id: {x, y}} — d:<department> p:<employee> b:<block>')),
                ('blocks', models.JSONField(blank=True, default=list, help_text='[{id, kind: note|vacancy|frame, text, color, x, y, w, h, …}]')),
                ('edges', models.JSONField(blank=True, default=list, help_text='[{id, source, target, label, color}] — arrows drawn by hand')),
                ('colors', models.JSONField(blank=True, default=dict, help_text='{node id: colour name}')),
                ('formulas', models.JSONField(blank=True, default=list, help_text='[{key, label, expr, money}] — shown on every department')),
                ('version', models.PositiveIntegerField(default=0, help_text='a save sends the version it read; an older one is refused')),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'hr_org_canvas',
            },
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
