"""Plug and play: ./install.sh → `agentco setup` (8 steps) → start / status / stop / doctor. Runs offline: Anthropic,
Telegram and the service manager are replaced by fakes; the background process test starts the real runtime."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest
import yaml

from agentco import service, setup_wizard
from agentco.catalog import load_catalog
from agentco.checks import Check, telegram_error_code
from agentco.envfile import read_env, write_env
from agentco.onboard import finalize
from agentco.resolver import load_company, resolve
from agentco.runtime.telegram import TelegramError
from agentco.schema import CompanyConfig, slug
from agentco.setup_wizard import Console, Deps, save_company

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    """Never touch this checkout's own .agentco/ pointer or the user's real companies."""
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


class Script:
    """Scripted terminal: answers in order; records everything shown."""

    def __init__(self, answers, secrets):
        self.answers, self.secrets, self.out = list(answers), list(secrets), []

    def inp(self, prompt):
        self.out.append(prompt)
        if not self.answers:
            asked = "\n  ".join([o for o in self.out if o.rstrip().endswith(("]:", "?", ":"))][-14:])
            raise AssertionError(f"no scripted answer left for: {prompt}\nlast questions:\n  {asked}")
        a = self.answers.pop(0)
        if a is KeyboardInterrupt:
            raise KeyboardInterrupt
        return a

    def secret(self, prompt):
        self.out.append(prompt)
        if not self.secrets:
            asked = "\n  ".join([o for o in self.out if o.rstrip().endswith(("]:", "?", ":"))][-14:])
            raise AssertionError(f"no scripted secret left for: {prompt}\nlast questions:\n  {asked}")
        a = self.secrets.pop(0)
        if a is KeyboardInterrupt:
            raise KeyboardInterrupt
        return a

    def console(self, lang="uz"):
        return Console(lang, inp=self.inp, secret=self.secret, out=self.out.append, color=False)

    @property
    def text(self):
        return "\n".join(self.out)


class FakeTelegram:
    def __init__(self, updates):
        self.updates, self.calls, self.sent = list(updates), [], []

    def __call__(self, token, method, **params):
        self.calls.append((method, params))
        if method == "getMe":
            if token != "123:ABC":
                raise TelegramError("getMe", "Unauthorized", 401)
            return {"id": 99, "username": "shifo_ai_bot"}
        if method == "sendMessage":
            self.sent.append(params)
            return {}
        if method == "getUpdates":
            return [self.updates.pop(0)] if self.updates and params.get("timeout", 0) > 0 else []
        raise AssertionError(method)


DRAFT = {"company": {"industry_pack": "retail-clothing"},
         "departments": {"taminot": {"enabled": True}, "data": {"enabled": True, "agents_off": ["clearance"]}, "hr": {"enabled": True},
                         "moliya": {"enabled": True, "agents_off": ["hisobchi", "auditor"]}, "marketing": {"enabled": False},
                         "savdo": {"enabled": False}, "cx": {"enabled": False}, "bi": {"enabled": False}},
         "reasons": ["Stock and purchasing are the pain points"], "questions": ["Do they sell online?"]}


def _scratch_url():
    from agentco.runtime.store import scratch_url
    return scratch_url()


def deps(tg=None, **over):
    calls = {"smoke": 0, "start": 0, "service": 0, "suggest": 0}

    def suggest(text, cat, provider, key):
        calls["suggest"] += 1
        calls["provider"] = provider
        assert "Chilonzor" in text and (key == "sk-ant-test" or provider == "claude-code")
        return json.loads(json.dumps(DRAFT))

    def smoke(folder, lang):
        calls["smoke"] += 1
        return "Salom! Men COO man.", 0.012

    def start(folder, announce=False):
        calls["start"] += 1
        assert announce
        return {"running": True, "pid": 4242, "log": str(folder / "logs" / "runtime.log")}

    def install(folder):
        calls["service"] += 1
        return {"installed": True, "kind": "systemd", "path": "/etc/systemd/system/agentco-x.service"}

    d = Deps(check_claude=lambda key, models: Check(key == "sk-ant-test", "claude.ok" if key == "sk-ant-test" else "claude.auth"),
             suggest=suggest, tg=tg or FakeTelegram([]), reachable=lambda host: True, smoke_test=smoke, start=start,
             install_service=install, owner_wait_seconds=0.5, platform="linux",
             find_claude=lambda: None, claude_code_status=lambda exe: Check(False, "cc.missing"),
             pg_ready=lambda: True, database=lambda folder, company_id: _scratch_url())
    for k, v in over.items():
        setattr(d, k, v)
    return d, calls


OWNER_MSG = {"update_id": 10, "message": {"chat": {"id": 555, "type": "private"},
                                          "from": {"id": 555, "first_name": "Aziz", "last_name": "Karimov", "username": "aziz"}, "text": "/start"}}
GROUP_ADD = {"update_id": 11, "my_chat_member": {"chat": {"id": -100123, "type": "supergroup", "title": "Ta'minot jamoasi"},
                                                 "new_chat_member": {"status": "member"}}}


def test_full_setup_from_zero_to_running(tmp_path):
    folder = tmp_path / "client-shifo"
    answers = ["Shifo Dorixona", "12 ta dorixona; qoldiq tugab qoladi, xarid Excel'da", "1", "Chilonzor, Yunusobod", "Dori, Vitaminlar",
               "", "",                          # time zone, currency: defaults
               "15",                            # daily limit
               "",                              # let Claude suggest: yes (the departments are shown, not asked)
               "",                              # connect Telegram: yes
               "",                              # the message came from the owner: yes
               "ha", "", "4",                   # link groups: yes; Enter when added; the group is department #4 (Ta'minot)
               "",                              # save: yes (connections and documents are shown, not asked)
               "", "", ""]                      # test, start, auto-start: yes
    script = Script(answers, ["sk-ant-test", "123:ABC"])
    tg = FakeTelegram([OWNER_MSG, GROUP_ADD])
    d, calls = deps(tg)
    result = setup_wizard.run(str(folder), console=script.console("uz"), deps=d, marketplace=MARKET)
    assert result == folder.resolve(), script.text[-2000:]

    cfg = load_company(folder / "company.yaml")
    assert cfg.company.name == "Shifo Dorixona" and cfg.company.id == "shifo-dorixona" and cfg.company.language == "uz"
    assert cfg.company.locations == ["Chilonzor", "Yunusobod"] and cfg.company.timezone == "Asia/Tashkent"
    assert cfg.llm.daily_budget_usd == 15
    assert cfg.people[0].telegram_id == 555 and cfg.people[0].owner and cfg.channels.owner_chat == "555"
    assert cfg.departments["taminot"].telegram_chat == "-100123"
    plan = resolve(load_catalog(MARKET, company_dir=folder), cfg)
    assert plan.ok and "taminot" in plan.departments and "moliya.kassir#chilonzor" in plan.agents and "knowledge" in plan.packages

    env_file = folder / ".env"
    env = read_env(env_file)
    assert env.pop("DATABASE_URL").startswith("postgresql://")            # setup made the company's own database
    assert len(env.pop("DJANGO_SECRET_KEY")) >= 50                         # and the web pages' own secret key
    assert env == {"ANTHROPIC_API_KEY": "sk-ant-test", "TELEGRAM_BOT_TOKEN": "123:ABC"}
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    written = (folder / "company.yaml").read_text()
    assert "sk-ant" not in written and "123:ABC" not in written          # secrets only in .env
    assert (folder / "build" / "shifo-dorixona" / "org.json").exists()
    assert (folder / "knowledge").is_dir() and ".env" in (folder / ".gitignore").read_text()
    assert not (folder / ".setup-progress.json").exists()
    assert service.remembered() == folder.resolve()

    assert calls == {"smoke": 1, "start": 1, "service": 1, "suggest": 1, "provider": "anthropic"}
    assert tg.sent and tg.sent[0]["chat_id"] == 555 and "Shifo Dorixona" in tg.sent[0]["text"]     # Uzbek welcome to the owner
    assert tg.calls[-1] == ("getUpdates", {"offset": 12, "timeout": 0})                              # setup messages marked read
    assert "Stock and purchasing" in script.text and "Salom! Men COO man." in script.text
    from agentco.apps.accounts.services import auth_for                                         # no sign-up page: the owner's web account
    auth = auth_for(folder)                                                   # was seeded, its one-time password shown
    try:
        [owner] = auth.accounts.list()
    finally:
        auth.close()
    assert owner["roles"] == ["owner"] and owner["must_change_password"] is True
    assert f"foydalanuvchi nomi {owner['username']}, bir martalik parol" in script.text


def test_setup_without_key_or_telegram_still_produces_a_valid_company(tmp_path):
    folder = tmp_path / "client-quyosh"
    answers = ["Quyosh Energiya", "Quyosh panellari o'rnatamiz", "3", "Toshkent, Samarqand", "", "", "",
               "",                  # daily limit default
               "3",                 # template: solar (its departments are shown, not asked)
               "n",                 # no Telegram
               "Otabek",            # owner's name
               "y",                 # save (the systems and documents are shown, not asked)
               ]
    script = Script(answers, [""])
    d, calls = deps()
    assert setup_wizard.run(str(folder), console=script.console("en"), deps=d, marketplace=MARKET) == folder.resolve()
    cfg = load_company(folder / "company.yaml")
    assert cfg.company.industry_pack == "solar" and cfg.people[0].name == "Otabek" and cfg.people[0].telegram_id is None
    assert cfg.company.language == "en" and "loyiha" in resolve(load_catalog(MARKET), cfg).departments
    assert sorted(read_env(folder / ".env")) == ["DATABASE_URL", "DJANGO_SECRET_KEY"]   # no key or token: its own database
    assert calls["suggest"] == 0 and calls["start"] == 0 and "there is no Claude API key" in script.text and "Claude subscription" in script.text
    assert "Odoo (" in script.text and "demo data for now" in script.text            # shown with its state, never asked


def test_setup_asks_nothing_the_web_pages_do_later(tmp_path):
    """Fast setup: the departments, the systems and the documents are shown, never asked: the web pages change them
    (Departments, Connections, Knowledge)."""
    folder = tmp_path / "client-shifo"
    answers = ["Shifo Dorixona", "12 pharmacies; stock runs out", "3", "Chilonzor", "", "", "",  # about the company (English)
               "",                  # daily limit
               "",                  # let Claude choose the departments: yes
               "n", "Aziz",         # no Telegram; the owner's name
               "",                  # save
               "", "", ""]          # test, start, auto-start
    script = Script(answers, ["sk-ant-test"])
    d, calls = deps()
    assert setup_wizard.run(str(folder), console=script.console("en"), deps=d, marketplace=MARKET) == folder.resolve()
    assert not script.answers and not script.secrets and calls["start"] == 1, script.text[-2000:]
    for removed in ("Change with +N", "to the real system now", "is not in .env yet", "Copy documents", "(hidden)"):
        assert removed not in script.text, removed
    assert "Departments (✓ = included)" in script.text and "demo data for now" in script.text     # shown, as they are
    assert "on the web pages (Departments)" in script.text
    assert "on the web pages (Connections)" in script.text and "on the web pages (Knowledge)" in script.text
    assert sorted(read_env(folder / ".env")) == ["ANTHROPIC_API_KEY", "DATABASE_URL", "DJANGO_SECRET_KEY"]


def test_interrupted_setup_continues_where_it_stopped(tmp_path):
    folder = tmp_path / "client-apteka"
    first = Script(["Аптека Шифо", "Dorixonalar tarmog'i", "2", "", "", "", ""], [KeyboardInterrupt])
    assert setup_wizard.run(str(folder), console=first.console("en"), deps=deps()[0], marketplace=MARKET) is None
    assert "run ./bin/agentco setup again" in first.text
    saved = json.loads((folder / ".setup-progress.json").read_text())
    assert saved["description"] == "Dorixonalar tarmog'i" and saved["language"] == "ru"
    second = Script(["Аптека Шифо", "", "", "", "", "", "", "", ""], [KeyboardInterrupt])     # Enter keeps every saved answer
    setup_wizard.run(str(folder), console=second.console("en"), deps=deps()[0], marketplace=MARKET)
    assert "Continue it?" in second.text and "[Dorixonalar tarmog'i]" in second.text
    assert slug("Аптека Шифо") == "apteka-shifo" and slug("O'zbekiston Savdo") == "ozbekiston-savdo"


def test_menu_changes_departments_of_an_installed_company(tmp_path):
    cat = load_catalog(MARKET)
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    folder = save_company(tmp_path / "client-demo-burger", cfg, notes, qs)
    ids = [d.id for d in sorted(cat.departments.values(), key=lambda d: d.number) if not d.always_on and not d.package]
    script = Script(["3", f"+{ids.index('yuridik') + 1}", "", "0"], [])
    setup_wizard.run(str(folder), console=script.console("en"), deps=deps()[0], marketplace=MARKET)
    assert load_company(folder / "company.yaml").departments["yuridik"] is True
    assert (folder / "company.yaml.bak").exists() is False and (folder / "build" / "demo-burger" / "org.json").exists()


def test_env_file_is_private_and_merges(tmp_path):
    p = tmp_path / ".env"
    write_env(p, {"A": "1", "B": "two words"})
    write_env(p, {"A": None, "C": 'has "quote"'})
    assert read_env(p) == {"B": "two words", "C": 'has "quote"'}
    assert stat.S_IMODE(p.stat().st_mode) == 0o600 and p.read_text().startswith("# Secrets")


def test_cyrillic_branches_get_readable_copy_ids():
    cfg = CompanyConfig(company={"id": "t", "name": "T", "industry_pack": "fast-food", "locations": ["Чиланзор", "Юнусобод"]},
                        departments={"moliya": True}, people=[{"name": "O", "owner": True}])
    plan = resolve(load_catalog(MARKET), cfg)
    assert {"moliya.kassir#chilanzor", "moliya.kassir#yunusobod"} <= set(plan.agents)


def _installed(tmp_path, key="sk-ant-dummy"):
    from agentco.runtime.store import scratch_url
    cat = load_catalog(MARKET)
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["backup"] = {"enabled": False}          # test companies share one test database: no backups of it
    folder = save_company(tmp_path / "client-demo-burger", cfg, notes, qs)
    write_env(folder / ".env", {"DATABASE_URL": scratch_url()})             # the company's own (test) database
    if key:
        write_env(folder / ".env", {"ANTHROPIC_API_KEY": key})
    return folder


def test_menu_shows_a_missing_key_the_connections_page_takes_and_doctor_flags_it(tmp_path):
    from agentco.apps.pages.services.data import Data
    folder = _installed(tmp_path)
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["connectors"]["jobs"] = {"use": "hh", "mode": "real"}
    (folder / "company.yaml").write_text(yaml.safe_dump(data))
    before = (folder / "company.yaml").read_text()
    ok = {"check_claude": lambda key, models: Check(True, "claude.ok"), "check_telegram": lambda token: Check(True, "tg.ok")}
    assert ("dr.conn_env", False, "dr.conn_env.fix", {"name": "HeadHunter (hh.uz)", "env": "HH_TOKEN", "id": "hh"}) in \
        service.doctor(folder, **ok)
    script = Script(["5", "0"], [])                           # Connections: shown, nothing asked; exit
    setup_wizard.run(str(folder), console=script.console("en"), deps=deps()[0], marketplace=MARKET)
    assert "real system, but HH_TOKEN is missing" in script.text and "on the web pages (Connections)" in script.text
    assert "real system, but OPENROUTER_API_KEY is missing" in script.text      # voice, which company.yaml need not name
    assert (folder / "company.yaml").read_text() == before and not (folder / ".setup-progress.json").exists()
    Data(folder, marketplace=MARKET, restart=lambda d: False).connect("hh", {"HH_TOKEN": "hh-secret"}, "en")   # the page
    assert read_env(folder / ".env")["HH_TOKEN"] == "hh-secret"
    assert [c[3]["id"] for c in service.doctor(folder, **ok) if c[0] == "dr.conn_env"] == ["openrouter", "openrouter-tts"]


def test_menu_adds_a_department_bot_and_an_api_then_removes_one(tmp_path):
    folder = _installed(tmp_path)
    org = json.loads(service.ensure_build(folder).read_text())
    heads = [d for d in org["departments"] if d != "leadership" and service.department_head(org, d)]
    tg = FakeTelegram([])
    script = Script(["4", "2", str(heads.index("hr") + 2), "", "",       # fronts → a bot → HR (after the CEO) → name, label
                     "4", "3", "", "", "", "", "", "",                    # fronts → an API → name, label, acts for nobody,
                                                                          # not as the owner, no approvals, not online now
                     "4", "5",                                            # fronts → list
                     "4", "4", "2",                                       # fronts → remove → the second extra front (app)
                     "0"], ["123:ABC"])
    setup_wizard.run(str(folder), console=script.console("en"), deps=deps(tg=tg)[0], marketplace=MARKET)
    fronts = yaml.safe_load((folder / "company.yaml").read_text())["fronts"]
    assert fronts == {"hr": {"type": "telegram", "label": "HR Departamenti bot", "entry": "hr", "reach": ["hr"]}}
    env = read_env(folder / ".env")
    assert env["HR_BOT_TOKEN"] == "123:ABC" and "APP_API_KEY" not in env and "123:ABC" not in script.text
    assert "HR Departamenti bot: Telegram bot @shifo_ai_bot" in script.text and "App: HTTP API at http://127.0.0.1:8300" in script.text
    assert "● hr" in script.text and "- app removed" in script.text


def test_start_status_stop_the_real_runtime(tmp_path):
    folder = _installed(tmp_path)
    st = service.start(folder, wait=60)
    try:
        assert st["running"] and not st.get("slow"), service._tail(folder / "logs" / "runtime.log")
        assert service.running_pid(folder) == st["pid"]
        log = (folder / "logs" / "runtime.log").read_text()
        assert "Agent Company is running: Demo Burger" in log and "Telegram off" in log
        s = service.status(folder)
        assert s["running"] and s["agents"] >= 20 and s["owner"] is None and s["spent"] == 0
        assert service.start(folder)["already"]
        assert (folder / "run" / "heartbeat").exists() and not (folder / "data").exists()   # no data in the folder
    finally:
        service.stop(folder)
    assert service.running_pid(folder) is None and not service.status(folder)["running"]


def test_start_refuses_without_a_key_and_rebuilds_after_changes(tmp_path):
    folder = _installed(tmp_path, key=None)
    with pytest.raises(service.ServiceError) as exc:
        service.start(folder)
    assert exc.value.code == "no_key"
    org = service.ensure_build(folder)
    first = org.stat().st_mtime
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["company"]["name"] = "Demo Burger 2"
    (folder / "company.yaml").write_text(yaml.safe_dump(data))
    os.utime(folder / "company.yaml", (first + 5, first + 5))
    assert json.loads(service.ensure_build(folder).read_text())["company"]["name"] == "Demo Burger 2"


def test_autostart_units(tmp_path):
    folder = _installed(tmp_path)
    unit = service.systemd_unit(folder, "agentco-demo-burger", "aziz", "/opt/ac/.venv/bin/python")
    assert "ExecStart=/opt/ac/.venv/bin/python -m agentco run --company" in unit and "Restart=always" in unit and "User=aziz" in unit
    plist = service.launchd_plist(folder, "uz.agentco.demo-burger", "/opt/ac/.venv/bin/python").decode()
    assert "<string>run</string>" in plist and "<key>KeepAlive</key>" in plist
    res = service.install_service(folder, dry_run=True)
    assert res["installed"] is False and res["kind"] in ("launchd", "systemd", "unsupported")


def test_doctor_explains_problems(tmp_path):
    folder = _installed(tmp_path)
    ok_tg = lambda token: Check(True, "tg.ok", "@x")    # noqa: E731
    report = {code: (ok, fix) for code, ok, fix, _ in service.doctor(folder, check_claude=lambda k, m: Check(True, "claude.ok", ", ".join(m)),
                                                                      check_telegram=ok_tg)}
    assert report["dr.plan_ok"][0] and report["claude.ok"][0] and report["tg.missing"][0]
    assert report["dr.stopped"] == (False, "dr.stopped.fix")
    bad = {code: (ok, fix) for code, ok, fix, _ in service.doctor(folder, check_claude=lambda k, m: Check(False, "claude.auth"), check_telegram=ok_tg)}
    assert bad["claude.auth"] == (False, "claude.auth.fix")
    os.chmod(folder / ".env", 0o644)
    assert "dr.env_perm" in {c for c, *_ in service.doctor(folder, check_claude=lambda k, m: Check(True, "claude.ok"), check_telegram=ok_tg)}


def test_telegram_errors_map_to_fixable_codes():
    assert telegram_error_code(TelegramError("getMe", "Unauthorized", 401)) == "tg.bad"
    assert telegram_error_code(TelegramError("getUpdates", "Conflict: can't use getUpdates method while webhook is active", 409)) == "tg.webhook"
    assert telegram_error_code(TelegramError("getUpdates", "Conflict: terminated by other getUpdates request", 409)) == "tg.busy"
    assert telegram_error_code(OSError("connection refused")) == "tg.network"


def test_llm_request_shape_for_each_tier():
    from agentco.runtime.llm import AnthropicLLM

    class FakeMessages:
        def __init__(self):
            self.kwargs = None

        def create(self, **kwargs):
            self.kwargs = kwargs

            class R:
                content, stop_reason = [], "end_turn"

                class usage:
                    input_tokens = output_tokens = cache_read_input_tokens = cache_creation_input_tokens = 0
            return R

    llm = AnthropicLLM.__new__(AnthropicLLM)
    llm.max_tokens = 16000
    llm.client = type("C", (), {"messages": FakeMessages()})()
    llm.complete("claude-haiku-4-5", "T1", [], [{"role": "user", "content": "x"}], [])
    k = llm.client.messages.kwargs
    assert "tools" not in k and "extra_body" not in k and k["max_tokens"] == 16000
    llm.complete("claude-opus-5-5", "T3", [], [{"role": "user", "content": "x"}], [{"name": "b", "description": "", "input_schema": {}}])
    k = llm.client.messages.kwargs
    assert k["extra_body"] == {"output_config": {"effort": "high"}} and k["tools"][-1]["cache_control"] == {"type": "ephemeral"}
    llm.complete("claude-haiku-5-5", "T1", [], [{"role": "user", "content": "x"}], [])
    assert llm.client.messages.kwargs["extra_body"] == {"output_config": {"effort": "low"}}     # Haiku 5.5 takes effort


def test_haiku_5_5_is_priced_on_its_two_rate_cards():
    from agentco.runtime.llm import cost_usd
    short = {"input_tokens": 2000, "output_tokens": 1000, "cache_read_input_tokens": 50000, "cache_creation_input_tokens": 4000}
    assert cost_usd("claude-haiku-5-5", short) == pytest.approx((2000 * 0.10 + 1000 * 0.50 + 50000 * 0.01 + 4000 * 0.125) / 1e6)
    assert cost_usd("claude-haiku-5-5", short) * 20 == pytest.approx(cost_usd("claude-sonnet-5-5", short))
    long = {**short, "cache_read_input_tokens": 98001}                  # 104,001 tokens read: the long card, for all of it
    assert cost_usd("claude-haiku-5-5", long) == pytest.approx((2000 * 0.50 + 1000 * 2.50 + 98001 * 0.05 + 4000 * 0.625) / 1e6)
    assert cost_usd("claude-sonnet-5-5", long) > cost_usd("claude-haiku-5-5", long)


def test_mcp_endpoint_is_local_by_default(tmp_path):
    folder = _installed(tmp_path)
    assert service.runtime_env(folder)["AGENTCO_MCP_HOST"] == "127.0.0.1"
    assert read_env(folder / ".env")["ANTHROPIC_API_KEY"] == service.runtime_env(folder)["ANTHROPIC_API_KEY"]


# ------------------------------------------------------------------ subscription mode (Claude Code, testing only)

FAKE_CLAUDE = """#!{python}
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
if args[:2] == ["auth", "status"]:
    print(json.dumps({{"loggedIn": not os.path.exists(os.path.join(here, "logged-out")), "email": "owner@example.com"}}))
    sys.exit(0)
prompt = sys.stdin.read()
with open(os.path.join(here, "calls.jsonl"), "a") as f:
    f.write(json.dumps({{"args": args, "env": sorted(os.environ), "cwd": os.getcwd(), "prompt": prompt,
                        "system": open(args[args.index("--system-prompt-file") + 1]).read()}}) + "\\n")
if os.path.exists(os.path.join(here, "logged-out")):
    print(json.dumps({{"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}}))
    sys.exit(1)
schema = json.loads(args[args.index("--json-schema") + 1]) if "--json-schema" in args else {{}}
names = schema.get("properties", {{}}).get("tool_calls", {{}}).get("items", {{}}).get("properties", {{}}).get("name", {{}}).get("enum", [])
pos = [n for n in names if n.startswith("pos__")]
if pos and "[Tool results]" not in prompt and os.path.exists(os.path.join(here, "native")):
    # what Sonnet really did: call the tool natively, then carry on as if it had failed (must be cut off by the bridge)
    print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "id": "t1", "name": pos[0], "input": {{"date": "2026-09-28"}}}}]}}}}), flush=True)
    import time; time.sleep(30)
    print(json.dumps({{"type": "result", "is_error": False, "structured_output": {{"answer": "the system is unavailable"}}}}))
    sys.exit(0)
if pos and "[Tool results]" not in prompt:
    out = {{"tool_calls": [{{"name": pos[0], "input": {{}}}}]}}
elif pos:   # what claude-haiku-4-5 really did in the live check: the final answer AND the same call again
    out = {{"answer": "Tayyor: tool result seen", "tool_calls": [{{"name": pos[0], "input": {{}}}}]}}
else:
    out = {{"answer": "Tayyor: hello"}}
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": json.dumps(out), "structured_output": out,
                   "usage": {{"input_tokens": 120, "output_tokens": 30}}}}))
"""


@pytest.fixture()
def fake_claude(tmp_path, monkeypatch):
    d = tmp_path / "fakebin"
    d.mkdir()
    exe = d / "claude"
    exe.write_text(FAKE_CLAUDE.format(python=sys.executable))
    exe.chmod(0o755)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-must-not-leak")        # must not reach the subprocess
    monkeypatch.setenv("CLAUDECODE", "1")
    return exe


def _calls(exe):
    return [json.loads(line) for line in (exe.parent / "calls.jsonl").read_text().splitlines()]


def test_subscription_backend_runs_the_engine_loop_isolated(tmp_path, fake_claude):
    from agentco.bundle import client_org
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ClaudeCodeLLM
    from agentco.runtime.store import Store
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "retail-clothing"}}, cat)
    cfg["llm"] = {"provider": "claude-code"}
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    agent = next(a for a, v in org["agents"].items() if any(t.startswith("pos:") for t in v["tools"]) and v["tier"] == "T2")
    store = Store()
    engine = Engine(org, ClaudeCodeLLM(binary=str(fake_claude)), store, packages_path=[])
    turn = engine.run(agent, "Bugun qancha sotdik?")
    assert turn.text == "Tayyor: tool result seen" and len(turn.tool_calls) == 1 and turn.tool_calls[0].startswith("pos__")
    first, second = _calls(fake_claude)                      # the repeated call was dropped: two steps, not twelve
    a = first["args"]
    assert a[a.index("--tools") + 1] == "" and a[a.index("--setting-sources") + 1] == "local"
    assert "--no-session-persistence" in a and "--strict-mcp-config" in a and a[a.index("--model") + 1] == "sonnet"
    assert not [k for k in first["env"] if k.startswith(("CLAUDE", "ANTHROPIC"))]       # no API key, no session variables
    assert "HOW TO WORK HERE" in first["system"] and "Bugun qancha sotdik?" in first["prompt"]
    assert "[Tool results]" in second["prompt"] and "agentco-claude-code" in first["cwd"]
    assert store.spent_today() == 0                                                         # a subscription costs nothing per token


def test_subscription_errors_are_explained(tmp_path, fake_claude):
    from agentco.checks import claude_code_login, claude_error
    from agentco.runtime.llm import ClaudeCodeError, run_claude_code
    assert claude_code_login(str(fake_claude)).ok
    (fake_claude.parent / "logged-out").write_text("")
    assert claude_code_login(str(fake_claude)).code == "cc.login"
    with pytest.raises(ClaudeCodeError) as exc:
        run_claude_code("hi", "sys", "haiku", binary=str(fake_claude))
    assert claude_error(exc.value).code == "cc.login"
    assert claude_code_login(str(tmp_path / "nope")).code in ("cc.missing", "cc.ok", "cc.login")   # falls back to a real claude if installed


def test_setup_with_subscription_instead_of_api_key(tmp_path):
    folder = tmp_path / "client-sub"
    status = iter([Check(False, "cc.login"), Check(True, "cc.ok", "owner@example.com")])
    d, calls = deps(find_claude=lambda: "/opt/fake/claude", claude_code_status=lambda exe: next(status))
    answers = ["Shifo Dorixona", "12 ta dorixona", "1", "Chilonzor", "", "", "",
               "2",           # how the AI runs: the subscription on this computer (asked first, before any key)
               "",            # signed in now, check again: yes
               "",            # let Claude suggest: yes (through the subscription; the departments are shown, not asked)
               "n", "Aziz",   # no Telegram; owner's name
               "", "", "", "n"]  # save; test; start; auto-start: no
    script = Script(answers, [""])
    assert setup_wizard.run(str(folder), console=script.console("en"), deps=d, marketplace=MARKET) == folder.resolve(), script.text[-1500:]
    cfg = load_company(folder / "company.yaml")
    assert cfg.llm.provider == "claude-code" and calls["provider"] == "claude-code"
    assert {k: v for k, v in read_env(folder / ".env").items()
            if k not in ("DATABASE_URL", "DJANGO_SECRET_KEY")} == {"CLAUDE_CODE_BIN": "/opt/fake/claude"}
    assert calls["smoke"] == 1 and calls["start"] == 1 and calls["service"] == 0
    assert "claude auth login" in script.text and "testing only" not in script.text   # the owner's choice, not only tests
    assert "help improve Claude" in script.text                          # training is that account's setting: said
    assert "Daily spending limit" not in script.text                     # a subscription is not billed per use: no limit asked
    assert "$0.02" not in script.text and "costs about" not in script.text   # nor a price for the first question
    assert "/month" not in script.text and "/mo" not in script.text        # nor an estimate of API costs per month
    assert "Paste the Claude API key" not in script.text                 # the subscription chosen: no key asked
    assert "Daily limit" not in script.text                              # nor shown in the review


def test_subscription_company_starts_without_an_api_key(tmp_path, fake_claude):
    folder = _installed(tmp_path, key=None)
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["llm"] = {"provider": "claude-code"}
    (folder / "company.yaml").write_text(yaml.safe_dump(data))
    write_env(folder / ".env", {"CLAUDE_CODE_BIN": str(fake_claude)})
    st = service.start(folder, wait=60)
    try:
        assert st["running"] and service.status(folder)["provider"] == "claude-code"
        assert "schedules paused" not in (folder / "logs" / "runtime.log").read_text()   # as with an API key
        report = {c: ok for c, ok, *_ in service.doctor(folder, check_telegram=lambda t: Check(True, "tg.ok"))}
        assert report["cc.ok"]
        assert "dr.budget" not in report and report["dr.budget_sub"]           # a subscription has no daily dollar limit
        answer, cost, _ = service.ask_company(folder, "Salom")
        assert answer.startswith("Tayyor") and cost == 0
    finally:
        service.stop(folder)


def test_menu_start_offers_the_subscription_when_there_is_no_key(tmp_path):
    folder = _installed(tmp_path, key=None)
    d, calls = deps(find_claude=lambda: "/opt/fake/claude", claude_code_status=lambda exe: Check(True, "cc.ok", "max"))
    script = Script(["6", "", "", "", "n", "0"], [])  # check & start; use the subscription; test; start; no auto-start; exit
    setup_wizard.run(str(folder), console=script.console("en"), deps=d, marketplace=MARKET)
    assert load_company(folder / "company.yaml").llm.provider == "claude-code"
    assert {k: v for k, v in read_env(folder / ".env").items()
            if k not in ("DATABASE_URL", "DJANGO_SECRET_KEY")} == {"CLAUDE_CODE_BIN": "/opt/fake/claude"}
    assert calls["smoke"] == 1 and calls["start"] == 1 and calls["service"] == 0
    assert "\nNumber\n" not in script.text                  # the menu has no stray heading


def test_paused_schedules_skip_agents_but_not_package_jobs():
    from datetime import datetime
    from agentco.bundle import client_org
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.scheduler import is_due, run_due
    from agentco.runtime.store import Store
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    at = datetime(2026, 9, 28, 10, 0)
    due = [a for a, v in org["agents"].items() if any(is_due(sc["cron"], at) for sc in v.get("schedules") or []) and v.get("model")]
    assert due
    paused = Engine(org, ScriptedLLM(["ok"] * 20), Store(), packages_path=[])
    assert not [line for line in run_due(paused, at, agents=False) if not line.startswith("package")]
    running = Engine(org, ScriptedLLM(["ok"] * 20), Store(), packages_path=[])
    assert any(line.startswith(due[0]) for line in run_due(running, at))


def test_start_without_key_offers_the_subscription_and_then_starts(tmp_path, fake_claude, capsys, monkeypatch):
    from agentco import cli
    monkeypatch.delenv("ANTHROPIC_API_KEY")                             # the fixture sets one to prove it never leaks
    folder = _installed(tmp_path, key=None)
    try:
        with pytest.raises(service.ServiceError) as exc:
            service.start(folder)
    finally:
        service.stop(folder)                                            # never leave a runtime behind, even on failure
    cli._service_error(exc.value, "en")
    assert "Claude subscription" in capsys.readouterr().out            # the message says how to fix it, not just "no API key"
    script = Script([""], [])                                           # "use the subscription?" → yes
    d, _ = deps(find_claude=lambda: str(fake_claude), claude_code_status=lambda exe: Check(True, "cc.ok", "max"))
    assert cli._offer_subscription_here(folder, "en", console=script.console("en"), deps=d)
    assert load_company(folder / "company.yaml").llm.provider == "claude-code"
    st = service.start(folder, wait=60)
    try:
        assert st["running"] and "schedules paused" not in (folder / "logs" / "runtime.log").read_text()   # as with a key
    finally:
        service.stop(folder)


def test_native_tool_calls_are_taken_and_the_process_stopped(tmp_path, fake_claude):
    import time
    from agentco.bundle import client_org
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ClaudeCodeLLM
    from agentco.runtime.store import Store
    (fake_claude.parent / "native").write_text("")
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "retail-clothing"}}, cat)
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    agent = next(a for a, v in org["agents"].items() if "pos:sales_summary" in v["tools"] and v["tier"] == "T2")
    t0 = time.time()
    turn = Engine(org, ClaudeCodeLLM(binary=str(fake_claude)), Store(), packages_path=[]).run(agent, "Bugun qancha sotdik?")
    assert time.time() - t0 < 15                                   # cut off at the native call, not after the fake's 30 s
    assert turn.tool_calls[0].startswith("pos__") and turn.text == "Tayyor: tool result seen"
    assert '"date": "2026-09-28"' in _calls(fake_claude)[-1]["prompt"]     # the native call's own input was used


def test_answer_is_cleaned_of_leaked_tags():
    from agentco.runtime.llm import _clean_answer
    assert _clean_answer('<answer>Bugun 5 ta savdo.</answer>\n<tool_calls">[{"name": "report"') == "Bugun 5 ta savdo."
    assert _clean_answer("Oddiy javob") == "Oddiy javob"


def test_progress_shows_each_step():
    import io
    from agentco.progress import Progress
    out = io.StringIO()
    org = {"agents": {"leadership.coo": {"name": "COO agent", "persona": "Saffon"}, "bi.bi": {"name": "Analytics"}}}
    with Progress("en", out=out, live=False) as p:
        p.event("ready", org=org)
        p.event("turn_start", agent="leadership.coo", task="Bugun qancha sotdik?", depth=0)
        p.event("llm_start", agent="leadership.coo", step=0, depth=0)
        p.event("turn_start", agent="bi.bi", task="Today's sales for all stores", depth=1)
        p.event("llm_start", agent="bi.bi", step=0, depth=1)
        p.event("tool_call", agent="bi.bi", name="pos__sales_summary", error=False, depth=1)
        p.event("turn_end", agent="bi.bi", depth=1)
        p.event("tool_call", agent="leadership.coo", name="delegate", error=False, depth=0)
        p.event("turn_end", agent="leadership.coo", depth=0)
    lines = out.getvalue().splitlines()
    assert lines[0] == "  → Saffon · COO agent asked Analytics: Today's sales for all stores"
    assert lines[1] == "    · Analytics used pos: sales_summary" and lines[2].startswith("  ✓ Analytics answered in")
    assert len(lines) == 3 and p.steps == 2                  # no line for "delegate": the → / ✓ lines already show it


def test_ask_reports_progress_events(tmp_path, fake_claude, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    folder = _installed(tmp_path, key=None)
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["llm"] = {"provider": "claude-code"}
    (folder / "company.yaml").write_text(yaml.safe_dump(data))
    write_env(folder / ".env", {"CLAUDE_CODE_BIN": str(fake_claude)})
    seen = []
    answer, cost, agent = service.ask_company(folder, "Salom", progress=lambda kind, **e: seen.append(kind))
    assert seen[0] == "ready" and "turn_start" in seen and "llm_start" in seen and seen[-1] == "turn_end" and answer


def test_ask_anyone_by_department_name_or_id(tmp_path):
    from agentco.bundle import client_org
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.store import Store
    from agentco.runtime.telegram import TelegramGateway
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "retail-clothing"},
                          "departments": {"yuridik": {"enabled": True}}}, cat)
    cfg["people"] = [{"name": "Owner", "telegram_id": 1, "owner": True}]
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    assert service.resolve_agent(org, "yuridik") == "yuridik.head"          # a department → its head
    assert service.resolve_agent(org, "Jamshid") == "yuridik.head"          # a persona
    assert service.resolve_agent(org, "yuridik.contracts") == "yuridik.contracts"
    assert service.resolve_agent(org, "contracts") == "yuridik.contracts"   # the part after the dot
    assert service.resolve_agent(org, None) is None                         # → the COO
    with pytest.raises(service.ServiceError) as exc:
        service.resolve_agent(org, "nobody")
    assert exc.value.code == "who" and "yuridik" in str(exc.value)
    # Telegram: "/yuridik …" in the owner's chat goes straight to Legal, not to the COO
    engine = Engine(org, ScriptedLLM(["Shartnoma bo'yicha javob."]), Store(), packages_path=[])
    gw = TelegramGateway(engine, "token", owner_chat="1")
    gw.me, gw.call = {"username": "company_bot"}, (lambda method, **p: {})
    reply = gw.route({"chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": "/yuridik Ijara shartnomasini tekshir"})
    assert reply == "Shartnoma bo'yicha javob."
    assert engine.store.query("SELECT agent, kind, status FROM runs") == [
        {"agent": "yuridik.head", "kind": "question", "status": "done"}]
    assert "Ijara shartnomasini tekshir" in engine.llm.calls[0]["messages"][0]["content"]
    assert "/yuridik" not in engine.llm.calls[0]["messages"][0]["content"]


def test_telegram_slash_commands_menu_and_help():
    from agentco.bundle import client_org
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.store import Store
    from agentco.runtime.telegram import TelegramGateway
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food", "language": "uz"},
                          "departments": {"yuridik": {"enabled": True}}}, cat)
    cfg["departments"]["yuridik"] = {"enabled": True, "telegram_chat": "-5"}                 # its group, linked in the setup
    cfg["people"] = [{"name": "Owner", "telegram_id": 1, "owner": True}]
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    engine = Engine(org, ScriptedLLM(["Yuridik javob.", "Yuridik javob 2."]), Store(), packages_path=[])
    calls = []
    gw = TelegramGateway(engine, "token", owner_chat="1")
    gw.me, gw.call = {"username": "company_bot"}, (lambda method, **p: calls.append((method, p)) or {})
    owner = lambda text: gw.route({"chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": text})   # noqa: E731
    assert "/yuridik" in owner("/start") and "@company_bot" in owner("/help")              # usage, not a question for the COO
    assert owner("/agent yuridik Ijara shartnomasini tekshir") == "Yuridik javob."        # the form people guess
    assert "Ijara shartnomasini tekshir" in engine.llm.calls[-1]["messages"][0]["content"]
    group = {"chat": {"id": -5, "type": "group"}, "from": {"id": 1}, "text": "/yuridik@company_bot shartnoma"}
    assert gw.route(group) == "Yuridik javob 2."                                          # works in groups without a mention
    stranger = {"chat": {"id": 9, "type": "private"}, "from": {"id": 9}, "text": "/help"}
    assert gw.route(stranger).startswith("Salom! So'rovingiz")                            # unknown people: only "it waits",
    assert gw.route(stranger) is None                                                     # once a day; never the help
    gw.register_commands()
    bot_menu = next(p for m, p in calls if m == "setMyCommands" and "scope" not in p)       # the bot's menu, for everyone
    menu = [c["command"] for c in bot_menu["commands"]]
    assert {"help", "coo", "yuridik", "taminot", "approve"} <= set(menu)
    assert "to'g'ridan-to'g'ri" in next(c["description"] for c in bot_menu["commands"] if c["command"] == "yuridik")
    assert ("deleteMyCommands", {"scope": {"type": "chat", "chat_id": 1}}) in calls          # the owner sees that same menu


def test_run_refuses_a_second_copy_of_the_same_bot(tmp_path, monkeypatch, capsys):
    from agentco import cli
    folder = _installed(tmp_path)
    monkeypatch.setattr(service, "running_pid", lambda d: 4242)
    assert cli.main(["run", "--company", str(folder)]) == 1
    assert "4242" in capsys.readouterr().out


def test_telegram_calls_send_the_long_poll_timeout_to_telegram(monkeypatch):
    """Regression: `timeout` is Telegram's own getUpdates parameter; it used to collide with the HTTP timeout."""
    from agentco.runtime import telegram
    from agentco.setup_wizard import _default_tg
    sent = []

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"ok": True, "result": []}

    monkeypatch.setattr(telegram.httpx, "post", lambda url, json, timeout: sent.append((url, json, timeout)) or Response())
    assert _default_tg("123:abc", "getUpdates", offset=7, timeout=20, allowed_updates=["message"]) == []
    url, body, http_wait = sent[-1]
    assert url.endswith("/getUpdates") and body == {"offset": 7, "timeout": 20, "allowed_updates": ["message"]} and http_wait == 35
    gw = telegram.TelegramGateway.__new__(telegram.TelegramGateway)
    gw.token = "123:abc"
    gw.call("getUpdates", offset=1, timeout=30, allowed_updates=["message"])              # the runtime's polling
    assert sent[-1][1]["timeout"] == 30 and sent[-1][2] == 45
    telegram.tg_call("123:abc", "getMe")
    assert sent[-1][1] == {} and sent[-1][2] == 15


def test_owner_wait_stops_at_once_on_a_real_error(tmp_path):
    import time
    folder = tmp_path / "client-x"
    folder.mkdir()
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": "123:ABC"})

    def broken(token, method, **params):
        if method == "getMe":
            return {"username": "x_bot"}
        raise TypeError("unexpected keyword")                 # not a network blip: must be shown, not retried for 3 minutes
    d, _ = deps(tg=broken, owner_wait_seconds=60)
    script = Script(["", "Aziz", ""], [])                     # keep the bot; owner's name after the failure; no groups
    w = setup_wizard.Wizard(script.console("en"), d, load_catalog(MARKET), folder)
    w.s["name"] = "X"
    t0 = time.time()
    w.step_telegram()
    assert time.time() - t0 < 5 and "unexpected keyword" in script.text


def test_telegram_shows_live_progress_in_a_private_chat_and_an_hourglass_where_drafts_are_refused():
    import time
    from agentco.bundle import client_org
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.store import Store
    from agentco.runtime.telegram import TelegramGateway
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = [{"name": "Owner", "telegram_id": 1, "owner": True}]
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    calls = []

    class Recording(ScriptedLLM):
        def complete(self, *a, **k):
            calls.append(("model", {}))                          # when the AI works, relative to the Telegram calls
            return super().complete(*a, **k)

    engine = Engine(org, Recording(["Bugun 5 ta savdo."]), Store(), packages_path=[])
    gw = TelegramGateway(engine, "token", owner_chat="1")
    gw.me = {"username": "company_bot"}
    gw.call = lambda method, **p: calls.append((method, p)) or ({"message_id": 900} if method == "sendMessage" else {})
    reply = gw.route({"message_id": 41, "chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": "Bugun qancha sotdik?"})
    methods = [m for m, _ in calls if m != "sendChatAction"]
    assert reply == "Bugun 5 ta savdo."
    first = calls[0] if calls[0][0] != "sendChatAction" else next(c for c in calls if c[0] != "sendChatAction")
    assert first[0] == "sendMessageDraft" and first[1]["chat_id"] == 1 and first[1]["text"] == ""   # Telegram: "Thinking…"
    assert first[1]["draft_id"] > 0 and "model" in methods
    assert "deleteMessage" not in methods and not any(p.get("text") == "⏳" for _, p in calls)       # no hourglass
    seen = len(calls)
    time.sleep(1.2)
    assert len(calls) == seen                                  # nothing after the work ends: no draft after the answer

    def refusing(method, **p):                                 # an older Telegram: no drafts → the ⏳ as before
        calls.append((method, p))
        if method == "sendMessageDraft":
            raise TelegramError(method, "Bad Request: method not found", 404)
        return {"message_id": 900} if method == "sendMessage" else {}
    gw.call, engine.llm = refusing, Recording(["Yana 3 ta."])
    calls.clear()
    assert gw.route({"message_id": 42, "chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": "yana"}) == "Yana 3 ta."
    assert [m for m, _ in calls if m != "sendChatAction"] == ["sendMessageDraft", "sendMessage", "model", "deleteMessage"]
    assert ("deleteMessage", {"chat_id": "1", "message_id": 900}) in calls
    engine.llm = ScriptedLLM([])                                                  # a failure still removes the hourglass
    engine.llm.complete = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    calls.clear()
    with pytest.raises(RuntimeError):
        gw.route({"message_id": 43, "chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": "yana"})
    assert [m for m, _ in calls if m != "sendChatAction"] == ["sendMessageDraft", "sendMessage", "deleteMessage"]


def test_the_live_draft_shows_which_agent_works_and_only_its_own_questions_steps():
    from agentco.bundle import client_org
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.store import Store
    from agentco.runtime.telegram import Progress, TelegramGateway, _tool_label
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["people"] = [{"name": "Owner", "telegram_id": 1, "owner": True}]
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    engine = Engine(org, ScriptedLLM([]), Store(), packages_path=[])
    gw = TelegramGateway(engine, "token", owner_chat="1")
    sent = []
    gw.me, gw.call = {"username": "company_bot"}, (lambda method, **p: sent.append((method, p)) or {})
    progress = gw.progress["tg-1"] = Progress(gw, "1")
    head = list(engine.direct_reports("leadership.coo"))[0]
    engine.llm = ScriptedLLM([{"tool": "delegate", "input": {"to": head, "task": "Bugungi savdo"}}, "5 ta", "Bugun 5 ta."])
    engine.run("leadership.coo", "Bugun qancha sotdik?", trace="tg-1")
    assert progress.lines[0] == gw.api.say("step_start", name=gw._agent_name("leadership.coo"))
    assert gw.api.say("step_joins", name=gw._agent_name(head)) in progress.lines
    assert not any("delegate" in line for line in progress.lines)            # the hand-over is shown as who joins
    progress.tick()
    assert sent[-1][0] == "sendMessageDraft" and gw._agent_name(head) in sent[-1][1]["text"]
    before = list(progress.lines)
    engine.llm = ScriptedLLM(["Boshqa javob."])
    engine.run("leadership.coo", "Boshqa savol", trace="tg-2")                 # another question's steps stay out
    assert progress.lines == before
    assert _tool_label("pos__sales_summary") == "sales summary" and _tool_label("web_search") == "web search"


def test_telegram_shows_markdown_as_formatting_and_splits_long_answers_between_lines():
    from agentco.runtime.telegram import TelegramGateway, _chunks, tg_html
    assert tg_html("## Natija\n**Topildi:** 2 ta\n- [hh.uz](https://hh.uz/r?a=1&b=2) — *tekshiring*\n`HH_TOKEN` < 5") == (
        '<b>Natija</b>\n<b>Topildi:</b> 2 ta\n• <a href="https://hh.uz/r?a=1&amp;b=2">hh.uz</a> — <i>tekshiring</i>\n'
        '<code>HH_TOKEN</code> &lt; 5')
    assert tg_html("5 * 3 * 2 va snake_case") == "5 * 3 * 2 va snake_case"                 # not everything with * is markup
    long = "\n".join(f"{i}. " + "x" * 90 for i in range(100))
    pieces = _chunks(long)
    assert len(pieces) == 3 and all(len(p) <= 3900 for p in pieces) and "\n".join(pieces) == long
    assert _chunks("") == [] and [len(p) for p in _chunks("y" * 9000)] == [3900, 3900, 1200]
    engine = type("E", (), {"org": {"departments": {}}, "agents": {}})()
    gw = TelegramGateway(engine, "token")
    sent = []

    def call(method, **p):
        sent.append(p)
        if p.get("parse_mode") and "<b>" in p["text"]:
            raise TelegramError(method, "Bad Request: can't parse entities", 400)
        return {}
    gw.call = call
    gw.send("5", "**Salom**", reply_to=7)
    assert [p.get("parse_mode") for p in sent] == ["HTML", None] and sent[1]["text"] == "**Salom**"   # refused markup → plain
    assert all(p["reply_parameters"]["message_id"] == 7 for p in sent)


def test_invite_link_lets_a_new_person_use_the_bot(tmp_path, monkeypatch, capsys):
    from agentco import cli, people
    from agentco.bundle import client_org
    from agentco.checks import Check as C
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.store import Store
    from agentco.runtime.telegram import TelegramGateway
    folder = _installed(tmp_path)
    data = yaml.safe_load((folder / "company.yaml").read_text())
    data["people"] = [{"name": "Otabek", "telegram_id": 1, "owner": True}]
    (folder / "company.yaml").write_text(yaml.safe_dump(data))
    org = json.loads(service.ensure_build(folder).read_text())
    store = Store()
    engine = Engine(org, ScriptedLLM(["Salom, Aziz!"]), store, packages_path=[])
    sent = []
    gw = TelegramGateway(engine, "token", owner_chat="1", company_dir=folder)
    gw.me, gw.call = {"username": "shifo_bot"}, (lambda method, **p: sent.append((method, p)) or {"message_id": 1})
    private = lambda uid, text: gw.route({"message_id": 5, "chat": {"id": uid, "type": "private"},       # noqa: E731
                                           "from": {"id": uid, "first_name": "Aziz", "username": "aziz_k"}, "text": text})
    assert private(777, "Salom").startswith("Salom! So'rovingiz")          # not invited yet: told it waits, once
    assert private(777, "Salom") is None
    assert private(1, "/invite Aziz Karimov, Ta'minot menejeri").startswith("Foydalanish: /invite")   # whom may he ask?
    reply = private(1, "/invite Aziz Karimov, Ta'minot menejeri, taminot")  # the owner, in private
    assert "Aziz Karimov so'rashi mumkin: Ta'minot Departamenti" in reply
    link = next(w for w in reply.split() if w.startswith("https://t.me/shifo_bot?start="))
    code = link.split("start=")[1]
    welcome = private(777, f"/start {code}")
    assert welcome.startswith("Xush kelibsiz, Aziz Karimov!") and "/approve 12" in welcome     # welcome + how to use
    listed = people.people(folder)
    assert {"name": "Aziz Karimov", "telegram_id": 777, "role": "Ta'minot menejeri", "owner": False, "approver_for": [],
            "can_ask": ["taminot"]} in listed
    assert any(m == "sendMessage" and p["chat_id"] == "1" and "@aziz_k" in p["text"] for m, p in sent)   # owner told
    assert private(777, "Bugun qancha sotdik?") == "Salom, Aziz!"         # now they are in
    assert "ishlatilgan" in private(888, f"/start {code}")                  # single use: the second person is refused
    assert private(777, "/invite Someone") == "Faqat kompaniya egasi odam qo'sha oladi."   # owner only
    group = {"message_id": 6, "chat": {"id": -5, "type": "group"}, "from": {"id": 1}, "text": "/invite X"}
    assert gw.route(group) is None                                        # never in a group
    # removing someone applies at once (company.yaml is re-read), and the owner cannot be removed
    import os, time
    time.sleep(0.01)
    people.remove_person(folder, "Aziz")
    os.utime(folder / "company.yaml", None)
    assert private(777, "yana") is None
    with pytest.raises(people.PeopleError):
        people.remove_person(folder, "Otabek")
    # the CLI makes the same kind of link (Telegram's getMe replaced) and checks approver departments
    monkeypatch.setattr("agentco.checks.telegram_bot", lambda token, call=None: (C(True, "tg.ok"), {"username": "shifo_bot"}))
    write_env(folder / ".env", {"TELEGRAM_BOT_TOKEN": "123:abc"})
    assert cli.main(["invite", "Nodira", "--role", "Kassir", "--company", str(folder)]) == 1           # whom may she ask?
    assert "--can-ask" in capsys.readouterr().out
    assert cli.main(["invite", "Nodira", "--role", "Kassir", "--can-ask", "taminot,data", "--company", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "https://t.me/shifo_bot?start=" in out and "taminot, data" in out
    assert cli.main(["invite", "X", "--approver", "nope", "--company", str(folder)]) == 1


def test_a_taken_mcp_port_switches_only_mcp_off():
    """Two companies on one computer: the second runtime's MCP port is taken, and the company still runs (the optional
    MCP door is off), instead of the whole runtime exiting."""
    import socket
    from agentco.runtime.__main__ import _port_free
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        assert not _port_free("127.0.0.1", port)
    assert _port_free("127.0.0.1", port)
