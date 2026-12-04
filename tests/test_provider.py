"""The model-provider health watch (agentco/provider.py, scheduler.provider_watch): the owner is told on Telegram the
moment the Claude subscription or API key goes down, then once every 12 hours until it is connected again."""
import types
from datetime import datetime, timedelta
from unittest.mock import patch

from agentco import provider
from agentco.provider import ProviderState
from agentco.runtime.scheduler import provider_watch
from agentco.runtime.store import Store
from agentco.setup_text import MESSAGES
from test_auth import site  # noqa: F401 (a fixture)


def _engine(store, told):
    return types.SimpleNamespace(store=store, lang="en", notifier=lambda to, t: told.append((to, t)), llm=None)


def test_provider_watch_tells_the_owner_on_down_then_every_12h_and_clears():
    store, told = Store(), []
    eng = _engine(store, told)
    DOWN = ProviderState(False, "subscription", "cc.login")
    UP = ProviderState(True, "subscription", "cc.ok")
    t0 = datetime(2026, 11, 24, 9, 0)                                         # a 12-hour window ("A", before noon)
    with patch.object(provider, "state", return_value=DOWN):
        assert provider_watch(eng, t0) == "provider: down, owner told"        # instant on the transition
        assert provider_watch(eng, t0 + timedelta(minutes=5)) is None         # same 15-min probe slot: no re-probe
        assert provider_watch(eng, t0 + timedelta(minutes=20)) == "provider: down"   # still down, same 12h window
        assert provider_watch(eng, t0 + timedelta(hours=13)) == "provider: down, owner told"   # next 12h window
    with patch.object(provider, "state", return_value=UP):
        assert provider_watch(eng, t0 + timedelta(hours=14)) == "provider: back up, owner told"
        assert provider_watch(eng, t0 + timedelta(hours=14, minutes=20)) is None    # stays up: silence

    downs = [t for to, t in told if to == "owner" and t == MESSAGES["llm_down"]["en"]]
    backs = [t for to, t in told if t == MESSAGES["llm_back"]["en"]]
    assert len(downs) == 2 and len(backs) == 1                                # two down alerts (instant + 12h), one back

    from agentco.apps.operations.models import Switch
    with store.using():
        row = store.manager(Switch).state("llm_down")
    assert row is not None and row["active"] is False                         # the down-state cleared on recovery


def test_provider_state_treats_the_test_llm_as_connected():
    assert provider.state(types.SimpleNamespace(llm=object())).connected is True


# ------------------------------------------------------------------ the runtime's backend follows the company's .env
def test_live_llm_follows_the_env_with_no_restart_and_starts_even_with_nothing_connected(tmp_path, monkeypatch):
    from agentco.envfile import write_env
    from agentco.runtime.llm import AnthropicLLM, ClaudeCodeLLM, LiveLLM, NotConnectedLLM, make_llm
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    org = {"llm": {"provider": "anthropic"}}
    assert isinstance(make_llm(org, {"LLM_PROVIDER": "claude-code"}), ClaudeCodeLLM)     # the page's choice wins
    env = tmp_path / ".env"
    write_env(env, {"DATABASE_URL": "x"})
    live = LiveLLM(org, env)
    assert isinstance(live.backend(), NotConnectedLLM)                                    # no key: runs, but down
    assert provider.state(types.SimpleNamespace(llm=live)).connected is False
    monkeypatch.setattr(LiveLLM, "CHECK_SECONDS", 0)
    write_env(env, {"ANTHROPIC_API_KEY": "sk-ant-test-key"})
    import os
    os.utime(env, ns=(1, 2))                                                              # a changed file
    assert isinstance(live.backend(), AnthropicLLM) and live.backend().api_key == "sk-ant-test-key"
    write_env(env, {"LLM_PROVIDER": "claude-code"})
    os.utime(env, ns=(3, 4))
    assert isinstance(live.backend(), ClaudeCodeLLM)


# ------------------------------------------------------------------ connecting it from the business page
FAKE_CLAUDE = r'''#!{python}
import json, os, sys
state = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logged-in")
args = sys.argv[1:]
token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
if args[:2] == ["auth", "status"]:                 # like the real one: a token counts as signed in, unchecked
    print(json.dumps({{"loggedIn": os.path.exists(state) or bool(token), "subscriptionType": "max"}}))
    sys.exit(0)
if args[:2] == ["auth", "logout"]:
    if os.path.exists(state):
        os.remove(state)
    sys.exit(0)
if args[:1] == ["-p"]:
    sys.stdin.read()
    if token == "sk-ant-oat01-good" or (token is None and os.path.exists(state)):
        print(json.dumps({{"type": "result", "is_error": False, "result": "ok", "usage": {{}}}}))
    else:
        print(json.dumps({{"type": "result", "is_error": True, "api_error_status": 401,
                          "result": "Failed to authenticate. API Error: 401 OAuth access token is invalid."}}))
    sys.exit(0)
if args[:2] == ["auth", "login"]:
    url = "https://claude.com/cai/oauth/authorize?code=true&state=fake"
    sys.stdout.write("Use the url below to sign in\n\x1b]8;id=1;" + url + "\x1b\\" + url + "\x1b]8;;\x1b\\\n")
    sys.stdout.write("Paste code here if prompted > ")
    sys.stdout.flush()
    code = sys.stdin.readline().strip()
    if code == "good-code":
        open(state, "w").close()
        print("Login successful.")
        sys.exit(0)
    print("Invalid code")
    sys.exit(1)
sys.exit(2)
'''


def _fake_claude(tmp_path, monkeypatch):
    import os
    import sys
    exe = tmp_path / "bin" / "claude"
    exe.parent.mkdir()
    exe.write_text(FAKE_CLAUDE.format(python=sys.executable))
    os.chmod(exe, 0o755)
    monkeypatch.setenv("CLAUDE_CODE_BIN", str(exe))
    return exe


def test_an_api_key_is_checked_saved_and_never_sent_back(site, monkeypatch):  # noqa: F811
    from test_business_page import signed_in
    from agentco import checks
    from agentco.envfile import read_env
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    assert owner.call("GET", "/api/business/provider")[1]["connected"] is True             # nothing known yet
    status, body, _ = owner.call("POST", "/api/business/provider/key", {"key": "two words"})
    assert status == 400 and body["code"] == "provider.key_bad"
    monkeypatch.setattr(checks, "claude_key", lambda key, models: checks.Check(False, "claude.auth"))
    status, body, _ = owner.call("POST", "/api/business/provider/key", {"key": "sk-ant-wrong"})
    assert status == 400 and body["code"] == "claude.auth"
    assert "ANTHROPIC_API_KEY" not in read_env(server.company_dir / ".env")               # a rejected key is not kept
    monkeypatch.setattr(checks, "claude_key", lambda key, models: checks.Check(key == "sk-ant-right", "claude.ok"))
    status, body, _ = owner.call("POST", "/api/business/provider/key", {"key": "sk-ant-right"})
    assert status == 200 and body["connected"] is True and body["provider"] == "api"
    assert "sk-ant-right" not in str(body)
    env = read_env(server.company_dir / ".env")
    assert env["ANTHROPIC_API_KEY"] == "sk-ant-right" and env["LLM_PROVIDER"] == "anthropic"
    rows = engine.store.query("SELECT kind, detail FROM audit WHERE kind = 'provider.connected'")
    assert rows and "sk-ant-right" not in str(rows)
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")                             # settings.manage only
    assert viewer.call("POST", "/api/business/provider/key", {"key": "sk-ant-right"})[0] == 403


def test_the_subscription_is_signed_in_with_the_code_from_the_sign_in_page(site, tmp_path, monkeypatch):  # noqa: F811
    from test_business_page import signed_in
    from agentco.envfile import read_env
    _fake_claude(tmp_path, monkeypatch)
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    status, body, _ = owner.call("POST", "/api/business/provider/check", {})
    assert status == 200 and body["connected"] is False                                    # no API key in the test company
    assert owner.call("GET", "/api/business/provider")[1]["connected"] is False            # the indicator follows
    status, body, _ = owner.call("POST", "/api/business/provider/login/code", {"code": "good-code"})
    assert status == 400 and body["code"] == "provider.login_none"                         # nothing started yet
    status, body, _ = owner.call("POST", "/api/business/provider/login", {})
    assert status == 200 and body["url"] == "https://claude.com/cai/oauth/authorize?code=true&state=fake"
    status, body, _ = owner.call("POST", "/api/business/provider/login/code", {"code": "bad-code"})
    assert status == 400 and body["code"] == "provider.login_failed"
    assert "LLM_PROVIDER" not in read_env(server.company_dir / ".env")                     # nothing switched
    owner.call("POST", "/api/business/provider/login", {})
    status, body, _ = owner.call("POST", "/api/business/provider/login/code", {"code": "good-code"})
    assert status == 200 and body["connected"] is True and body["provider"] == "subscription"
    assert read_env(server.company_dir / ".env")["LLM_PROVIDER"] == "claude-code"
    assert owner.call("GET", "/api/business/provider")[1]["connected"] is True


# ------------------------------------------------------------------ the usage limit
def test_the_reset_is_read_from_what_the_provider_said():
    assert provider.limit_resets("Claude AI usage limit reached|1764090000").startswith("2025-11-25T")
    assert provider.limit_resets("You've hit your limit · resets 3pm (Asia/Tashkent)") == "3pm (Asia/Tashkent)"
    assert provider.limit_resets("5-hour limit reached ∙ resets 2am") == "2am"
    assert provider.limit_resets("Claude usage limit reached.") == ""
    from agentco.runtime.llm import ClaudeCodeError
    assert provider.limit_of(ClaudeCodeError("whatever", "cc.limit")) == "whatever"
    assert provider.limit_of(RuntimeError("Your credit balance is too low to access the Anthropic API"))
    assert provider.limit_of(ClaudeCodeError("Not logged in · Please run /login", "cc.login")) is None


class _LimitLLM:
    def __init__(self, text):
        self.text, self.calls = text, 0

    def complete(self, *args, **kwargs):
        from agentco.runtime.llm import ClaudeCodeError
        self.calls += 1
        raise ClaudeCodeError(self.text, "cc.limit")


def test_the_usage_limit_shows_on_the_heart_tells_the_owner_once_and_clears_after_the_reset(site, monkeypatch):  # noqa: F811
    import time
    import pytest
    from test_business_page import signed_in
    from agentco import checks
    from agentco.apps.operations.models import Switch
    from agentco.runtime.clock import company_now
    from agentco.runtime.llm import ClaudeCodeError, ScriptedLLM
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    told = []
    engine.notifier = lambda to, text: told.append((to, text))
    engine.llm = _LimitLLM(f"Claude AI usage limit reached|{int(time.time()) + 3600}")
    for _ in range(2):
        with pytest.raises(ClaudeCodeError):
            engine.run(engine.entry_agent(), "salom")
    body = owner.call("GET", "/api/business/provider")[1]
    assert body["connected"] is False and body["needs"] == "limit" and body["resets"]
    assert len(told) == 1 and told[0][0] == "owner" and told[0][1].startswith("⏳")      # once, not per question
    monkeypatch.setattr(checks, "claude_code_login", lambda binary=None, token=None: checks.Check(True, "cc.ok"))
    monkeypatch.setattr(checks, "claude_key", lambda key, models: checks.Check(True, "claude.ok"))
    assert owner.call("POST", "/api/business/provider/check", {})[1]["needs"] == "limit"   # signed in ≠ able to answer

    now = company_now((engine.org.get("company") or {}).get("timezone"))
    assert provider_watch(engine, now) == "provider: usage limit"                           # before the reset: no call
    assert engine.llm.calls == 2
    with engine.store.using():                                                              # the reset time has passed
        engine.store.manager(Switch).flip("llm_down", False, "system")
    provider.record_limit(engine, f"Claude AI usage limit reached|{int(time.time()) - 60}")
    engine.llm = ScriptedLLM(["ok"])
    assert provider_watch(engine, now + timedelta(minutes=15)) == "provider: limit over, owner told"
    assert owner.call("GET", "/api/business/provider")[1]["connected"] is True
    assert told[-1][0] == "owner" and told[-1][1] in MESSAGES["llm_back"].values()


def test_a_new_api_key_ends_the_limit_at_once(site, monkeypatch):  # noqa: F811
    from test_business_page import signed_in
    from agentco import checks
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    provider.record_limit(engine, "You've hit your limit · resets 3pm (Asia/Tashkent)")
    body = owner.call("GET", "/api/business/provider")[1]
    assert body["needs"] == "limit" and body["resets_text"] == "3pm (Asia/Tashkent)" and body["resets"] is None
    monkeypatch.setattr(checks, "claude_key", lambda key, models: checks.Check(True, "claude.ok"))
    body = owner.call("POST", "/api/business/provider/key", {"key": "sk-ant-right"})[1]
    assert body["connected"] is True and not body.get("needs")


# ------------------------------------------------------------------ the setup token, and disconnecting
def test_a_setup_token_is_checked_by_one_tiny_call_saved_and_never_sent_back(site, tmp_path, monkeypatch):  # noqa: F811
    from test_business_page import signed_in
    from agentco.envfile import read_env
    from agentco.runtime.llm import ClaudeCodeLLM, TOKEN_ENV, make_llm
    _fake_claude(tmp_path, monkeypatch)
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    status, body, _ = owner.call("POST", "/api/business/provider/token", {"token": "two words"})
    assert status == 400 and body["code"] == "provider.token_bad"
    status, body, _ = owner.call("POST", "/api/business/provider/token", {"token": "sk-ant-oat01-revoked"})
    assert status == 400 and body["code"] == "provider.token_bad"                          # Claude refused it (401)
    assert TOKEN_ENV not in read_env(server.company_dir / ".env")                           # a refused token is not kept
    status, body, _ = owner.call("POST", "/api/business/provider/token", {"token": "sk-ant-oat01-good"})
    assert status == 200 and body["connected"] is True and body["via"] == "token"
    assert "sk-ant-oat01-good" not in str(body)
    env = read_env(server.company_dir / ".env")
    assert env[TOKEN_ENV] == "sk-ant-oat01-good" and env["LLM_PROVIDER"] == "claude-code"
    llm = make_llm({"llm": {}}, env)
    assert isinstance(llm, ClaudeCodeLLM) and llm.token == "sk-ant-oat01-good"              # the runtime's claude gets it
    rows = engine.store.query("SELECT detail FROM audit WHERE kind = 'provider.connected'")
    assert rows and "sk-ant-oat01-good" not in str(rows)
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")                             # settings.manage only
    assert viewer.call("POST", "/api/business/provider/token", {"token": "sk-ant-oat01-good"})[0] == 403
    assert viewer.call("POST", "/api/business/provider/disconnect", {})[0] == 403


def test_the_claude_processes_get_the_token_and_nothing_else_of_claude(monkeypatch):
    from agentco.runtime.llm import TOKEN_ENV, clean_env
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv(TOKEN_ENV, "from-the-shell")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    assert not any(k.startswith(("CLAUDE", "ANTHROPIC")) for k in clean_env())
    env = clean_env("sk-ant-oat01-company")
    assert env[TOKEN_ENV] == "sk-ant-oat01-company" and "CLAUDECODE" not in env and "ANTHROPIC_API_KEY" not in env


def test_disconnect_cuts_the_subscription_off_so_another_account_can_be_connected(site, tmp_path, monkeypatch):  # noqa: F811
    from test_business_page import signed_in
    from agentco.envfile import read_env
    from agentco.runtime.llm import TOKEN_ENV, NotConnectedLLM, make_llm
    exe = _fake_claude(tmp_path, monkeypatch)
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    (exe.parent / "logged-in").touch()                                                     # signed in on this server too
    assert owner.call("POST", "/api/business/provider/token", {"token": "sk-ant-oat01-good"})[1]["connected"] is True
    status, body, _ = owner.call("POST", "/api/business/provider/disconnect", {})
    assert status == 200 and body["connected"] is False
    assert read_env(server.company_dir / ".env")[TOKEN_ENV] == ""                          # emptied: wins over the runtime's start
    assert not (exe.parent / "logged-in").exists()                                         # this server's sign-in ended
    assert owner.call("POST", "/api/business/provider/check", {})[1]["connected"] is False # and it stays cut off
    rows = engine.store.query("SELECT detail FROM audit WHERE kind = 'provider.disconnected'")
    assert rows
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-the-start")                       # an API key the runtime started with
    env = {**dict(__import__("os").environ), "ANTHROPIC_API_KEY": ""}                      # … emptied by Disconnect
    assert isinstance(make_llm({"llm": {}}, env), NotConnectedLLM)
    status, body, _ = owner.call("POST", "/api/business/provider/token", {"token": "sk-ant-oat01-good"})
    assert status == 200 and body["connected"] is True                                     # a new one connects as before


def test_a_refused_token_puts_the_heart_down_until_one_tiny_call_works_again(site, monkeypatch):  # noqa: F811
    import pytest
    from test_business_page import signed_in
    from agentco import checks
    from agentco.runtime.clock import company_now
    from agentco.runtime.llm import ClaudeCodeError, ScriptedLLM
    server, engine, _ = site
    owner = signed_in(server, engine, "egasi", "owner")
    told = []
    engine.notifier = lambda to, text: told.append((to, text))

    class Refused:
        def complete(self, *a, **k):
            raise ClaudeCodeError("Failed to authenticate. API Error: 401 OAuth access token is invalid.", "cc.login")
    engine.llm = Refused()
    with pytest.raises(ClaudeCodeError):
        engine.run(engine.entry_agent(), "salom")
    assert owner.call("GET", "/api/business/provider")[1]["connected"] is False
    assert told and told[0] == ("owner", MESSAGES["llm_down"][engine.lang if engine.lang in ("uz", "ru", "en") else "en"])
    monkeypatch.setattr(checks, "claude_code_login", lambda binary=None, token=None: checks.Check(True, "cc.ok"))
    monkeypatch.setattr(checks, "claude_key", lambda key, models: checks.Check(True, "claude.ok"))
    assert owner.call("POST", "/api/business/provider/check", {})[1]["connected"] is False # "signed in" proves nothing
    monkeypatch.setattr(provider, "state", lambda eng: ProviderState(True, "subscription", "cc.ok"))
    now = company_now((engine.org.get("company") or {}).get("timezone"))
    assert provider_watch(engine, now) == "provider: down"                                 # the tiny call still refused
    engine.llm = ScriptedLLM(["ok"])
    assert provider_watch(engine, now + timedelta(minutes=15)) == "provider: back up, owner told"
    assert owner.call("GET", "/api/business/provider")[1]["connected"] is True
