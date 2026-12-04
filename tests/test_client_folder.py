"""A client folder keeps the company's own data out of git, and its Claude out of the platform (agentco/client_folder/)."""
import json
import os
import subprocess

import pytest
import yaml

from agentco.catalog import load_catalog
from agentco.onboard import finalize, write_client_repo

from test_onboard import PHARMACY, ROOT

MARKET = ROOT / "marketplace"

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


@pytest.fixture()
def client(tmp_path):
    cfg, notes, questions = finalize(PHARMACY, load_catalog(MARKET), "shifo")
    return write_client_repo(tmp_path / "client-shifo", cfg, notes, questions, git=True)


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, env=GIT_ENV)


def test_the_owner_goes_to_the_private_file_and_git_ignores_the_companys_data(client):
    assert "people" not in yaml.safe_load((client / "company.yaml").read_text())
    assert yaml.safe_load((client / "company.private.yaml").read_text())["people"][0]["owner"] is True
    ignored = (client / ".gitignore").read_text().split()
    assert {"company.private.yaml", "knowledge/*", "!knowledge/README.md", "sheets/", ".env"} <= set(ignored)
    assert git(client, "config", "core.hooksPath").stdout.strip() == ".githooks"
    assert os.access(client / ".githooks" / "pre-commit", os.X_OK)
    assert "guard.py" in (client / ".claude" / "settings.json").read_text()


def test_the_teams_work_is_committed(client):
    (client / "packages" / "savdo-report").mkdir()
    (client / "packages" / "savdo-report" / "package.yaml").write_text("id: savdo-report\n")
    git(client, "add", "-A")
    done = git(client, "commit", "-qm", "first plan")
    assert done.returncode == 0, done.stderr
    tracked = git(client, "ls-files").stdout.split()
    assert "packages/savdo-report/package.yaml" in tracked and "knowledge/README.md" in tracked
    assert "company.yaml" not in tracked and "company.private.yaml" not in tracked      # the company's: on its server


@pytest.mark.parametrize("path, content", [
    ("company.yaml", "company: {id: shifo}\n"),
    ("company.private.yaml", "people: []\n"),
    ("knowledge/narxlar.docx", "prices"),
    ("sheets/savdo.csv", "sana,summa\n"),
    (".env", "ANTHROPIC_API_KEY=x\n"),
])
def test_the_companys_data_is_refused_even_when_forced_in(client, path, content):
    (client / path).parent.mkdir(parents=True, exist_ok=True)
    (client / path).write_text(content)
    git(client, "add", "-f", path)
    refused = git(client, "commit", "-qm", "data")
    assert refused.returncode != 0 and path in refused.stderr


def test_claude_in_a_client_folder_may_not_change_the_platform(client, tmp_path):
    platform = tmp_path / "Agentic"
    (platform / "agentco").mkdir(parents=True)
    (platform / "agentco" / "__init__.py").write_text("")
    (platform / "marketplace").mkdir()

    def hook(path):
        event = json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(path)}})
        return subprocess.run(["python3", str(client / ".claude" / "guard.py")], input=event, capture_output=True,
                              text=True)

    blocked = hook(platform / "agentco" / "engine.py")
    assert blocked.returncode == 2 and "issue" in blocked.stderr
    assert hook(platform / "marketplace" / "connectors" / "x" / "tools.py").returncode == 2
    assert hook(client / "packages" / "x" / "provider.py").returncode == 0
    assert hook(tmp_path / "notes.md").returncode == 0


def test_a_fresh_clone_is_told_to_switch_its_hook_on(client, tmp_path, capsys):
    from agentco import cli
    git(client, "add", "-A")
    git(client, "commit", "-qm", "first plan")
    clone = tmp_path / "teammate" / "client-shifo"
    subprocess.run(["git", "clone", "-q", str(client), str(clone)], check=True, env=GIT_ENV)
    assert not (clone / "company.yaml").exists()              # the draft is never in git: handed over with the zip
    (clone / "company.yaml").write_text((client / "company.yaml").read_text())
    cli.main(["plan", str(clone / "company.yaml")])
    err = capsys.readouterr().err
    assert "does not refuse the company's own data" in err and "config core.hooksPath .githooks" in err
    git(clone, "config", "core.hooksPath", ".githooks")
    cli.main(["plan", str(clone / "company.yaml")])
    assert "core.hooksPath" not in capsys.readouterr().err
