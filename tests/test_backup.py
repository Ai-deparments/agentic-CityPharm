"""Backups (docs/backups.md): a real company database each, as on a client's server. A backup holds the database and
the folder; `check` proves it restores; `restore` brings everything back, here or on a new server; the running company
makes one a day and tells the owner when one fails."""

from __future__ import annotations

import json
import stat
import tarfile
import uuid
from datetime import datetime

import pytest
import yaml

from agentco import backup as B
from agentco import cli, database, service
from agentco.envfile import read_env, write_env
from agentco.runtime.store import Store
from agentco.checks import Check
from conftest import ADMIN_URL

OK = lambda key, models: Check(True, "claude.ok")                               # noqa: E731 — doctor's live check, faked


def company_cfg(cid: str, **backup):
    return {"company": {"id": cid, "name": "Backup Burger", "industry_pack": "fast-food"},
            "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
            "departments": {"taminot": True, "data": False, "sifat": False, "hr": False, "bi": False},
            "connectors": {"pos": {"use": "billz", "mode": "mock"}}, "backup": backup or {}}


@pytest.fixture()
def made(tmp_path, monkeypatch):
    """A company folder with its own database, a little data and the files a backup must keep."""
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")
    cid = f"bk-{uuid.uuid4().hex[:6]}"
    folder = tmp_path / f"client-{cid}"
    (folder / "knowledge").mkdir(parents=True)
    (folder / "company.yaml").write_text(yaml.safe_dump(company_cfg(cid, keep=2)), encoding="utf-8")
    (folder / "knowledge" / "narxlar.md").write_text("Un: 400 000 so'm", encoding="utf-8")
    (folder / "company.private.yaml").write_text("people:\n- {name: Owner, telegram_id: 1, owner: true}\n")
    (folder / "sheets").mkdir()
    (folder / "sheets" / "savdo.csv").write_text("sana,summa\n2026-10-01,1200000\n", encoding="utf-8")
    (folder / "license.json").write_text('{"format": 1}', encoding="utf-8")
    (folder / "logs").mkdir()
    (folder / "logs" / "runtime.log").write_text("not kept", encoding="utf-8")
    url = database.create(cid, admin_url=ADMIN_URL)
    write_env(folder / ".env", {"DATABASE_URL": url, "TELEGRAM_BOT_TOKEN": "bot-token-for-the-test"})
    store = Store(url)
    store.audit("owner", "hello", {"n": 1})
    store.remember("taminot.head", "taminot", "Un yetkazuvchisi: Demo Un")
    store.create_approval("taminot.head", "owner", "un xarid", 5_000_000, "un tugadi")
    store.close()
    yield folder, cid, url
    database.drop(cid, admin_url=ADMIN_URL)


def test_a_backup_holds_the_database_and_the_folder_and_only_we_can_read_it(made):
    folder, cid, url = made
    file = B.make(folder, datetime(2026, 10, 1, 3, 30))
    assert file.name == f"{cid}-20261001-033000.tar.gz" and file.parent == folder / "backups"
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and stat.S_IMODE(file.parent.stat().st_mode) == 0o700
    assert (file.parent / ".gitignore").read_text() == "*\n"                   # never committed, even in an old client repo
    with tarfile.open(file) as tar:
        names = set(tar.getnames())
    assert {"backup.json", "database.dump", "company/company.yaml", "company/.env", "company/license.json",
            "company/knowledge/narxlar.md", "company/company.private.yaml", "company/sheets/savdo.csv"} <= names
    assert not any(n.startswith("company/logs") or n.startswith("company/backups") for n in names)
    m = B.manifest_of(file)
    assert m["company"] == cid and m["rows"] == database.counts(url) and m["rows"]["memory"] == 1
    for day in (2, 3, 4):                                                      # keep: 2 — the oldest go
        B.make(folder, datetime(2026, 10, day, 3, 30))
    assert [f.name[len(cid):] for f in B.list_backups(folder)] == ["-20261004-033000.tar.gz", "-20261003-033000.tar.gz"]
    assert B.last(folder)["ok"] and B.summary(folder)["state"] == "ok"


def test_check_restores_the_newest_into_a_scratch_database(made):
    folder, cid, url = made
    B.make(folder)
    result = B.check(folder, admin_url=ADMIN_URL)
    assert result["restored"] and result["matches"] and result["rows"]["approvals"] == 1
    import psycopg
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:                 # the scratch database is gone again
        left = admin.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'agentco_check_%'").fetchone()[0]
    assert left == 0


def test_restore_puts_everything_back_and_keeps_this_servers_login(made):
    folder, cid, url = made
    file = B.make(folder)
    store = Store(url)
    store.execute("DELETE FROM memory")
    store.audit("someone", "after the backup", {})
    store.close()
    (folder / "knowledge" / "narxlar.md").unlink()
    (folder / "company.yaml").write_text(yaml.safe_dump(company_cfg(cid, keep=9)), encoding="utf-8")
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": "changed-by-mistake"})
    url_now = read_env(folder / ".env")["DATABASE_URL"]
    done = B.restore(file, folder, admin_url=ADMIN_URL)
    assert done["rows"] == B.manifest_of(file)["rows"]                         # the database as it was
    assert (folder / "knowledge" / "narxlar.md").read_text(encoding="utf-8") == "Un: 400 000 so'm"
    assert yaml.safe_load((folder / "company.yaml").read_text())["backup"]["keep"] == 2
    env = read_env(folder / ".env")
    assert env["TELEGRAM_BOT_TOKEN"] == "bot-token-for-the-test" and env["DATABASE_URL"] == url_now


def test_after_a_disaster_a_new_server_gets_everything_back(made, tmp_path):
    folder, cid, url = made
    file = B.make(folder)
    rows = B.manifest_of(file)["rows"]
    database.drop(cid, admin_url=ADMIN_URL)                                    # the old server is gone
    new = tmp_path / "new-server" / f"client-{cid}"
    done = B.restore(file, new, admin_url=ADMIN_URL)
    assert done["rows"] == rows and (new / "company.yaml").exists() and (new / "license.json").exists()
    new_url = read_env(new / ".env")["DATABASE_URL"]
    assert new_url != url and database.check(new_url)[0]                       # a new login, made here
    assert stat.S_IMODE((new / ".env").stat().st_mode) == 0o600


def test_the_running_company_backs_up_once_a_day_and_the_owner_hears_of_a_failure(made, monkeypatch):
    from agentco.runtime.scheduler import run_due
    from test_permissions import company as demo
    folder, cid, url = made
    _, engine, _ = demo(folder.parent)
    engine.company_dir, engine.org["backup"] = folder, {"enabled": True, "time": "03:30"}
    told = []
    engine.notifier = lambda to, text: told.append((to, text))
    early, day = datetime(2026, 10, 1, 3, 0), datetime(2026, 10, 1, 9, 15)
    assert not any("backup" in x for x in run_due(engine, early, agents=False))           # not yet
    assert any(x.startswith("backup: ") for x in run_due(engine, day, agents=False))      # catching up at 09:15
    assert not any("backup" in x for x in run_due(engine, day.replace(minute=16), agents=False))   # once a day
    assert len(B.list_backups(folder)) == 1 and told == []
    monkeypatch.setattr(B, "find_tool", lambda name: (_ for _ in ()).throw(B.BackupError("pg_dump is not installed", "bk.no_tool")))
    next_day = datetime(2026, 10, 2, 3, 31)
    assert "backup: failed (bk.no_tool)" in list(run_due(engine, next_day, agents=False))
    assert told and told[0][0] == "owner" and "pg_dump is not installed" in told[0][1]
    assert B.summary(folder)["state"] == "failed"


def test_status_doctor_and_the_command_line(made, monkeypatch, capsys):
    folder, cid, url = made
    monkeypatch.setenv("AGENTCO_LANG", "en")
    assert B.summary(folder)["state"] == "none"
    assert any(code == "dr.backup_none" for code, *_ in service.doctor(folder, check_claude=OK, check_telegram=lambda token: Check(True, "tg.ok")))
    assert cli.main(["backup", "--company", str(folder)]) == 0
    assert "Backup made:" in capsys.readouterr().out
    assert cli.main(["backup", "list", "--company", str(folder)]) == 0
    assert "1 backup(s)" in capsys.readouterr().out
    st = service.status(folder)
    assert st["backup"]["state"] == "ok" and st["backup"]["n"] == 1
    assert any(code == "dr.backup_ok" for code, *_ in service.doctor(folder, check_claude=OK, check_telegram=lambda token: Check(True, "tg.ok")))
    file = B.list_backups(folder)[0]
    assert cli.main(["backup", "restore", str(file), "--company", str(folder)]) == 1   # no terminal, no --yes: refused
    assert "--yes" in capsys.readouterr().out
    assert cli.main(["backup", "restore", str(file), "--company", str(folder), "--yes"]) == 0
    assert "Restored from" in capsys.readouterr().out


def test_backups_never_travel_in_a_repository_or_a_template():
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("check_template", root / "scripts" / "check_template.py")
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    for name in ("agent-company/client-x/backups/x-20261001-033000.tar.gz", "agent-company/db.dump",
                 "agent-company/client-x/license.json"):
        assert check.BAD_NAMES.search(name), name
    ignored = (root / ".gitignore").read_text()
    assert "backups/" in ignored and "*.dump" in ignored
    from agentco.setup_wizard import GITIGNORE
    assert "backups/" in GITIGNORE


def test_the_company_keeps_working_while_a_backup_runs(made, tmp_path, monkeypatch):
    """A slow dump must not lock the company out: a new connection opens and writes while it runs. (Counting rows
    inside the dump's own transaction once held a lock that a new connection queued behind, and pg_dump behind that
    connection: neither ever finished.)"""
    import threading
    import time
    folder, cid, url = made
    real = B.find_tool("pg_dump")
    slow = tmp_path / "pg_dump"
    slow.write_text(f"#!/bin/sh\nsleep 2\nexec '{real}' \"$@\"\n")
    slow.chmod(0o755)
    original = B.find_tool
    monkeypatch.setattr(B, "find_tool", lambda name: str(slow) if name == "pg_dump" else original(name))
    done = {}
    worker = threading.Thread(target=lambda: done.update(file=B.make(folder)))
    worker.start()
    time.sleep(0.7)                                                           # the dump is under way
    t0 = time.time()
    store = Store(url)                                                        # as `agentco status` or the runtime opens one
    store.audit("someone", "during the backup", {})
    store.close()
    assert time.time() - t0 < 1.5
    worker.join(timeout=60)
    assert "file" in done and B.manifest_of(done["file"])["rows"]["audit"] == 1   # the backup is of the moment it began
