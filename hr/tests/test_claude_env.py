"""The `claude` subprocess gets an allow-listed environment: a setup-token sign-in passes, other keys do not."""

from hrapp.runtime.llm import clean_env


def test_oauth_token_passes_and_others_do_not(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "tok-123")
    monkeypatch.setenv("DATABASE_URL", "postgres://x")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-1")
    env = clean_env()
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "tok-123"
    assert "DATABASE_URL" not in env and "TELEGRAM_BOT_TOKEN" not in env


def test_oauth_token_absent_when_not_set(monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in clean_env()
