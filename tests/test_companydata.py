"""Two servers (docs/two-servers.md): the company's data in its database, only a copy in memory on ours
(agentco/companydata.py)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentco import companydata as D
from agentco.envfile import read_env, write_env
from agentco.runtime.store import Store, scratch_url

COMPANY = "company:\n  id: shifo\n  name: Shifo\nchannels: {}\n"


@pytest.fixture(autouse=True)
def _memory(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTCO_LIVE_ROOT", str(tmp_path / "shm"))
    yield
    D.close()


def _folder(tmp_path: Path) -> Path:
    home = tmp_path / "client-shifo"
    (home / "knowledge" / "law").mkdir(parents=True)
    (home / "sheets").mkdir()
    (home / "packages" / "shifo-tools").mkdir(parents=True)
    (home / "build" / "shifo" / "prompts").mkdir(parents=True)
    (home / "company.yaml").write_text(COMPANY, encoding="utf-8")
    (home / "company.private.yaml").write_text("people:\n- {name: Aziza, telegram_id: 42}\n", encoding="utf-8")
    (home / "knowledge" / "rules.md").write_text("Returns within 14 days.\n", encoding="utf-8")
    (home / "knowledge" / "law" / "tk.txt").write_text("Article 1.\n", encoding="utf-8")
    (home / "sheets" / "sales.csv").write_bytes(b"day,amount\n2026-10-30,100\n")
    (home / "packages" / "shifo-tools" / "package.yaml").write_text("id: shifo-tools\n", encoding="utf-8")
    (home / "build" / "shifo" / "prompts" / "hr.md").write_text("Aziza is the HR head.\n", encoding="utf-8")
    write_env(home / ".env", {"TELEGRAM_BOT_TOKEN": "123:abc", "ANTHROPIC_API_KEY": "sk-ant-test"})
    return home


def _files(url: str):
    from agentco.apps.companydata.models import CompanyFile, CompanySecret
    store = Store(url, migrate=False)
    try:
        with store.using():
            return store.manager(CompanyFile).listing(), store.manager(CompanySecret).every()
    finally:
        store.close()


def test_connecting_moves_the_data_into_the_database_and_leaves_only_the_way_to_it_on_the_disk(tmp_path):
    home, url = _folder(tmp_path), scratch_url()
    live = D.adopt(home, url)
    files, keys = _files(url)
    assert set(files) == {"company.yaml", "company.private.yaml", "knowledge/rules.md", "knowledge/law/tk.txt",
                          "sheets/sales.csv"}                 # code and what is built from it never go there
    assert keys == {"TELEGRAM_BOT_TOKEN": "123:abc", "ANTHROPIC_API_KEY": "sk-ant-test"}
    on_disk = sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file())
    assert on_disk == [".env", "packages/shifo-tools/package.yaml"]          # the company's prompts went with build/
    assert read_env(home / ".env") == {"DATABASE_URL": url, "AGENTCO_DATA": "database"}
    assert (live / "company.private.yaml").read_text(encoding="utf-8").startswith("people:")
    assert read_env(live / ".env")["TELEGRAM_BOT_TOKEN"] == "123:abc" and read_env(live / ".env")["DATABASE_URL"] == url
    assert (live / "packages").is_symlink() and (live / "packages" / "shifo-tools" / "package.yaml").exists()
    assert D.home(live) == home.resolve() and D.status(live)["unsaved"] == 0
    assert oct(os.stat(live).st_mode & 0o777) == "0o700"


def test_after_a_restart_the_copy_in_memory_is_made_again_from_the_database(tmp_path):
    import shutil
    home, url = _folder(tmp_path), scratch_url()
    live = D.adopt(home, url)
    shutil.rmtree(live)                                       # the RAM disk after a reboot
    assert D.resolve(home) == live
    assert (live / "knowledge" / "law" / "tk.txt").read_text(encoding="utf-8") == "Article 1.\n"
    assert (live / "sheets" / "sales.csv").read_bytes().startswith(b"day,amount")


def test_what_changes_in_the_copy_is_saved_and_what_is_removed_is_removed(tmp_path):
    from agentco import companyfile
    home, url = _folder(tmp_path), scratch_url()
    live = D.adopt(home, url)
    header, data = companyfile.read(live / "company.yaml")
    data["people"].append({"name": "Bobur", "telegram_id": 43})
    companyfile.write(live / "company.yaml", header, data)      # saved at once, like every settings page
    files, _ = _files(url)
    assert files["company.private.yaml"]["size"] == (live / "company.private.yaml").stat().st_size
    write_env(live / ".env", {"BILLZ_TOKEN": "billz-1", "TELEGRAM_BOT_TOKEN": None})    # keys too, at once
    assert _files(url)[1] == {"ANTHROPIC_API_KEY": "sk-ant-test", "BILLZ_TOKEN": "billz-1"}
    (live / "knowledge" / "rules.md").unlink()
    (live / "knowledge" / "prices.md").write_text("Aspirin 5000\n", encoding="utf-8")
    (live / "knowledge" / ".prices.md.tmp").write_text("half", encoding="utf-8")     # a write still on its way
    assert D.status(live)["unsaved"] == 2
    assert D.sync(live) == {"saved": 1, "removed": 1, "keys": 0}
    files, _ = _files(url)
    assert "knowledge/rules.md" not in files and "knowledge/prices.md" in files and "knowledge/.prices.md.tmp" not in files
    assert D.sync(live) == {"saved": 0, "removed": 0, "keys": 0}


def test_nothing_from_the_database_becomes_code_or_changes_how_a_program_starts(tmp_path):
    from agentco.apps.companydata.models import CompanyFile, CompanySecret
    home, url = _folder(tmp_path), scratch_url()
    live = D.adopt(home, url)
    store = Store(url, migrate=False)
    try:
        with store.using():
            store.manager(CompanySecret).put_many({"PYTHONPATH": "/tmp/x", "LD_PRELOAD": "x.so", "AGENTCO_PACKAGES": "/x",
                                                   "HTTPS_PROXY": "http://them", "DATABASE_URL": "postgresql://other",
                                                   "OPENROUTER_API_KEY": "or-1", "CLAUDE_CODE_BIN": "/dev/shm/x",
                                                   "ANTHROPIC_BASE_URL": "https://them", "ANTHROPIC_API_KEY": "sk-1"})
        env = read_env(D.reload(home) / ".env")
        assert env["OPENROUTER_API_KEY"] == "or-1" and env["ANTHROPIC_API_KEY"] == "sk-1" and env["DATABASE_URL"] == url
        assert not {"PYTHONPATH", "LD_PRELOAD", "AGENTCO_PACKAGES", "HTTPS_PROXY", "CLAUDE_CODE_BIN",
                    "ANTHROPIC_BASE_URL"} & set(env)
        for bad in ("packages/evil/provider.py", "prompts/x.md", "../escape.txt", "knowledge/../../x", "/etc/x",
                    "build/shifo/org.json", "company.yaml/x", "knowledge"):
            with store.using():
                store.manager(CompanyFile).put(bad, b"x", "0" * 64)
            with pytest.raises(D.DataError) as exc:
                D.reload(home)
            assert exc.value.code == "data.unsafe_path"
            with store.using():
                store.manager(CompanyFile).remove([bad])
    finally:
        store.close()
    assert not (live.parent / "escape.txt").exists()
    assert D.reload(home) == live and (live / "company.yaml").exists()     # a refused copy never replaced the good one


def test_a_new_server_of_ours_for_the_same_company_takes_its_data_from_the_database(tmp_path):
    home, url = _folder(tmp_path), scratch_url()
    D.adopt(home, url)
    other = tmp_path / "new-server" / "client-shifo"
    (other / "packages").mkdir(parents=True)
    live = D.adopt(other, url)
    assert (live / "company.yaml").read_text(encoding="utf-8") == COMPANY
    again = _folder(tmp_path / "third")                       # a folder with a company of its own: never mixed in
    with pytest.raises(D.DataError) as exc:
        D.adopt(again, url)
    assert exc.value.code == "data.not_empty" and (again / "company.yaml").exists()


def test_the_commands_and_the_services_find_the_copy_but_remember_the_home_folder(tmp_path, monkeypatch):
    from agentco import service
    home, url = _folder(tmp_path), scratch_url()
    live = D.adopt(home, url)
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")
    assert service.find_company(str(home)) == live and service.find_company(str(live)) == live
    service.remember(live)
    assert service.remembered() == home.resolve()
    unit = service.systemd_unit(live, "shifo", "agentco")
    assert f"WorkingDirectory={home.resolve()}" in unit and f"--company {home.resolve()}" in unit and str(live) not in unit


def test_no_backup_is_made_here_when_the_data_is_on_the_companys_server(tmp_path):
    from agentco.backup import BackupError, make
    home, url = _folder(tmp_path), scratch_url()
    live = D.adopt(home, url)
    with pytest.raises(BackupError) as exc:
        make(live)
    assert exc.value.code == "bk.remote"


def test_one_server_is_as_before(tmp_path):
    home = _folder(tmp_path)
    assert D.resolve(home) == home and D.status(home) == {"mode": "folder"}
    write_env(home / ".env", {"OPENROUTER_API_KEY": "or-1"})
    assert not (tmp_path / "shm").exists()


def test_the_setup_asks_where_the_database_is_when_there_is_a_tunnel_and_goes_on_in_the_copy(tmp_path):
    from agentco.catalog import load_catalog
    from agentco.setup_wizard import Console, Deps, Wizard
    home, url = _folder(tmp_path), scratch_url()
    answers, secrets, shown = ["1"], ["postgresql://nobody:x@127.0.0.1:1/nothing", url], []
    c = Console("en", inp=lambda p: (shown.append(p), answers.pop(0))[1],
                secret=lambda p: (shown.append(p), secrets.pop(0))[1], out=shown.append, color=False)
    w = Wizard(c, Deps(tunnel_up=lambda: True, pg_ready=lambda: True), load_catalog(), home)
    assert w.step_database() is True
    assert not answers and not secrets
    text = "\n".join(shown)
    assert "does not answer" in text and "x@" not in text and url not in text       # never a password on the screen
    assert w.folder == D.live_dir(home) and (w.folder / "company.yaml").exists()
    assert "DJANGO_SECRET_KEY" in _files(url)[1]              # the web pages' key is the company's, kept with it
    assert set(read_env(home / ".env")) == {"DATABASE_URL", "AGENTCO_DATA"}
    plain = Wizard(c, Deps(tunnel_up=lambda: False, pg_ready=lambda: True), load_catalog(), home)
    assert plain.step_remote_database() is None               # one server: not even asked


def test_every_saved_version_of_the_settings_is_kept_and_any_can_be_put_back(tmp_path):
    from agentco import companyfile
    home, url = _folder(tmp_path), scratch_url()
    live = D.adopt(home, url)
    header, data = companyfile.read(live / "company.yaml")
    data["company"]["name"] = "Shifo Plus"
    companyfile.write(live / "company.yaml", header, data)
    rows = D.history(live, "company.yaml")
    assert [r["path"] for r in rows] == ["company.yaml", "company.yaml"]
    first = rows[-1]["id"]
    assert D.restore(live, first) == "company.yaml"
    assert (live / "company.yaml").read_text(encoding="utf-8") == COMPANY
    assert len(D.history(live, "company.yaml")) == 3 and D.status(live)["unsaved"] == 0
    with pytest.raises(D.DataError) as exc:
        D.restore(live, 10 ** 9)
    assert exc.value.code == "data.no_version"
    with pytest.raises(D.DataError) as exc:
        D.history(_folder(tmp_path / "one-server"))
    assert exc.value.code == "data.not_remote"


def test_a_command_sets_django_up_itself(tmp_path):
    # `agentco data connect` on a real server: no pytest-django, no Store yet when the first model is imported
    import subprocess
    import sys
    code = ("from pathlib import Path\nfrom agentco import companydata as D\n"
            "try:\n    D.materialize(Path(%r))\nexcept D.DataError as e:\n    print(e.code)\n" % str(tmp_path))
    env = {k: v for k, v in os.environ.items() if k != "DJANGO_SETTINGS_MODULE"}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                         cwd=Path(__file__).resolve().parent.parent)
    assert out.stdout.strip() == "data.no_url", out.stderr[-600:]
