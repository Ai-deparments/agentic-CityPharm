"""The framework layer: packages snap in and out without touching the kernel.

add/remove edit company.yaml · make generates skeletons that load · a package's tools, context, events, commands and
schedules reach the engine · a company's private package (and the department it ships) stays in its own repo and bundle.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from agentco import scaffold
from agentco.bundle import build_bundle, client_org
from agentco.catalog import CatalogError, load_catalog
from agentco.switch import ManageError, add, read_company, remove, write_company
from agentco.resolver import load_company, resolve, version_ok
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.packages import search_path
from agentco.runtime.scheduler import run_due
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"


def base(**extra):
    d = {"company": {"id": "t", "name": "Test Co", "industry_pack": "fast-food"},
         "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
         "departments": {"taminot": True, "data": False, "sifat": False, "hr": False, "bi": False},
         "connectors": {"pos": {"use": "billz", "mode": "mock"}}}
    d.update(extra)
    return d


@pytest.fixture()
def client(tmp_path):
    """A client repository with a knowledge folder and its own company.yaml."""
    c = tmp_path / "client-t"
    (c / "knowledge").mkdir(parents=True)
    (c / "knowledge" / "rules.md").write_text("# Supplier rules\n\nMeat only from Demo Supplier A. Above 5 000 000 UZS the owner approves.\n")
    (c / "company.yaml").write_text("# header kept\n\n" + yaml.safe_dump(base(), sort_keys=False))
    return c


def test_version_specs():
    assert version_ok("0.1.0", ">=0.1") and version_ok("0.1.0", ">=0.1,<1") and not version_ok("0.1.0", ">=0.2") and version_ok("2.0", "*")


def test_packages_are_optional_and_granted(client):
    cat = load_catalog(MARKET)
    assert "knowledge" in cat.packages
    assert resolve(cat, CompanyConfig(**base())).packages.keys() == {"knowledge", "recruiting", "marketing-playbook", "talking-film"}
    # the template brings them
    without = resolve(cat, CompanyConfig(**base(packages={"knowledge": False, "recruiting": False, "marketing-playbook": False, "talking-film": False})))
    assert without.ok and not without.packages
    assert not any(t.startswith("knowledge:") for a in without.agents.values() for t in a.tools)
    plan = resolve(cat, CompanyConfig(**base(packages={"knowledge": {"config": {"top_k": 5}}})))
    assert plan.ok and plan.packages["knowledge"].config["top_k"] == 5 and plan.packages["knowledge"].config["auto_context"] is True
    assert "knowledge:search" in plan.agents["taminot.head"].tools          # "*" grant
    assert "knowledge:add" in plan.agents["leadership.coo"].tools and "knowledge:add" not in plan.agents["taminot.head"].tools
    custom = resolve(cat, CompanyConfig(**base(packages={"knowledge": {"grants": {"taminot": ["search", "add"]}}})))
    assert "knowledge:add" in custom.agents["taminot.head"].tools and "knowledge:search" not in custom.agents["leadership.coo"].tools
    bad = resolve(cat, CompanyConfig(**base(packages={"nope": True})))
    assert any("unknown package 'nope'" in e for e in bad.errors)


def test_add_remove_edit_company_yaml(client):
    cat = load_catalog(MARKET, company_dir=client)
    header, data = read_company(client / "company.yaml")
    assert header[0] == "# header kept"
    add(cat, data, "knowledge", ["top_k=4"])
    add(cat, data, "hr")
    add(cat, data, "sifat.inspector")
    add(cat, data, "iiko")                                   # no real mode yet → demo data now, connect later
    remove(cat, data, "taminot.category-buyer")
    write_company(client / "company.yaml", header, data)
    assert (client / "company.yaml").read_text().startswith("# header kept")
    cfg = load_company(client / "company.yaml")
    assert cfg.packages["knowledge"].config == {"top_k": 4} and cfg.departments["hr"] is True
    assert cfg.connectors["pos"].use == "iiko" and cfg.connectors["pos"].mode == "mock"
    plan = resolve(cat, cfg)
    assert plan.ok, plan.errors
    assert "sifat.inspector" in {a.split("#")[0] for a in plan.agents} and not any(a.startswith("taminot.category-buyer") for a in plan.agents)
    with pytest.raises(ManageError):
        add(cat, data, "knowledge", ["no_such_setting=1"])
    with pytest.raises(ManageError):
        add(cat, data, "flying-cars")
    remove(cat, data, "knowledge")
    assert data["packages"]["knowledge"] is False            # switched off, even though the template brings it
    assert "knowledge" not in resolve(cat, CompanyConfig(**data)).packages



def test_pausing_a_department_or_an_agent_keeps_its_settings(client):
    """A client who stops paying for a department (or one agent) and comes back gets it exactly as it was."""
    cat = load_catalog(MARKET, company_dir=client)
    _, data = read_company(client / "company.yaml")
    data["departments"]["taminot"] = {"enabled": True, "telegram_chat": "-100123", "agents": {
        "head": {"authority": {"level": "propose", "spend_limit_uzs": 20000000, "approver": "owner"}}}}
    before = json.loads(json.dumps(data["departments"]["taminot"]))
    remove(cat, data, "taminot")
    assert "taminot" not in resolve(cat, CompanyConfig(**data)).departments
    assert data["departments"]["taminot"]["agents"] == before["agents"]          # off, settings kept
    add(cat, data, "taminot")
    remove(cat, data, "taminot.head")
    assert "taminot.head" not in resolve(cat, CompanyConfig(**data)).agents
    add(cat, data, "taminot.head")
    t = data["departments"]["taminot"]
    assert t["enabled"] and t["telegram_chat"] == "-100123" and t["agents"]["head"]["authority"] == before["agents"]["head"]["authority"]
    assert resolve(cat, CompanyConfig(**data)).agents["taminot.head"].authority["spend_limit_uzs"] == 20000000
    # one agent off in a department that is off by default leaves the department off (and so its cost)
    remove(cat, data, "moliya.kassir")
    assert not any(a.startswith("moliya.") for a in resolve(cat, CompanyConfig(**data)).agents)
    with pytest.raises(ManageError):
        remove(cat, data, "taminot.no-such-agent")

def test_client_package_with_its_own_department_stays_private(client, tmp_path):
    pkgs = client / "packages"
    scaffold.make_package("acme-ops", pkgs)
    scaffold.make_department("night-shift", pkgs / "acme-ops")
    cat = load_catalog(MARKET, company_dir=client)
    assert cat.packages["acme-ops"].origin == "client" and cat.departments["night-shift"].package == "acme-ops"
    scaffold.make_agent("night-shift.guard", cat)
    cat = load_catalog(MARKET, company_dir=client)
    assert [a.id for a in cat.departments["night-shift"].agents] == ["head", "guard"]
    # the department exists only for companies that install the package
    assert "night-shift" not in resolve(cat, CompanyConfig(**base())).departments
    err = resolve(cat, CompanyConfig(**base(departments={"night-shift": True})))
    assert any("agentco add acme-ops" in e for e in err.errors)
    header, data = read_company(client / "company.yaml")
    add(cat, data, "night-shift")                              # brings its package
    assert data["packages"]["acme-ops"] is True
    plan = resolve(cat, CompanyConfig(**data))
    assert plan.ok and "night-shift.guard" in plan.agents and plan.packages["acme-ops"].origin == "client"
    out = build_bundle(plan, cat, tmp_path / "build")
    assert (out / "packages" / "acme-ops" / "provider.py").exists()
    assert "client-packages" in (out / "docker-compose.yml").read_text()
    # other companies' platform catalog never sees it
    assert "acme-ops" not in load_catalog(MARKET).packages


def test_scaffolded_platform_skeletons_load(tmp_path):
    market = tmp_path / "marketplace"
    shutil.copytree(MARKET, market)
    scaffold.make_package("loyalty", market / "packages")
    scaffold.make_department("logistika", market)
    scaffold.make_connector("examplecrm", "crm", market)
    cat = load_catalog(market)
    scaffold.make_agent("logistika.dispatcher", cat)
    cat = load_catalog(market)
    assert {"loyalty"} <= set(cat.packages) and "logistika" in cat.departments and "examplecrm" in cat.connectors
    with pytest.raises(scaffold.ScaffoldError):
        scaffold.make_package("loyalty", market / "packages")
    with pytest.raises(scaffold.ScaffoldError):
        scaffold.make_package("Bad Name", market / "packages")
    plan = resolve(cat, CompanyConfig(**base(packages={"loyalty": True}, departments={"logistika": True})))
    assert plan.ok and "logistika.dispatcher" in plan.agents and "loyalty:hello" in plan.agents["leadership.coo"].tools


def test_broken_package_reference_is_caught(tmp_path):
    market = tmp_path / "marketplace"
    shutil.copytree(MARKET, market)
    scaffold.make_package("broken", market / "packages")
    f = market / "packages" / "broken" / "package.yaml"
    f.write_text(f.read_text().replace("leadership: [hello]", "leadership: [missing]").replace("core: \">=0.1\"", "core: \">=0.1\"\nrequires: [ghost]"))
    with pytest.raises(CatalogError) as exc:
        load_catalog(market)
    assert "grants 'missing'" in str(exc.value) and "unknown package 'ghost'" in str(exc.value)


def test_runtime_knowledge_rag_snaps_in(client):
    cat = load_catalog(MARKET, company_dir=client)
    plan = resolve(cat, CompanyConfig(**base(packages={"knowledge": True})))
    org = json.loads(json.dumps(client_org(plan), default=str))
    llm = ScriptedLLM([{"tool": "knowledge:search", "input": {"query": "meat supplier"}},
                       {"tool": "knowledge:add", "input": {"title": "x", "text": "y"}}, "Demo Supplier A."])
    store = Store()
    engine = Engine(org, llm, store, packages_path=search_path(), company_dir=client)
    turn = engine.run("taminot.head", "Who supplies meat?")
    assert "Demo Supplier A" in llm.calls[0]["messages"][0]["content"]          # context injected before the model runs
    assert {"knowledge__search"} <= set(llm.calls[0]["tools"]) and "knowledge__add" not in llm.calls[0]["tools"]
    msgs = llm.calls[-1]["messages"]                    # user, assistant, results, assistant, results
    assert "rules.md" in msgs[2]["content"][0]["content"]
    assert "not allowed" in msgs[4]["content"][0]["content"]   # add is not granted to taminot.head
    assert turn.text == "Demo Supplier A."
    # the command and the schedule the package registered
    (client / "knowledge" / "new.txt").write_text("Buns arrive before 08:00.")
    (client / "knowledge" / "prices.csv").write_text("\ufeffitem,unit,price_uzs\n" + "".join(f"item{i},kg,{i}000\n" for i in range(200))
                                                      + "lavash,piece,4500\n")
    assert "indexed 2 changed files" in engine.hub.run_command("knowledge:ingest", [])
    hit = engine.hub.tools["knowledge"]["search"]("lavash")[0]
    assert hit["source"] == "prices.csv" and hit["title"] == "prices"
    assert hit["text"].startswith("item,unit,price_uzs\n") and "lavash,piece,4500" in hit["text"]   # the row keeps its header
    assert any(line.startswith("package knowledge") for line in run_due(engine, datetime(2026, 1, 5, 10, 0)))


def test_a_departments_documents_reach_only_its_agents_and_leadership(client):
    (client / "knowledge" / "hr").mkdir()
    (client / "knowledge" / "hr" / "maosh.md").write_text("# Maosh jadvali\n\nMAOSH-SIRI: oshpaz 9 000 000 UZS.\n")
    (client / "knowledge" / "menu.md").write_text("# Menu\n\nMAOSH-SIRI emas: burger 32 000 UZS.\n")
    cat = load_catalog(MARKET, company_dir=client)
    plan = resolve(cat, CompanyConfig(**base(packages={"knowledge": True}, departments={"taminot": True, "hr": True})))
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(["ok"] * 6), Store(), packages_path=search_path(), company_dir=client)
    seen = {}
    for agent in ("taminot.head", "hr.head", "leadership.coo"):
        engine.run(agent, "maosh-siri qancha?")
        seen[agent] = engine.llm.calls[-1]["messages"][0]["content"]
    assert "oshpaz 9 000 000" not in seen["taminot.head"] and "burger 32 000" in seen["taminot.head"]   # everyone's file only
    assert "oshpaz 9 000 000" in seen["hr.head"] and "oshpaz 9 000 000" in seen["leadership.coo"]
    for args in ({"query": "maosh-siri oshpaz"}, {"query": "maosh-siri oshpaz", "agent": "hr.head"}):
        engine.llm = ScriptedLLM([{"tool": "knowledge:search", "input": args}, "ok"])
        engine.run("taminot.head", "qidir")
        found = engine.llm.calls[-1]["messages"][2]["content"][0]["content"]
        assert "oshpaz 9 000 000" not in found                                   # not by searching, not by naming HR


def test_package_events_and_broken_provider_never_stop_the_company(tmp_path):
    pkgs = tmp_path / "packages"
    scaffold.make_package("spy", pkgs)
    (pkgs / "spy" / "provider.py").write_text(
        "SEEN = []\n"
        "def register(app):\n"
        "    @app.tool('hello')\n"
        "    def hello(name): return name\n"
        "    @app.on('turn_end')\n"
        "    def seen(**e): app.store.remember('spy', 'x', 'turn by ' + e['agent'])\n")
    scaffold.make_package("boom", pkgs)
    (pkgs / "boom" / "provider.py").write_text("def register(app):\n    raise RuntimeError('bad package')\n")
    cat = load_catalog(MARKET, company_dir=tmp_path)
    plan = resolve(cat, CompanyConfig(**base(packages={"spy": True, "boom": True})))
    org = json.loads(json.dumps(client_org(plan), default=str))
    store = Store()
    engine = Engine(org, ScriptedLLM(["ok"]), store, packages_path=[pkgs])
    assert engine.run("leadership.coo", "hi").text == "ok"
    assert store.recall("turn")[0]["text"] == "turn by leadership.coo"
    assert any(r["kind"] == "package_error" and "bad package" in r["detail"] for r in store.audit_rows())


def test_new_company_gets_the_templates_libraries():
    from agentco.onboard import finalize
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Any Co", "industry_pack": "solar"}}, cat)
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and "knowledge" in plan.packages
