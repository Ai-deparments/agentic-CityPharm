"""Licenses: what a company paid for, signed by us and checked wherever it runs (docs/licenses.md)."""

from __future__ import annotations

import json
import stat
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from agentco import cli, service
from agentco import licensing as L
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.resolver import resolve, resolve_company
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.scheduler import run_due
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
TODAY = date.today()


def company(**extra):
    d = {"company": {"id": "acme", "name": "Acme", "industry_pack": "fast-food", "locations": ["Chilonzor", "Yunusobod"]},
         "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
         "departments": {"taminot": True, "moliya": True, "data": False, "sifat": False, "hr": False, "bi": False},
         "connectors": {"pos": {"use": "billz", "mode": "mock"}}}
    d.update(extra)
    return d


@pytest.fixture()
def cat():
    return load_catalog(MARKET)


@pytest.fixture()
def vendor():
    """Our signing key, trusted by this platform (conftest points both at this test's own folders)."""
    return L.keygen("test")[0]


def folder_with(tmp_path, cfg):
    d = tmp_path / "client-acme"
    d.mkdir(parents=True, exist_ok=True)
    (d / "company.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return d


def sell(cat, cfg, folder=None, until=TODAY + timedelta(days=30), today=None, **kw):
    """A license for what `cfg` switches on (written into `folder` when given)."""
    doc = L.issue(resolve(cat, CompanyConfig(**cfg)), cat, until, today=today, contact="+998 90 000 00 00", **kw)
    if folder is not None:
        (folder / L.FILE).write_text(json.dumps(doc), encoding="utf-8")
    return doc


def test_without_our_key_nothing_is_checked(cat, tmp_path):
    assert not L.enforced()
    folder = folder_with(tmp_path, company())
    plan = resolve_company(cat, CompanyConfig(**company()), folder)
    assert plan.license == {} and any(a.startswith("moliya.") for a in plan.agents)
    engine = Engine(client_org(plan), ScriptedLLM(["ok"]), Store(), packages_path=[], company_dir=folder)
    assert not engine.license.on and engine.run("moliya.head", "hi").text == "ok"


def test_only_our_key_makes_a_license_and_any_change_breaks_it(cat, vendor, tmp_path):
    key = L.vendor_dir() / L.SIGNING_KEY
    assert stat.S_IMODE(key.stat().st_mode) == 0o600 and stat.S_IMODE(L.vendor_dir().stat().st_mode) == 0o700
    keys = L.keys_file().read_text()
    assert vendor in keys and "PRIVATE" not in keys                       # only the public half is shared
    with pytest.raises(L.LicenseError) as exc:
        L.keygen()
    assert exc.value.code == "key_exists"

    doc = sell(cat, company())
    lic = L.verify(doc)
    assert lic.company == "acme" and lic.customer == "Acme" and lic.departments["leadership"] == "*"
    assert "head" in lic.departments["moliya"] and lic.copies("moliya.kassir") == 2 and "knowledge" in lic.payload["packages"]
    for change in ({"valid_until": "2099-12-31"}, {"departments": {**lic.departments, "marketing": "*"}}):
        forged = json.loads(json.dumps(doc))
        forged["payload"].update(change)
        with pytest.raises(L.LicenseError) as exc:
            L.verify(forged)
        assert exc.value.code == "tampered"
    with pytest.raises(L.LicenseError) as exc:
        L.verify(doc, keys={})
    assert exc.value.code == "untrusted"
    (tmp_path / "license.json").write_text(json.dumps(doc))
    with pytest.raises(L.LicenseError) as exc:
        L.read(tmp_path / "license.json", "someone-else")
    assert exc.value.code == "company"
    with pytest.raises(L.LicenseError):
        L.issue(resolve(cat, CompanyConfig(**company())), cat, TODAY - timedelta(days=1))   # never valid


def test_the_plan_runs_only_what_the_license_covers(cat, vendor, tmp_path):
    paid = company(departments={**company()["departments"], "moliya": False}, packages={"recruiting": False})
    folder = folder_with(tmp_path, paid)
    sell(cat, paid, folder)
    more = company(company={**company()["company"], "locations": ["Chilonzor", "Yunusobod", "Sergeli"]})
    (folder / "company.yaml").write_text(yaml.safe_dump(more, allow_unicode=True), encoding="utf-8")   # switched on, not paid for

    plan = resolve_company(cat, CompanyConfig(**more), folder)
    assert plan.ok and plan.license["state"] == "valid" and plan.license["days_left"] == 30
    assert not any(a.startswith("moliya.") for a in plan.agents) and "moliya" not in plan.departments
    assert any(a.startswith("taminot.") for a in plan.agents) and "recruiting" not in plan.packages
    assert any("Not in the license" in w and "moliya (" in w for w in plan.warnings)
    assert any("'recruiting' is not in the license" in w for w in plan.warnings)

    sell(cat, company(), folder)                    # they pay for finance with two cashiers; a third branch opens
    plan = resolve_company(cat, CompanyConfig(**more), folder)
    assert sorted(a for a in plan.agents if a.startswith("moliya.kassir")) == ["moliya.kassir#chilonzor", "moliya.kassir#yunusobod"]
    assert any("More copies than the license allows" in w and "moliya.kassir 3 → 2" in w for w in plan.warnings)


def test_the_engine_refuses_what_the_license_leaves_out_and_stops_after_the_grace_days(cat, vendor, tmp_path, monkeypatch):
    monkeypatch.setattr(L.Gate, "RECHECK_SECONDS", 0)
    cfg = company()
    folder = folder_with(tmp_path, cfg)
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))   # a build with finance in it
    sell(cat, company(departments={**cfg["departments"], "moliya": False}), folder)            # but finance is not paid for
    engine = Engine(org, ScriptedLLM(["ok"] * 10), Store(), packages_path=[], company_dir=folder)
    assert engine.run("taminot.head", "hi").text == "ok"
    with pytest.raises(L.LicenseStop) as exc:
        engine.run("moliya.head", "hi")                                       # editing the build changes nothing
    assert exc.value.code == "not_covered"

    sell(cat, cfg, folder, until=TODAY - timedelta(days=3), today=TODAY - timedelta(days=40))   # ended 3 days ago
    assert engine.run("moliya.head", "still in its grace days").text == "ok"
    assert engine.license.reminder()[0] == "license_grace"

    sell(cat, cfg, folder, until=TODAY - timedelta(days=8), today=TODAY - timedelta(days=40))   # 7 grace days are over
    with pytest.raises(L.LicenseStop) as exc:
        engine.run("taminot.head", "hi")
    assert exc.value.code == "ended" and exc.value.values["contact"] == "+998 90 000 00 00"
    api = CompanyAPI(engine, folder)
    with pytest.raises(FrontError) as front:
        api.ask("main", "hi", person={"name": "Owner", "telegram_id": 1, "owner": True})
    assert front.value.code == "license" and "+998 90 000 00 00" in str(front.value)

    sell(cat, cfg, folder)                                                    # renewed: no restart needed
    assert engine.run("taminot.head", "hi").text == "ok"
    (folder / L.FILE).write_text(json.dumps(sell(cat, cfg)).replace('"acme"', '"acmf"'))     # edited by hand
    with pytest.raises(L.LicenseStop) as exc:
        engine.run("taminot.head", "hi")
    assert exc.value.code == "invalid"


def test_the_owner_hears_once_a_day_and_nothing_runs_after_the_end(cat, vendor, tmp_path, monkeypatch):
    monkeypatch.setattr(L.Gate, "RECHECK_SECONDS", 0)
    cfg = company()
    folder = folder_with(tmp_path, cfg)
    sell(cat, cfg, folder, until=TODAY + timedelta(days=3))
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    told = []
    engine = Engine(org, ScriptedLLM([]), Store(), notifier=lambda to, text: told.append((to, text)), packages_path=[],
                    company_dir=folder)
    engine.lang = "en"
    engine.org["backup"] = {"enabled": False}                                 # this test is about the license only
    now = datetime.now()
    assert any("license_soon" in line for line in run_due(engine, now, agents=False))
    assert list(run_due(engine, now, agents=False)) == []                      # once a day
    assert told[0][0] == "owner" and "To renew it: +998 90 000 00 00" in told[0][1]

    sell(cat, cfg, folder, until=TODAY - timedelta(days=30), today=TODAY - timedelta(days=60))
    later = now + timedelta(days=1)
    assert [line for line in run_due(engine, later, agents=True)] == ["license: license_ended sent to the owner"]
    assert "has not been working since" in told[-1][1]


def test_a_company_without_a_license_does_not_start(cat, vendor, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTCO_LANG", "en")
    folder = folder_with(tmp_path, company())
    with pytest.raises(service.ServiceError) as exc:
        service.start(folder)
    assert exc.value.code == "lic.missing"
    sell(cat, company(), folder)
    doc = json.loads((folder / L.FILE).read_text())
    doc["payload"]["valid_until"] = "2099-12-31"
    (folder / L.FILE).write_text(json.dumps(doc))
    with pytest.raises(service.ServiceError) as exc:
        service.check_license(folder)
    assert exc.value.code == "lic.invalid" and str(exc.value) == "tampered"
    assert cli.main(["start", "--company", str(folder)]) == 1
    out = capsys.readouterr().out
    assert "it was changed after it was signed" in out and "license install" in out


def test_issue_show_and_install_from_the_command_line(cat, vendor, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTCO_LANG", "en")
    (L.vendor_dir() / "vendor.yaml").write_text("vendor: {name: Us, contact: '@us_support'}\n")
    folder = folder_with(tmp_path, company())
    assert cli.main(["license", "issue", "--company", str(folder), "--months", "1"]) == 0
    lic = L.read(folder / L.FILE, "acme")
    assert lic.contact == "@us_support" and lic.valid_until > TODAY and "License acme-" in capsys.readouterr().out

    more = company(departments={**company()["departments"], "hr": True})
    (folder / "company.yaml").write_text(yaml.safe_dump(more, allow_unicode=True), encoding="utf-8")
    assert cli.main(["license", "show", "--company", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "moliya: " in out and "hr.head" in out and "not in the license" in out

    server = folder_with(tmp_path / "server", company())                       # the client's server gets the file
    assert cli.main(["license", "install", str(folder / L.FILE), "--company", str(server)]) == 0
    assert L.read(server / L.FILE, "acme").id == lic.id and "installed" in capsys.readouterr().out
    other = folder_with(tmp_path / "other", company(company={**company()["company"], "id": "other"}))
    assert cli.main(["license", "install", str(folder / L.FILE), "--company", str(other)]) == 1
    assert "made for another company" in capsys.readouterr().out and not (other / L.FILE).exists()


def test_the_signing_key_never_travels_with_the_template():
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_template", ROOT / "scripts" / "check_template.py")
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    pem = b"-----BEGIN " + b"PRIVATE KEY-----\nMC4CAQAwBQYDK2VwBCIEI...\n"        # made here: the source holds no key
    assert any(rx.search(pem) for rx, _ in check.SECRETS)
    assert "*.pem" in (ROOT / ".gitignore").read_text()
    assert "PRIVATE" not in (ROOT / "agentco" / "license_keys.txt").read_text()     # public halves only


def test_a_stopped_license_is_told_in_telegram_not_met_with_silence(cat, vendor, tmp_path, monkeypatch):
    monkeypatch.setattr(L.Gate, "RECHECK_SECONDS", 0)
    from agentco.runtime.telegram import TelegramGateway
    cfg = company()
    folder = folder_with(tmp_path, cfg)
    sell(cat, cfg, folder, until=TODAY - timedelta(days=8), today=TODAY - timedelta(days=40))   # ended, grace over
    org = json.loads(json.dumps(client_org(resolve(cat, CompanyConfig(**cfg))), default=str))
    engine = Engine(org, ScriptedLLM(["ok"] * 3), Store(), packages_path=[], company_dir=folder)
    gw = TelegramGateway(engine, "token", owner_chat="1", api=CompanyAPI(engine, folder))
    gw.me, gw.call = {"username": "b"}, (lambda method, **p: {"message_id": 1})
    reply = gw.route({"chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": "salom"})
    assert reply and "+998 90 000 00 00" in reply
