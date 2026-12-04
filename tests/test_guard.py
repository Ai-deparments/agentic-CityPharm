"""The guards that keep the platform team's files theirs and catch the usual mistakes (scripts/guard.py)."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("guard", ROOT / "scripts" / "guard.py")
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


@pytest.fixture(autouse=True)
def not_the_platform_team(monkeypatch):
    monkeypatch.delenv("AGENTCO_PLATFORM", raising=False)


@pytest.mark.parametrize("path", ["agentco/engine.py", "agentco/runtime/api.py", "frontend/src/App.tsx",
                                  ".github/workflows/install.yml", ".claude/settings.json", "Makefile",
                                  "CLAUDE.md", "./scripts/guard.py", "install.sh"])
def test_the_platform_teams_files(path):
    assert guard.is_platform_file(path)


@pytest.mark.parametrize("path", ["marketplace/connectors/billz/tools.py", "docs/teams.md", "tests/test_x.py",
                                  "web/js/catalog-data.js", "agentco-notes.md", "clients/examples/a/CLAUDE.md"])
def test_everyone_elses(path):
    assert not guard.is_platform_file(path)


def test_claude_may_not_edit_the_core_but_may_edit_the_marketplace(tmp_path):
    core = {"tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / "agentco" / "engine.py")}}
    why = guard.claude_refusal(core, root=tmp_path)
    assert why and "agentco/engine.py" in why and "issue" in why
    mkt = {"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / "marketplace" / "x.yaml")}}
    assert guard.claude_refusal(mkt, root=tmp_path) is None


def test_a_file_outside_the_repository_is_not_this_guards_to_stop(tmp_path):
    event = {"tool_name": "Write", "tool_input": {"file_path": str(tmp_path.parent / "client-x" / "company.yaml")}}
    assert guard.claude_refusal(event, root=tmp_path) is None


def test_the_platform_team_passes(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTCO_PLATFORM", "1")
    event = {"tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / "agentco" / "engine.py")}}
    assert guard.claude_refusal(event, root=tmp_path) is None
    assert guard.commit_refusal(["agentco/engine.py"]) is None


def test_a_commit_that_changes_the_core_is_refused():
    why = guard.commit_refusal(["marketplace/connectors/x/tools.py", "agentco/engine.py"])
    assert "agentco/engine.py" in why and "marketplace" not in why
    assert guard.commit_refusal(["marketplace/connectors/x/tools.py", "docs/integrations.md"]) is None


def test_secrets_are_caught_and_test_placeholders_are_not():
    key = "sk-ant-" + "a1" * 20
    token = "123456789:" + "A" * 35
    certain, possible = guard.secrets_in([("marketplace/c/tools.py", f'KEY = "{key}"'),
                                          ("docs/x.md", f"token {token}"),
                                          ("tests/test_setup.py", '"key.ask": "sk-ant-test"'),
                                          ("marketplace/c/tools.py", 'password = "correct-horse-battery-staple"')])
    assert certain == ["marketplace/c/tools.py: an Anthropic key", "docs/x.md: a Telegram bot token"]
    assert len(possible) == 1 and "password" in possible[0]


def test_english_text_without_its_uzbek():
    data = {"name": {"en": "Sales", "uz": "Savdo"}, "agents": [{"role": {"en": "Seller"}}]}
    assert guard.missing_uz(data) == ["/agents[0]/role"]
