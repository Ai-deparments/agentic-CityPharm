"""The one-command install on a fresh server: the steps that need the machine's administrator (the company's database on
Linux, auto-start through systemd) run from the wizard itself, through sudo, instead of being handed to a person."""

from __future__ import annotations

import subprocess
from pathlib import Path

from agentco import database, setup_wizard
from agentco.catalog import load_catalog
from agentco.envfile import read_env, write_env
from agentco.runtime.store import StoreError, scratch_url
from agentco.setup_wizard import Wizard

from test_setup import MARKET, Script, deps

ROOT = Path(__file__).resolve().parent.parent


def wizard(tmp_path, answers, **over):
    folder = tmp_path / "client-shifo"
    folder.mkdir(parents=True)
    (folder / "company.yaml").write_text("company:\n  id: shifo\n  name: Shifo\n  industry_pack: fast-food\n")
    script = Script(answers, [])
    d, calls = deps(**over)
    return Wizard(script.console("en"), d, load_catalog(MARKET), folder), script, calls, folder


def _no_admin(folder, company_id):
    raise StoreError("permission denied to create database", "db.connect")


def test_on_linux_the_database_is_made_as_the_postgres_user(tmp_path):
    asked = []
    w, script, _, folder = wizard(tmp_path, [], database=_no_admin,
                                  admin_database=lambda cid: asked.append(cid) or (scratch_url(), ""))
    assert w.step_database()
    assert asked == ["shifo"] and read_env(folder / ".env")["DATABASE_URL"].startswith("postgresql://")
    assert "PostgreSQL's administrator" in script.text and not (folder / "run" / "create-database.sql").exists()


def test_when_that_fails_a_person_gets_one_command_that_works(tmp_path):
    w, script, _, folder = wizard(tmp_path, [""], database=_no_admin,
                                  admin_database=lambda cid: (None, "sudo: a password is required"))
    assert not w.step_database()                       # the scripted "admin" never ran it
    sql = folder / "run" / "create-database.sql"
    assert sql.exists() and oct(sql.stat().st_mode & 0o777) == "0o600"
    assert "That did not work: sudo: a password is required" in script.text
    assert f"sudo -u postgres psql -v ON_ERROR_STOP=1 < {sql}" in script.text     # the file stays readable to this user only


def test_auto_start_on_linux_runs_through_sudo(tmp_path):
    for works in (True, False):
        used = []
        w, script, calls, folder = wizard(
            tmp_path / str(works), ["n", "", ""],                       # no test run; start: yes; auto-start: yes
            install_service=lambda f: {"installed": False, "kind": "systemd", "commands": [f"sudo ./bin/agentco service install --company {f}"]},
            service_as_admin=lambda f: used.append(f) or works)
        write_env(folder / ".env", {"ANTHROPIC_API_KEY": "sk-ant-test"})
        w.s, w.key_state = {"provider": "anthropic"}, "ok"
        w.step_start()
        assert used == [folder] and calls["start"] == 1
        assert ("Auto-start is on (systemd)" in script.text) is works
        assert ("sudo ./bin/agentco service install" in script.text) is not works


def test_without_a_license_the_wizard_says_where_to_get_one_and_starts_nothing(tmp_path):
    from agentco import licensing
    licensing.keygen("test")                                  # this platform now checks licenses (conftest's own folders)
    w, script, calls, folder = wizard(tmp_path, [])
    write_env(folder / ".env", {"ANTHROPIC_API_KEY": "sk-ant-test"})
    w.s, w.key_state = {"provider": "anthropic"}, "ok"
    w.step_start()
    assert calls["smoke"] == 0 and calls["start"] == 0 and calls["service"] == 0
    assert "has no license, so it does not start" in script.text
    assert 'made for the company id "shifo"' in script.text and f"license install {folder}/license.json" in script.text


def test_the_postgres_user_gets_the_statements_on_stdin(monkeypatch):
    import pwd
    runs = []

    class Done:
        def __init__(self, code, err=""):
            self.returncode, self.stderr, self.stdout = code, err, ""

    monkeypatch.setattr(database.sys, "platform", "linux")
    monkeypatch.setattr(pwd, "getpwnam", lambda name: object())
    monkeypatch.setattr(database.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(database.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")
    monkeypatch.setattr(database, "Store", lambda url: type("S", (), {"close": lambda self: None})())
    monkeypatch.setattr(database.subprocess, "run", lambda cmd, **kw: runs.append((cmd, kw)) or Done(0))
    url, why = database.create_as_system_admin("Shifo Dorixona")
    cmd, kw = runs[0]
    assert cmd == ["sudo", "-u", "postgres", "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"] and kw["cwd"] == "/"
    password = url.split(":")[2].split("@")[0]
    assert "CREATE ROLE agentco_shifo_dorixona LOGIN PASSWORD '%s'" % password in kw["input"] and why == ""
    monkeypatch.setattr(database.os, "geteuid", lambda: 0)                                   # root: no sudo needed
    monkeypatch.setattr(database.subprocess, "run", lambda cmd, **kw: runs.append((cmd, kw)) or
                        Done(2, "Password:\npsql: error: connection to server on socket failed"))
    assert database.create_as_system_admin("shifo") == (None, "psql: error: connection to server on socket failed")
    assert runs[-1][0][:4] == ["/usr/bin/runuser", "-u", "postgres", "--"] or runs[-1][0][:4] == ["runuser", "-u", "postgres", "--"]
    monkeypatch.setattr(database.sys, "platform", "darwin")                                  # Homebrew: create() already works
    assert database.create_as_system_admin("shifo") == (None, "")


def test_the_installer_script_parses():
    assert subprocess.run(["bash", "-n", str(ROOT / "install.sh")]).returncode == 0
    text = (ROOT / "install.sh").read_text()
    assert "--yes" in text and "apt_install postgresql" in text and "exec .venv/bin/python -m agentco setup" in text
    assert "npm ci" in text and "npm run build" in text                 # the web pages are built here, never committed
