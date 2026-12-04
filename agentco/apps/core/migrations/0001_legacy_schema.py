"""The schema the runtime made before Django: agentco/runtime/migrations/0001–0010 (SQL), applied once per database and
recorded in its schema_migrations table (agentco/runtime/migrate.py: one advisory lock, each file in its own
transaction). On a new database this makes every table; on a database the runtime already made it does nothing.
The other apps' first migrations then describe those same tables to Django without touching them (decisions/015).
"""

import sys

from django.db import migrations


def legacy_schema(apps, schema_editor):
    import psycopg
    from psycopg.rows import dict_row

    from agentco.runtime.migrate import migrate
    s = schema_editor.connection.settings_dict
    params = {"dbname": s["NAME"], "user": s.get("USER"), "password": s.get("PASSWORD"), "host": s.get("HOST"),
              "port": s.get("PORT"), "options": (s.get("OPTIONS") or {}).get("options")}
    with psycopg.connect(autocommit=True, row_factory=dict_row, connect_timeout=10,
                         **{k: v for k, v in params.items() if v}) as conn:
        for warning in migrate(conn):
            sys.stderr.write(f"agentco: {warning}\n")


class Migration(migrations.Migration):
    initial = True
    atomic = False          # each SQL file runs in its own transaction, on its own connection (runtime/migrate.py)
    dependencies = []
    operations = [migrations.RunPython(legacy_schema, migrations.RunPython.noop, elidable=False)]
