"""The company's PostgreSQL database: create it, check it, bring old data in.

Each company has its own database and its own login on the server's PostgreSQL:

    agentco_<company id>   database, owned by the role agentco_<company id> with a random password

and the company's .env holds DATABASE_URL=postgresql://agentco_<id>:<password>@127.0.0.1:5432/agentco_<id>. The data
lives in PostgreSQL's own storage (/var/lib/postgresql on Linux), never in a project folder; back it up with pg_dump.

Creating needs an administrator login to PostgreSQL. On macOS (Homebrew) the current user already is one; on Linux
the administrator is the `postgres` system user: `create_as_system_admin()` runs the statements as that user (through
sudo, which asks for this user's password once), and `create_sql()` gives them to a person when even that is not possible.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, Optional, Tuple
from urllib.parse import quote

from .runtime.store import TABLES, Store, StoreError, safe_url

ADMIN_URLS = ("postgresql:///postgres", "postgresql://127.0.0.1:5432/postgres")   # the local server, as this user


def names(company_id: str) -> str:
    """agentco_<id>, as a safe PostgreSQL identifier."""
    return "agentco_" + re.sub(r"[^a-z0-9_]", "_", company_id.lower())[:40]


def company_url(company_id: str, password: str, host: str = "127.0.0.1", port: int = 5432) -> str:
    name = names(company_id)
    return f"postgresql://{name}:{quote(password, safe='')}@{host}:{port}/{name}"


def _admin(admin_url: Optional[str] = None):
    """A connection with rights to create roles and databases, or StoreError."""
    import psycopg
    last = None
    for url in ([admin_url] if admin_url else ADMIN_URLS):
        try:
            return psycopg.connect(url, autocommit=True, connect_timeout=5)
        except psycopg.OperationalError as exc:
            last = exc
    raise StoreError(str(last).strip().splitlines()[0] if last and str(last).strip() else "no administrator login", "db.admin")


def create(company_id: str, admin_url: Optional[str] = None, host: str = "127.0.0.1", port: int = 5432) -> str:
    """Create (or reuse) the company's role and database; returns its DATABASE_URL with a new password."""
    from psycopg import sql
    name = names(company_id)
    password = secrets.token_urlsafe(24)
    conn = _admin(admin_url)
    try:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (name,)).fetchone()
        verb = "ALTER" if exists else "CREATE"
        conn.execute(sql.SQL(verb + " ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(name), sql.Literal(password)))
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(name), sql.Identifier(name)))
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
    finally:
        conn.close()
    url = company_url(company_id, password, host, port)
    Store(url).close()                                    # creates the tables now, and proves the login works
    return url


def create_sql(company_id: str, host: str = "127.0.0.1", port: int = 5432) -> Tuple[str, str]:
    """(SQL for an administrator to run, the DATABASE_URL it produces): for servers where this user is not one."""
    name = names(company_id)
    password = secrets.token_urlsafe(24)
    text = (f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{name}') THEN\n"
            f"  ALTER ROLE {name} LOGIN PASSWORD '{password}';\nELSE\n  CREATE ROLE {name} LOGIN PASSWORD '{password}';\nEND IF; END $$;\n"
            f"SELECT 'CREATE DATABASE {name} OWNER {name}' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = '{name}')\\gexec\n"
            f"REVOKE ALL ON DATABASE {name} FROM PUBLIC;\n")
    return text, company_url(company_id, password, host, port)


def create_as_system_admin(company_id: str, host: str = "127.0.0.1", port: int = 5432) -> Tuple[Optional[str], str]:
    """Linux, where only the `postgres` system user may create databases: run create_sql's statements as that user —
    directly when this is root, else through sudo, which asks for this user's password in the terminal. The SQL goes
    in on stdin, so no file with the password is written. Returns (DATABASE_URL, "") or (None, why not)."""
    if not sys.platform.startswith("linux"):
        return None, ""
    try:
        import pwd
        pwd.getpwnam("postgres")
    except (ImportError, KeyError):
        return None, "no 'postgres' system user: is PostgreSQL installed?"
    psql = ["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"]
    if os.geteuid() == 0:
        cmd = ["runuser", "-u", "postgres", "--"] + psql if shutil.which("runuser") else \
              ["su", "postgres", "-s", "/bin/sh", "-c", " ".join(psql)]
    elif shutil.which("sudo"):
        cmd = ["sudo", "-u", "postgres"] + psql
    else:
        return None, "sudo is not available"
    sql, url = create_sql(company_id, host, port)
    try:
        r = subprocess.run(cmd, input=sql, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd="/", timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, type(exc).__name__
    if r.returncode != 0:
        lines = [x for x in (r.stderr or "").strip().splitlines() if x.strip() and "password" not in x.lower()]
        return None, (lines[-1] if lines else f"psql exited with {r.returncode}")[:200]
    try:
        Store(url).close()                                # creates the tables now, and proves the login works
    except StoreError as exc:
        return None, str(exc)[:200]
    return url, ""


def admin_sql(statements: str, admin_url: Optional[str] = None) -> None:
    """Run statements that need PostgreSQL's administrator: with an admin login when there is one, else on Linux as the
    `postgres` system user (as `db create` does). Only for names this module builds (agentco_…), never people's text."""
    try:
        conn = _admin(admin_url)
    except StoreError:
        if not sys.platform.startswith("linux") or not (os.geteuid() == 0 or shutil.which("sudo")):
            raise
        cmd = (["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else ["sudo", "-n", "-u", "postgres"]) + \
              ["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"]
        r = subprocess.run(cmd, input=statements, text=True, cwd="/", stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           timeout=300)
        if r.returncode != 0:
            raise StoreError((r.stderr or "psql failed").strip().splitlines()[-1][:200], "db.admin")
        return
    try:
        for statement in [x.strip() for x in statements.split(";") if x.strip()]:
            conn.execute(statement)
    finally:
        conn.close()


def drop(company_id: str, admin_url: Optional[str] = None) -> None:
    """Remove a company's database and role for good (a throwaway test company; only agentco_<id> names)."""
    name = names(company_id)
    admin_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE); DROP ROLE IF EXISTS "{name}"', admin_url)


@contextmanager
def scratch_database(owner_url: str, admin_url: Optional[str] = None) -> Iterator[str]:
    """A throwaway database owned by the company's own login (a restore test needs one), dropped afterwards."""
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    role = str(conninfo_to_dict(owner_url).get("user") or "")
    if not re.fullmatch(r"[A-Za-z0-9_]+", role):
        raise StoreError(f"unexpected database login name {role!r}", "db.admin")
    name = f"agentco_check_{secrets.token_hex(4)}"
    admin_sql(f'CREATE DATABASE "{name}" OWNER "{role}"', admin_url)
    try:
        yield make_conninfo(owner_url, dbname=name)
    finally:
        admin_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)', admin_url)


def check(url: Optional[str]) -> Tuple[bool, str, str]:
    """(ok, code, detail): db.ok with the server version, db.missing, or db.connect with the reason."""
    if not url:
        return False, "db.missing", ""
    from .runtime.store import _connect
    try:
        conn = _connect(url)                          # as it is: a check never changes the schema
    except StoreError as exc:
        return False, exc.code, str(exc)
    try:
        version = conn.execute("SHOW server_version").fetchone()["server_version"]
    finally:
        conn.close()
    return True, "db.ok", f"PostgreSQL {version} · {safe_url(url)}"


def counts(url: str) -> Dict[str, int]:
    """Rows per platform table, read as the database is: no migration runs (a restored backup is counted as it was
    made, so its counts can be compared with the backup's own)."""
    from .runtime.store import _connect
    conn = _connect(url)
    try:
        have = [t for t in TABLES if conn.execute("SELECT to_regclass(%s) AS t", (t,)).fetchone()["t"] is not None]
        return {t: int(conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]) for t in have}
    finally:
        conn.close()


def import_sqlite(path: Path, url: str) -> Dict[str, int]:
    """Copy an old company database file (from before PostgreSQL) into the company's database; returns rows per table.
    Rows already there (same id or key) are kept. The file itself is left untouched for you to delete."""
    src = sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    store = Store(url)
    copied: Dict[str, int] = {}
    try:
        have = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in TABLES:
            if table not in have:
                continue
            rows = [dict(r) for r in src.execute(f"SELECT * FROM {table}")]
            if not rows:
                copied[table] = 0
                continue
            target = {r["column_name"] for r in store.query("SELECT column_name FROM information_schema.columns WHERE table_name=%s "
                                                            "AND table_schema=current_schema()", (table,))}
            cols = [c for c in rows[0] if c in target]
            key = "code" if table == "invites" else "key" if table == "schedule_runs" else "id"
            store.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
                              f"ON CONFLICT ({key}) DO NOTHING", [[r.get(c) for c in cols] for r in rows])
            if key == "id":                                    # new rows continue after the imported ids
                store.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), GREATEST((SELECT MAX(id) FROM {table}), 1))")
            copied[table] = len(rows)
    finally:
        src.close()
        store.close()
    return copied
