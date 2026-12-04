"""The owner's decision (03.12): the web cabinet is HR's. The employee's role (`hr_employee`) no longer opens /hr — an
employee checks in, asks for leave and sees their own requests in the HR bot's Mini App (tma/), which reads the staff
list's Telegram id, never `hr.pages`. New companies get it from auth/roles.py (cabinet=False); here the existing role
loses the key. Its other grants stay (the role is still the employee's scope, SELF). The way back gives the key back."""

from django.db import migrations

from ._back_guard import refuse_going_back

ROLE, KEY = "hr_employee", "hr.pages"


def take(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    RolePermission = apps.get_model("accounts", "RolePermission")
    alias = schema_editor.connection.alias
    role = Role.objects.using(alias).filter(key=ROLE).first()
    if role is not None:
        RolePermission.objects.using(alias).filter(role=role, permission=KEY).delete()


def give(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    RolePermission = apps.get_model("accounts", "RolePermission")
    alias = schema_editor.connection.alias
    role = Role.objects.using(alias).filter(key=ROLE).first()
    if role is not None and not RolePermission.objects.using(alias).filter(role=role, permission=KEY).exists():
        RolePermission.objects.using(alias).create(role=role, permission=KEY)


class Migration(migrations.Migration):

    dependencies = [
        ("hr", "0038_odoo_sync"),
        ("accounts", "0004_three_part_permission_keys"),
    ]

    operations = [
        migrations.RunPython(take, give),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first (_back_guard.py)
    ]
