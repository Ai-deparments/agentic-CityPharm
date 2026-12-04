"""Django's models are the database (decisions/015): every column, type, NULL rule, CHECK, index, unique rule and
foreign key a model declares is in the database the runtime's SQL migrations make, and the other way round — so a
developer can trust models.py, and Django's migrations never try to make what exists. A company database made before
Django is adopted as it is, its data kept; password hashes from before 0010 are read by both sides."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.apps import apps
from django.core.management import call_command
from django.db import connection, models

from agentco.runtime import migrate as M
from agentco.runtime.store import Store, _connect, new_schema

ROOT = Path(__file__).resolve().parent.parent
OURS = ("people", "conversations", "operations", "accounts", "monitor", "staff", "pulse", "companydata")
DELETE_RULE = {models.CASCADE: "c", models.SET_NULL: "n", models.RESTRICT: "r", models.DO_NOTHING: "a"}
SPELLED = {"time": "time without time zone"}     # Django's name for a type → as PostgreSQL's format_type writes it


def our_models(managed=True):
    return [m for m in apps.get_models() if m._meta.app_label in OURS and m._meta.managed == managed]


def columns(table):
    """{column: (type as PostgreSQL writes it, nullable)}"""
    with connection.cursor() as c:
        c.execute("SELECT a.attname, format_type(a.atttypid, a.atttypmod), NOT a.attnotnull FROM pg_attribute a "
                  "WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped", [table])
        return {name: (kind, nullable) for name, kind, nullable in c.fetchall()}


def model_columns(model):
    out = {}
    for f in model._meta.concrete_fields:
        if isinstance(f, models.CompositePrimaryKey):
            continue
        kind = (f.output_field if isinstance(f, models.GeneratedField) else f).db_type(connection) \
            if not f.is_relation else f.target_field.rel_db_type(connection)
        out[f.column] = (SPELLED.get(kind, kind).replace(", ", ","), f.null)
    return out


@pytest.mark.django_db
def test_every_model_has_exactly_its_tables_columns_types_and_null_rules():
    for model in our_models() + our_models(managed=False):
        table = model._meta.db_table
        db, declared = columns(table), model_columns(model)
        assert set(db) == set(declared), f"{table}: columns differ {set(db) ^ set(declared)}"
        for name, (kind, nullable) in declared.items():
            if not model._meta.managed:                   # a view: its numbers carry no precision, all may be NULL
                assert db[name][0].split("(")[0] == kind.split("(")[0], f"{table}.{name}: {db[name][0]} / {kind}"
                continue
            assert db[name][0] == kind, f"{table}.{name}: database {db[name][0]}, model {kind}"
            assert db[name][1] == nullable, f"{table}.{name}: NULL allowed in the database {db[name][1]}, model {nullable}"


@pytest.mark.django_db
def test_every_check_index_unique_rule_and_foreign_key_is_declared_by_name():
    for model in our_models():
        table = model._meta.db_table
        with connection.cursor() as c:
            found = connection.introspection.get_constraints(c, table)
        db_checks = {n for n, x in found.items() if x["check"]}
        db_indexes = {n for n, x in found.items() if x["index"] and not x["primary_key"] and not x["unique"]}
        db_unique = {n: tuple(x["columns"]) for n, x in found.items() if x["unique"] and not x["primary_key"]}
        db_fks = {tuple(x["columns"]): x["foreign_key"] for x in found.values() if x["foreign_key"]}
        checks = {c.name for c in model._meta.constraints if isinstance(c, models.CheckConstraint)}
        indexes = {i.name for i in model._meta.indexes}
        unique = {c.name for c in model._meta.constraints if isinstance(c, models.UniqueConstraint)}
        unique_fields = {f.column for f in model._meta.concrete_fields if f.unique and not f.primary_key}
        assert db_checks == checks, f"{table}: CHECKs differ {db_checks ^ checks}"
        assert db_indexes == indexes, f"{table}: indexes differ {db_indexes ^ indexes}"
        named = {n for n, cols in db_unique.items() if n in unique}
        by_field = {cols[0] for n, cols in db_unique.items() if n not in unique and len(cols) == 1}
        assert named == unique and by_field == unique_fields, f"{table}: unique rules differ"
        for f in model._meta.concrete_fields:
            if f.is_relation:
                assert db_fks.get((f.column,)) == (f.related_model._meta.db_table, f.target_field.column), f"{table}.{f.column}"
                with connection.cursor() as c:
                    c.execute("SELECT confdeltype FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'f' "
                              "AND conkey = ARRAY[(SELECT attnum FROM pg_attribute WHERE attrelid = %s::regclass "
                              "AND attname = %s)]::smallint[]", [table, table, f.column])
                    rule = c.fetchone()[0]
                assert rule == DELETE_RULE[f.remote_field.on_delete], f"{table}.{f.column}: ON DELETE {rule}"


@pytest.mark.django_db
def test_the_models_have_no_change_waiting_for_a_migration():
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


def test_django_and_the_platform_check_clean():
    """`./manage.py check` finds nothing (the test settings have a secret key)."""
    call_command("check", fail_level="WARNING")


# ------------------------------------------------------------------ a company database made before Django
def test_a_company_database_from_before_django_is_adopted_with_its_data(tmp_path):
    store = Store()
    store.execute("INSERT INTO participants (kind, member_name, display_name) VALUES ('member', 'Aziz', 'Aziz')")
    versions = [r["version"] for r in store.query("SELECT version FROM schema_migrations ORDER BY 1")]
    url = store.dsn + ("&" if "?" in store.dsn else "?") + f"options=-c%20search_path%3D{store.schema}"
    env = {**os.environ, "DATABASE_URL": url, "DJANGO_SECRET_KEY": "adoption-test", "DJANGO_SETTINGS_MODULE": "agentco.config.settings",
           "DATABASE_POOL_MAX": "2"}
    env.pop("COMPANY_DIR", None)
    run = subprocess.run([sys.executable, str(ROOT / "manage.py"), "migrate", "--noinput"], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    assert [r["version"] for r in store.query("SELECT version FROM schema_migrations ORDER BY 1")] == versions
    applied = {(r["app"], r["name"]) for r in store.query("SELECT app, name FROM django_migrations")}
    assert {("core", "0001_legacy_schema"), ("accounts", "0001_initial"), ("monitor", "0001_initial")} <= applied
    assert store.query("SELECT display_name FROM participants")[0]["display_name"] == "Aziz"      # the data stays
    again = subprocess.run([sys.executable, str(ROOT / "manage.py"), "migrate", "--noinput"], cwd=ROOT, env=env,
                           capture_output=True, text=True, timeout=120)
    assert again.returncode == 0 and "No migrations to apply" in again.stdout


def test_0010_puts_old_password_hashes_into_djangos_format_and_both_sides_read_them():
    from django.contrib.auth.hashers import check_password

    from agentco.apps.accounts.passwords import _argon2, _b64, _scrypt, verify_password
    dsn = Store().dsn
    schema = new_schema(dsn)
    conn = _connect(dsn, schema)
    for m in [m for m in M.available() if m.version <= 9]:                   # a database at 0009
        M._apply(conn, m)
    salt = b"0123456789abcdef"
    old_argon = f"$argon2id$v=19$m=65536,t=3,p=4${_b64(salt)}${_b64(_argon2(b'plov-va-choy-har-kuni', salt, 65536, 3, 4, 32))}"
    old_scrypt = f"$scrypt$ln=14,r=8,p=1${_b64(salt)}${_b64(_scrypt(b'non-va-tuz-har-kuni', salt, 14, 8, 1, 32))}"
    conn.execute("INSERT INTO web_users (username, display_name, password_hash) VALUES ('aziz', 'Aziz', %s), "
                 "('sara', 'Sara', %s)", (old_argon, old_scrypt))
    conn.close()
    store = Store(dsn, schema=schema)                                       # 0010 runs
    rows = {r["username"]: r["password_hash"] for r in store.query("SELECT username, password_hash FROM web_users")}
    assert rows == {"aziz": "argon2" + old_argon, "sara": "phc_scrypt" + old_scrypt}
    assert check_password("plov-va-choy-har-kuni", rows["aziz"]) and verify_password("plov-va-choy-har-kuni", rows["aziz"])
    assert check_password("non-va-tuz-har-kuni", rows["sara"]) and not check_password("wrong-wrong-wrong", rows["sara"])
    with pytest.raises(Exception):                                           # a bare password can never be stored
        store.execute("UPDATE web_users SET password_hash = 'plain-text-password' WHERE username = 'aziz'")
    store.close()
