"""Switching departments and agents on and off is our team's alone (the owner's decision, 2026-10-23: licenses are
switched off, so which departments a company runs is what it bought from us). agents.manage is installer-only
(permissions.INSTALLER_ONLY: '*' no longer gives it), so the client's owner loses it with no row changed; this
migration takes it from the admin role too, and adds the built-in role `installer` ('*' and agents.manage) that our
team's accounts hold next to `owner` (the setup page's last step gives it; `agentco users role` on the server).
The two roles' descriptions change only where nobody changed them."""

from django.db import migrations

OWNER_WAS = "Everything, including web accounts and their roles"
OWNER_NOW = ("Everything, web accounts and their roles included, except switching departments and agents on and off "
             "(the installer does that)")
ADMIN_WAS = "Runs the company: monitoring, test questions, agents, company data and settings"
ADMIN_NOW = "Runs the company: monitoring, test questions, company data, settings, bot users and staff"
INSTALLER = "Our team: everything the owner may, and switching departments and agents on and off"

FORWARD = [
    "INSERT INTO web_roles (key, name, description, builtin) "
    f"VALUES ('installer', 'Installer (our team)', '{INSTALLER}', true) ON CONFLICT (key) DO NOTHING",
    "INSERT INTO web_role_permissions (role_id, permission) "
    "SELECT id, p FROM web_roles, (VALUES ('*'), ('agents.manage')) AS g(p) WHERE key = 'installer' ON CONFLICT DO NOTHING",
    "DELETE FROM web_role_permissions WHERE permission = 'agents.manage' "
    "AND role_id = (SELECT id FROM web_roles WHERE key = 'admin')",
    f"UPDATE web_roles SET description = '{OWNER_NOW}' WHERE key = 'owner' AND description = '{OWNER_WAS}'",
    f"UPDATE web_roles SET description = '{ADMIN_NOW}' WHERE key = 'admin' AND description = '{ADMIN_WAS}'",
]

BACKWARD = [
    f"UPDATE web_roles SET description = '{ADMIN_WAS}' WHERE key = 'admin' AND description = '{ADMIN_NOW}'",
    f"UPDATE web_roles SET description = '{OWNER_WAS}' WHERE key = 'owner' AND description = '{OWNER_NOW}'",
    "INSERT INTO web_role_permissions (role_id, permission) "
    "SELECT id, 'agents.manage' FROM web_roles WHERE key = 'admin' ON CONFLICT DO NOTHING",
    "DELETE FROM web_user_roles WHERE role_id = (SELECT id FROM web_roles WHERE key = 'installer')",
    "DELETE FROM web_roles WHERE key = 'installer'",                       # its grants go with it (ON DELETE CASCADE)
]


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0001_initial'),
    ]

    operations = [migrations.RunSQL(sql=FORWARD, reverse_sql=BACKWARD)]
