"""Tests for the install side (catalog, switches, plan, bundle) and the runtime (engine, authority, schedules, Telegram routing).

Run: pytest -q   (no API key needed: the model is scripted)
"""

from __future__ import annotations

import dataclasses
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from agentco.bundle import build_bundle
from agentco.catalog import load_catalog
from agentco.resolver import load_company, resolve
from agentco.runtime.engine import BudgetExceeded, Engine
from agentco.runtime.llm import LLMReply, ScriptedLLM
from agentco.runtime.scheduler import is_due, run_due, to_cron
from agentco.runtime.store import Store
from agentco.runtime.telegram import TelegramGateway
from agentco.schema import CompanyConfig, ConnectorDef

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(ROOT / "marketplace")


def cfg_dict(departments, connectors=None):
    return {"company": {"id": "t", "name": "Test Co", "industry_pack": "retail-clothing"},
            "connectors": connectors or {"pos": {"use": "billz", "mode": "mock"}},
            "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
            "departments": departments}


def company(**departments):
    return CompanyConfig(**cfg_dict(departments))


def only(*on):
    offs = {k: False for k in ("moliya", "marketing", "savdo", "taminot", "data", "hr", "cx", "bi", "yuridik", "sifat")}
    offs.update({k: True for k in on})
    return offs


# ------------------------------------------------------------------ catalog and plans

def test_catalog_loads_with_all_departments(catalog):
    s = catalog.stats()
    assert s["departments"] == 19 and s["agents"] >= 90 and "billz" in catalog.connectors
    assert [a.id for a in catalog.departments["leadership"].agents] == ["ceo", "coo"]


def test_every_client_example_plans(catalog):
    files = [ROOT / "clients/_template/company.yaml", *sorted((ROOT / "clients/examples").glob("*/company.yaml"))]
    assert len(files) >= 3
    for f in files:
        plan = resolve(catalog, load_company(f))
        assert plan.ok, (f, plan.errors)


def test_leadership_is_always_installed(catalog):
    plan = resolve(catalog, CompanyConfig(**{"company": {"id": "x", "name": "X", "industry_pack": "retail-clothing"},
                                             "departments": {"leadership": False, **only()}}))
    assert {"leadership.ceo", "leadership.coo"} <= set(plan.agents)
    assert any("always installed" in w for w in plan.warnings)


def test_switch_single_agent_off_and_reparent(catalog):
    plan = resolve(catalog, CompanyConfig(**cfg_dict({**only(), "data": {"enabled": True, "agents": {"head": False}}})))
    assert "data.head" not in plan.agents
    assert plan.agents["data.allocator"].reports_to == "leadership.coo"   # head off → reports one level up
    assert "head" in plan.disabled["data"]


def test_copies_from_pack(catalog):
    plan = resolve(catalog, company(**only("taminot")))
    copies = [a for a in plan.agents if a.startswith("taminot.category-buyer#")]
    assert len(copies) == 5 and all(plan.agents[c].reports_to == "taminot.head" for c in copies)


def test_a_mode_a_connector_lacks_is_an_error_and_off_removes_its_tools(catalog):
    cfg = company(**only("hr"))
    plan = resolve(catalog, cfg)            # nothing chosen: the pack default answers with its contract's demo data
    assert plan.ok and plan.connectors["attendance"].mode == "mock"
    forced = resolve(catalog, CompanyConfig(**cfg_dict(only("hr"), {"pos": {"use": "billz"}, "attendance": {"use": "attendance", "mode": "real"}})))
    assert not forced.ok and any("attendance" in e and "no 'real' mode" in e for e in forced.errors)
    with_planned = dataclasses.replace(catalog, connectors=dict(catalog.connectors, **{"future-social": ConnectorDef(
        id="future-social", name="A system still to build", capabilities=["social"], transport="mcp_http", modes=[],
        status="planned")}))
    planned = resolve(with_planned, CompanyConfig(**cfg_dict(only("marketing"), {"pos": {"use": "billz"},
                                                                                "social": {"use": "future-social", "mode": "mock"}})))
    assert not planned.ok and any("future-social" in e for e in planned.errors)         # only planned: no demo mode either
    cfg2 = CompanyConfig(**cfg_dict(only("hr"), {"pos": {"use": "billz"}, "attendance": {"use": "attendance", "mode": "off"}}))
    plan2 = resolve(catalog, cfg2)
    assert plan2.ok and all(not t.startswith("attendance:") for a in plan2.agents.values() for t in a.tools)


def test_unknown_department_and_agent_are_reported(catalog):
    plan = resolve(catalog, CompanyConfig(**cfg_dict({**only(), "nope": True, "data": {"enabled": True, "agents": {"ghost": False}}})))
    assert any("unknown department 'nope'" in e for e in plan.errors)
    assert any("no agent 'ghost'" in e for e in plan.errors)


def test_bundle_is_written(catalog, tmp_path):
    data = yaml.safe_load((ROOT / "clients/examples/demo-fastfood/company.yaml").read_text())
    data["executive"] = {"provider": "openexecutive"}
    plan = resolve(catalog, CompanyConfig(**data))
    out = build_bundle(plan, catalog, tmp_path)
    org = json.loads((out / "org.json").read_text())
    assert org["company"]["id"] == "demo-fastfood" and "leadership.coo" in org["agents"]
    assert all("sources" not in a and "status" not in a for a in org["agents"].values())   # no internal provenance on client servers
    assert "build:" not in (out / "docker-compose.yml").read_text()                          # image only, never the platform repo
    assert (out / "docker-compose.yml").exists() and (out / "openexecutive" / "mcp_servers.json").exists()
    assert "ANTHROPIC_API_KEY=" in (out / ".env.example").read_text()
    assert "Ta'minot" in (out / "plan.md").read_text()


# ------------------------------------------------------------------ runtime

@pytest.fixture()
def engine(catalog):
    def make(script, cfg=None, budget=20):
        plan = resolve(catalog, cfg or company(**only("data", "taminot")))
        org = json.loads(json.dumps(plan.to_dict(), default=str))
        org["llm"]["daily_budget_usd"] = budget
        return Engine(org, ScriptedLLM(script), Store())
    return make


def test_agent_uses_billz_tool(engine):
    e = engine([{"tool": "pos:sales_summary", "input": {}}, "Bugun Chilonzor va Yunusobodda sotuv bor."])
    turn = e.run("taminot.head", "Bugun qancha sotdik?")
    assert turn.tool_calls == ["pos__sales_summary"] and "sotuv" in turn.text
    tool_result = e.llm.calls[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and "branches" in tool_result["content"]


def test_tools_not_on_the_role_are_refused(engine):
    e = engine([{"tool": "stock:create_intake_draft", "input": {"document_id": "DOC-PO-0931", "lines": []}}, "ok"])
    e.run("data.head", "Kirim qil")
    result = e.llm.calls[1]["messages"][-1]["content"][0]["content"]
    assert "not allowed" in result


def test_write_tool_needs_approval(engine):
    e = engine([{"tool": "stock:create_intake_draft", "input": {"document_id": "DOC-PO-0931", "lines": []}}, "Tasdiq kutilmoqda."])
    e.run("data.intake", "DOC-PO-0931 kirimini tayyorla")
    assert e.store.pending_approvals() and e.store.pending_approvals()[0]["action"] == "stock:create_intake_draft"


def test_spend_limit_is_enforced_in_code(engine, catalog):
    cfg = CompanyConfig(**cfg_dict({**only(), "taminot": {"enabled": True, "agents": {"head": {"authority": {"level": "propose", "spend_limit_uzs": 5_000_000}}}}}))
    small = engine([{"tool": "request_approval", "input": {"action": "buy", "amount_uzs": 3_000_000, "reason": "x"}}, "done"], cfg)
    small.run("taminot.head", "Xarid")
    assert not small.store.pending_approvals()
    big = engine([{"tool": "request_approval", "input": {"action": "buy", "amount_uzs": 9_000_000, "reason": "x"}}, "done"], cfg)
    big.run("taminot.head", "Xarid")
    pending = big.store.pending_approvals()
    assert len(pending) == 1 and pending[0]["amount_uzs"] == 9_000_000 and pending[0]["approver"] == "leadership.coo"


def test_delegation_only_to_direct_reports(engine):
    e = engine([{"tool": "delegate", "input": {"to": "data.allocator", "task": "Qoldiqni muvozanatla"}}, "Ko'chirish taklifi tayyor.", "Rahbarga yubordim."])
    turn = e.run("data.head", "Filiallar orasida qoldiqni tekshir")
    assert turn.tool_calls == ["delegate"] and len(e.llm.calls) == 3
    e2 = engine([{"tool": "delegate", "input": {"to": "taminot.head", "task": "x"}}, "ok"])
    e2.run("data.head", "x")
    assert "not your direct report" in e2.llm.calls[1]["messages"][-1]["content"][0]["content"]


class TeamLLM:
    """A model for a team: each agent (its id from the system prompt) gets its own replies in order, and it counts
    how many model calls are in flight at once (each takes a moment, so calls that overlap are seen)."""

    def __init__(self, scripts, pause=0.3):
        self.scripts = {a: list(s) for a, s in scripts.items()}
        self.pause, self.lock = pause, threading.Lock()
        self.now = self.most = 0
        self.seen = []                                   # (agent, the messages it was sent)

    def complete(self, model, tier, system, messages, tools, web=False):
        agent = re.search(r"Your id: ([\w.#-]+)\.", system[0]["text"]).group(1)
        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
            step = self.scripts[agent].pop(0)
            self.seen.append((agent, json.loads(json.dumps(messages, default=str))))
        time.sleep(self.pause)
        with self.lock:
            self.now -= 1
        usage = {"input_tokens": 100, "output_tokens": 20}
        if isinstance(step, str):
            return LLMReply([{"type": "text", "text": step}], "end_turn", usage, model)
        calls = [{"type": "tool_use", "id": f"{agent}-{i}", "name": c["tool"].replace(":", "__"), "input": c["input"]}
                 for i, c in enumerate(step)]
        return LLMReply(calls, "tool_use", usage, model)


TEAM = ["data.allocator", "data.intake", "data.auditor"]


def team_engine(catalog, parallel, extra=None):
    plan = resolve(catalog, company(**only("data")))
    org = json.loads(json.dumps(plan.to_dict(), default=str))
    org["llm"]["parallel_delegations"] = parallel
    scripts = {"data.head": [[{"tool": "delegate", "input": {"to": a, "task": f"{a}: hisobot"}} for a in TEAM],
                             "Hamma hisobotlar tayyor."]}
    scripts.update({a: [f"{a} hisoboti tayyor."] for a in TEAM})
    scripts.update(extra or {})
    return Engine(org, TeamLLM(scripts), Store())


def test_delegations_of_one_reply_work_at_the_same_time(catalog):
    e = team_engine(catalog, parallel=4)
    turn = e.run("data.head", "Har bir xodimdan hisobot ol", trace="t-1", allowed=["data.head", *TEAM])
    assert turn.text == "Hamma hisobotlar tayyor." and turn.tool_calls == ["delegate"] * 3
    assert e.llm.most == 3                                           # the three colleagues worked at once
    back = next(m for a, m in e.llm.seen if a == "data.head" and len(m) > 1)[-1]["content"]
    assert [r["tool_use_id"] for r in back] == ["data.head-0", "data.head-1", "data.head-2"]   # in the reply's order
    assert [json.loads(r["content"])["from"] for r in back] == TEAM and not any(r["is_error"] for r in back)
    with e.store.using():
        from agentco.apps.conversations.models import Run
        from agentco.apps.operations.models import AuditEntry, UsageRecord
        runs = {r.agent: r for r in e.store.manager(Run).all()}
        head = runs["data.head"]
        for a in TEAM:                                               # each hangs on the run that handed it out
            assert (runs[a].parent_id, runs[a].root_id, runs[a].kind, runs[a].status) == (head.id, head.id, "delegation", "done")
        usage = {u.agent: u.run_id for u in e.store.manager(UsageRecord).all()}
        assert all(usage[a] == runs[a].id for a in TEAM) and usage["data.head"] == head.id
        tools = [json.loads(x.detail)["input"]["to"] for x in e.store.manager(AuditEntry).filter(kind="tool", agent="data.head")]
        assert tools == TEAM                                         # recorded in the reply's order
    assert e.trace() is None and e.run_id() is None and e.allowed() is None    # nothing left on this thread


def test_one_at_a_time_when_the_company_says_so(catalog):
    e = team_engine(catalog, parallel=1)
    e.run("data.head", "Har bir xodimdan hisobot ol")
    assert e.llm.most == 1
    assert [a for a, _ in e.llm.seen] == ["data.head", *TEAM, "data.head"]


def test_a_parallel_delegation_keeps_the_persons_limits(catalog):
    """The person may not ask data.auditor: its delegation is refused, the others still work at once."""
    e = team_engine(catalog, parallel=4)
    e.run("data.head", "Har bir xodimdan hisobot ol", allowed=["data.head", "data.allocator", "data.intake"])
    assert e.llm.most == 2 and "data.auditor" not in [a for a, _ in e.llm.seen]
    back = next(m for a, m in e.llm.seen if a == "data.head" and len(m) > 1)[-1]["content"]
    assert "not available to the person" in back[2]["content"]
    with e.store.using():
        from agentco.apps.operations.models import AuditEntry
        assert e.store.manager(AuditEntry).filter(kind="delegate_denied").count() == 1


def test_parallel_delegations_add_to_the_answers_evidence(catalog, monkeypatch):
    """The head's answer is checked against what its colleagues' tools returned in their own threads (decisions/014)."""
    monkeypatch.setenv("AGENTCO_ANSWER_CHECK", "on")
    probe = team_engine(catalog, parallel=4)
    levels = probe.connector_tools["stock"]["stock_levels"]()
    figure = sum(r["sellable"] or 0 for r in levels["rows"])            # a list's total: only that tool's answer has it
    assert str(figure) not in json.dumps(probe.org, default=str)
    e = team_engine(catalog, parallel=4, extra={
        "data.allocator": [[{"tool": "stock:stock_levels", "input": {}}], f"Qoldiq {figure} dona."],
        "data.head": [[{"tool": "delegate", "input": {"to": a, "task": "hisobot"}} for a in TEAM], f"Jami {figure} dona."]})
    turn = e.run("data.head", "Qoldiq qancha?")
    assert turn.text == f"Jami {figure} dona."                       # no note: the figure came from a source
    with e.store.using():
        from agentco.apps.operations.models import AuditEntry
        assert not e.store.manager(AuditEntry).filter(kind="answer_unverified").exists()


def test_budget_stops_work(engine):
    e = engine(["a", "b"], budget=0)
    with pytest.raises(BudgetExceeded):
        e.run("data.head", "anything")


def test_schedules():
    assert to_cron("daily@06:55") == "55 6 * * *" and to_cron("hourly") == "0 * * * *"
    assert is_due("daily@06:55", datetime(2026, 9, 28, 6, 55)) and not is_due("daily@06:55", datetime(2026, 9, 28, 6, 56))
    assert is_due("weekly@MON@09:00", datetime(2026, 9, 28, 9, 0))          # 28.09.2026 is a Monday
    assert is_due("0 */2 * * *", datetime(2026, 9, 28, 14, 0)) and not is_due("0 */2 * * *", datetime(2026, 9, 28, 15, 0))


def test_schedule_runs_once_per_slot(engine):
    e = engine(["Ertalabki hisobot tayyor."] * 5)
    now = datetime(2026, 9, 28, 6, 55)
    first = list(run_due(e, now))
    second = list(run_due(e, now))
    assert any(line.startswith("leadership.ceo") for line in first) and second == []


def test_telegram_routing(engine, catalog):
    e = engine(["Salom!", "Qoldiq normal."], CompanyConfig(**cfg_dict({**only(), "data": {"enabled": True, "telegram_chat": "-100200"}})))
    gw = TelegramGateway(e, "token", owner_chat="1")
    gw.me = {"username": "company_bot"}
    sent = []
    gw.call = lambda method, **params: sent.append((method, params)) or {}      # no network in tests
    owner_private = {"chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": "Salom"}
    assert gw.route(owner_private) == "Salom!"
    stranger_private = {"chat": {"id": 9, "type": "private"}, "from": {"id": 9}, "text": "hi"}
    assert gw.route(stranger_private).startswith("Salom! So'rovingiz Test Co ga yuborildi.")   # told it waits, once a day,
    assert gw.route(stranger_private) is None                                           # and nothing reaches an agent
    group_no_mention = {"chat": {"id": -100200, "type": "supergroup"}, "from": {"id": 5, "first_name": "Nozima"}, "text": "qoldiq qancha"}
    assert gw.route(group_no_mention) is None
    group_mention = {**group_no_mention, "text": "@company_bot qoldiq qancha"}
    assert gw.route(group_mention) == "Qoldiq normal."
    said = e.llm.calls[-1]["messages"][0]["content"]
    assert said.count("[PERSON_1]") == 1 and "Nozima" not in said                  # who wrote: masked (test_masking)
    assert ("sendChatAction", {"chat_id": "-100200", "action": "typing"}) in sent       # "typing…" while it works


def test_platform_repo_holds_no_real_company():
    """Real companies live in their own private repositories, never here."""
    allowed = {"_template", "examples"}
    assert {p.name for p in (ROOT / "clients").iterdir() if p.is_dir()} <= allowed
    ignore = (ROOT / ".gitignore").read_text()
    assert "clients/*" in ignore and "!clients/_template/" in ignore
    docker_ignore = (ROOT / ".dockerignore").read_text()
    for path in ("clients", "docs", "scripts", "marketplace/departments", "web"):
        assert path in docker_ignore


def test_no_marketplace_file_is_git_ignored():
    """A too-broad .gitignore rule (e.g. `data/`) once hid a whole department from commits."""
    import shutil
    import subprocess
    if not shutil.which("git") or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    files = [str(p.relative_to(ROOT)) for p in (ROOT / "marketplace").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    out = subprocess.run(["git", "check-ignore", "--stdin"], cwd=ROOT, input="\n".join(files), capture_output=True, text=True).stdout
    assert out.strip() == "", f"ignored by .gitignore: {out.split()[:5]}"


def test_the_template_checker_catches_company_data_and_secrets(tmp_path):
    import importlib.util
    import zipfile
    spec = importlib.util.spec_from_file_location("check_template", Path(__file__).resolve().parent.parent / "scripts" / "check_template.py")
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    clean = tmp_path / "clean.zip"
    with zipfile.ZipFile(clean, "w") as z:
        z.writestr("agent-company/README.md", "Agent Company")
        z.writestr("agent-company/clients/_template/company.yaml", "company: {}")
        z.writestr("agent-company/marketplace/departments/data/department.yaml", "id: data")   # the Data department is fine
        z.writestr("agent-company/tests/test_x.py", "KEY = 'sk-ant-dummy'; TOKEN = '123:ABC'")  # obvious test fakes are fine
    assert check.problems(str(clean)) == []
    dirty = tmp_path / "dirty.zip"
    with zipfile.ZipFile(dirty, "w") as z:
        z.writestr("agent-company/clients/client-acme/company.yaml", "company: {name: Acme}")
        z.writestr("agent-company/.agentco/current", "/home/x/client-acme")
        z.writestr("agent-company/data/acme.db", "")
        z.writestr("agent-company/.env", "A=1")
        z.writestr("agent-company/docs/note.md", "token 1234567890:" + "A" * 35)
        z.writestr("agent-company/agentco/x.py", "key = 'sk-ant-api03-" + "x" * 30 + "'")
    found = "\n".join(check.problems(str(dirty)))
    for bad in ("client-acme", ".agentco", "acme.db", ".env", "Telegram bot token", "Claude API key"):
        assert bad in found, bad
