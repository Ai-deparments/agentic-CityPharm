"""PostgreSQL is the platform's only database: each company gets its own database and login, the data never sits in a
project folder, and an old company database file can be brought in once."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid

import pytest
import yaml

from agentco import database
from agentco.runtime.store import Store, StoreError, safe_url, scratch_url


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def test_each_company_gets_its_own_database_and_login():
    import psycopg
    from conftest import ADMIN_URL
    company = f"dbtest-{uuid.uuid4().hex[:6]}"
    name = database.names(company)
    try:
        url = database.create(company, admin_url=ADMIN_URL)
        assert url.startswith(f"postgresql://{name}:") and url.endswith(f"@127.0.0.1:5432/{name}")
        assert "***" in safe_url(url) and url.split(":")[2].split("@")[0] not in safe_url(url)     # never shows the password
        ok, code, detail = database.check(url)
        assert ok and code == "db.ok" and detail.startswith("PostgreSQL ")
        from agentco.runtime.migrate import available
        assert database.counts(url) == {t: len(available()) if t == "schema_migrations" else 0 for t in database.TABLES}
        again = database.create(company, admin_url=ADMIN_URL)                   # a new password, the same database
        assert again != url and database.check(again)[0]   # (a dev Mac's Homebrew server trusts local logins; servers check it)
    finally:
        admin = psycopg.connect(ADMIN_URL, autocommit=True)
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.execute(f'DROP ROLE IF EXISTS "{name}"')
        admin.close()


def test_without_admin_rights_the_statements_are_handed_over():
    sql, url = database.create_sql("Shifo Dorixona")
    assert "CREATE ROLE agentco_shifo_dorixona LOGIN PASSWORD" in sql and "\\gexec" in sql
    assert url.startswith("postgresql://agentco_shifo_dorixona:") and url.endswith("/agentco_shifo_dorixona")
    with pytest.raises(StoreError):
        database.create("x", admin_url="postgresql://nobody_here@127.0.0.1:1/postgres")


def test_missing_or_wrong_databases_are_explained():
    assert database.check(None) == (False, "db.missing", "")
    ok, code, _ = database.check("postgresql://nobody:x@127.0.0.1:1/nothing")
    assert not ok and code == "db.connect"
    with pytest.raises(StoreError):
        Store("postgresql://nobody:x@127.0.0.1:1/nothing")


def test_an_old_company_database_file_is_brought_in_once(tmp_path):
    old = tmp_path / "testfood.db"
    src = sqlite3.connect(old)
    src.executescript("""
    CREATE TABLE audit (id INTEGER PRIMARY KEY, ts REAL, agent TEXT, kind TEXT, detail TEXT);
    CREATE TABLE approvals (id INTEGER PRIMARY KEY, ts REAL, agent TEXT, approver TEXT, action TEXT, amount_uzs INTEGER, reason TEXT,
      status TEXT DEFAULT 'pending', decided_by TEXT, decided_ts REAL);
    CREATE TABLE usage (id INTEGER PRIMARY KEY, ts REAL, day TEXT, agent TEXT, model TEXT, input_tokens INTEGER, output_tokens INTEGER,
      cache_read INTEGER, cache_write INTEGER, cost_usd REAL);
    CREATE TABLE schedule_runs (key TEXT PRIMARY KEY, last_run TEXT);
    CREATE TABLE invites (code TEXT PRIMARY KEY, name TEXT, role TEXT, approver_for TEXT, created REAL, expires REAL, used_by INTEGER, used_at REAL);
    """)
    now = time.time()
    src.executemany("INSERT INTO audit VALUES (?,?,?,?,?)", [(i, now, "leadership.coo", "turn_end", "{}") for i in range(1, 6)])
    src.execute("INSERT INTO approvals VALUES (7, ?, 'taminot.head', 'leadership.coo', 'Buy flour', 5000000, 'stock', 'pending', NULL, NULL)", (now,))
    src.execute("INSERT INTO usage VALUES (1, ?, '2026-09-28', 'leadership.coo', 'claude-sonnet-5', 10, 20, 0, 0, 0.0)", (now,))
    src.execute("INSERT INTO schedule_runs VALUES ('coo.daily', '2026-09-28 08:30')")
    src.execute("INSERT INTO invites VALUES ('abc123', 'Aziz', 'HR', '[]', ?, ?, 777, ?)", (now, now + 100, now))
    src.commit()
    src.close()
    url = scratch_url()
    copied = database.import_sqlite(old, url)
    assert copied == {"audit": 5, "approvals": 1, "usage": 1, "schedule_runs": 1, "invites": 1}
    store = Store(url)
    try:
        assert store.pending_approvals()[0]["id"] == 7 and store.pending_approvals()[0]["action"] == "Buy flour"
        assert store.create_approval("hr.head", "owner", "x", 0, "") == 8            # new rows continue after the old ids
        store.audit("hr.head", "turn_start", {})
        assert max(r["id"] for r in store.audit_rows()) == 6
        assert database.import_sqlite(old, url)["audit"] == 5 and database.counts(url)["audit"] == 6   # twice: nothing doubled
    finally:
        store.close()
    assert old.exists()                                                          # the old file is left for you to delete


def test_the_cli_shows_creates_and_imports(tmp_path, capsys, monkeypatch):
    from agentco import cli
    from agentco.catalog import load_catalog
    from agentco.envfile import read_env, write_env
    from agentco.onboard import finalize
    from agentco.setup_wizard import save_company
    from pathlib import Path
    market = Path(__file__).resolve().parent.parent / "marketplace"
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, load_catalog(market))
    folder = save_company(tmp_path / "client-demo-burger", cfg, notes, qs)
    args = ["--company", str(folder)]
    assert cli.main(["db"] + args) == 1
    assert "./bin/agentco db create" in capsys.readouterr().out
    assert cli.main(["status"] + args) == 3                                      # status still works, and says why
    assert "no database yet" in capsys.readouterr().out
    def create(company_id, **kw):                                                 # as database.create: the tables too
        url = scratch_url()
        Store(url).close()
        return url
    monkeypatch.setattr(database, "create", create)
    assert cli.main(["db", "create"] + args) == 0
    assert "The company's database is ready" in capsys.readouterr().out and read_env(folder / ".env")["DATABASE_URL"]
    assert cli.main(["db"] + args) == 0
    shown = capsys.readouterr().out
    assert shown.startswith("✓ PostgreSQL") and "audit" in shown and "password" not in shown
    assert cli.main(["db", "import-sqlite", str(tmp_path / "nothing.db")] + args) == 1
    write_env(folder / ".env", {"DATABASE_URL": "postgresql://nobody:x@127.0.0.1:1/nothing", "ANTHROPIC_API_KEY": "sk-ant-dummy"})
    assert cli.main(["db"] + args) == 1 and "does not answer" in capsys.readouterr().out
    assert cli.main(["start"] + args) == 1 and "does not answer" in capsys.readouterr().out   # no database, no start


def test_the_bundle_runtime_uses_the_bundled_database():
    from pathlib import Path
    from agentco.bundle import build_bundle
    from agentco.catalog import load_catalog
    from agentco.resolver import load_company, resolve
    market = Path(__file__).resolve().parent.parent / "marketplace"
    example = Path(__file__).resolve().parent.parent / "clients" / "examples" / "demo-fastfood" / "company.yaml"
    cat = load_catalog(market)
    out = build_bundle(resolve(cat, load_company(example)), cat, Path(__import__("tempfile").mkdtemp()))
    compose = (out / "docker-compose.yml").read_text()
    parsed = yaml.safe_load(compose)                                             # valid YAML, as docker compose reads it
    assert "DATABASE_URL=postgresql://agentco:${POSTGRES_PASSWORD}@db:5432/agentco" in parsed["services"]["org-runtime"]["environment"]
    assert "POSTGRES_PASSWORD=${POSTGRES_PASSWORD}" in parsed["services"]["db"]["environment"] and list(parsed["volumes"]) == ["db"]
    assert "DATABASE_URL" not in (out / ".env.example").read_text() and "POSTGRES_PASSWORD" in (out / ".env.example").read_text()
