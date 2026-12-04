"""The owner's decision (2026-11-10): a manager approves the leave requests and attendance corrections of their direct
reports. New companies get it from the matrix (auth/roles.py); a company whose `hr_manager` role already exists keeps
its edited grants (ensure_hr_roles never overwrites them), so the two keys are added here. Additive only: nothing is
removed, and a database without the role is left as it is. Whom a manager may decide for is hr.access.decides_for."""

from django.db import migrations

GRANTS = ("hr.time_off.edit", "hr.attendance.edit")


def grant(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    RolePermission = apps.get_model("accounts", "RolePermission")
    alias = schema_editor.connection.alias
    role = Role.objects.using(alias).filter(key="hr_manager").first()
    if role is None:
        return
    have = set(RolePermission.objects.using(alias).filter(role=role, permission__in=GRANTS).values_list("permission", flat=True))
    RolePermission.objects.using(alias).bulk_create([RolePermission(role=role, permission=p) for p in GRANTS if p not in have])


class Migration(migrations.Migration):

    dependencies = [
        ("hr", "0002_modules"),
        ("accounts", "0004_three_part_permission_keys"),
    ]

    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
