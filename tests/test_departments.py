"""The Departments page (agentco/apps/pages/services/org.py): which departments and AI staff a company runs, switched on and off on a
page — a few to start with, more later — with the license saying what may run."""

from __future__ import annotations

import json
import threading

import pytest

from agentco.apps.accounts.services import Auth
from agentco.catalog import load_catalog
from agentco.switch import read_company
from agentco.resolver import resolve
from agentco.schema import CompanyConfig
from agentco.apps.pages.services.data import Data, DataError
from agentco.apps.pages.services.org import Org
from agentco.config.server import UIServer
from test_auth import GOOD, Browser
from test_license import MARKET, cat, company, folder_with, sell, vendor  # noqa: F401 (fixtures)
from test_permissions import company as make_company


def plan_of(folder):
    return resolve(load_catalog(MARKET), CompanyConfig(**read_company(folder / "company.yaml")[1]))


def test_a_company_starts_with_a_few_switches_more_on_later_and_off_again(tmp_path):
    folder = folder_with(tmp_path, company())                     # supply and finance on; HR, BI and others off
    restarts = []
    page = Org(folder, MARKET, restart=lambda f: restarts.append(f) or True)
    seen = page.overview("en")
    depts = {d["id"]: d for d in seen["departments"]}
    assert depts["leadership"]["always_on"] and depts["leadership"]["on"] and depts["taminot"]["on"] and not depts["hr"]["on"]
    assert seen["license"] == {} and depts["hr"]["covered"] and seen["total"]["agents"] == len(plan_of(folder).agents)
    recruiter = next(a for a in depts["hr"]["agents"] if a["id"] == "hr.recruiter")
    assert recruiter["on"] and not recruiter["running"] and recruiter["cost"] > 0     # what HR would bring, and its cost

    done = page.apply({"hr": True}, {"hr.analyst": False}, "en")                       # HR, without its analyst
    assert done["message"] == "Saved: the company restarted with the changes." and done["restarted"] and restarts == [folder]
    assert {"hr.head", "hr.recruiter"} <= set(plan_of(folder).agents) and "hr.analyst" not in plan_of(folder).agents
    hr = {d["id"]: d for d in done["page"]["departments"]}["hr"]
    assert hr["on"] and hr["running"] and {a["id"]: a["on"] for a in hr["agents"]}["hr.analyst"] is False

    page.apply({}, {"bi.forecast": True}, "en")                                         # one agent of a department that is off
    assert "bi.forecast" in plan_of(folder).agents
    page.apply({"hr": False}, {}, "en")
    assert not any(a.startswith("hr.") for a in plan_of(folder).agents)
    assert read_company(folder / "company.yaml")[1]["departments"]["hr"]["agents"]["analyst"] is False   # kept for next time

    for changes, code in (({"leadership": False}, "org.locked"), ({"nobody": True}, "org.unknown"), ({}, "org.nothing")):
        with pytest.raises(DataError) as refused:
            page.apply(changes, {}, "en")
        assert refused.value.code == code
    with pytest.raises(DataError) as unknown:
        page.apply({}, {"hr.nobody": True}, "en")
    assert unknown.value.code == "org.unknown"


def test_what_the_license_does_not_cover_stays_off_and_the_page_says_whom_to_ask(cat, vendor, tmp_path):  # noqa: F811
    cfg = company()
    folder = folder_with(tmp_path, cfg)
    sell(cat, cfg, folder)                                         # it bought supply and finance
    page = Org(folder, MARKET, restart=lambda f: False)
    seen = page.overview("en")
    depts = {d["id"]: d for d in seen["departments"]}
    assert seen["license"]["state"] == "valid" and seen["contact"] == "+998 90 000 00 00"
    assert depts["taminot"]["covered"] and depts["taminot"]["running"] and not depts["hr"]["covered"]
    done = page.apply({"hr": True}, {}, "en")
    assert done["message"].startswith("Saved: the changes apply when the company starts.")
    assert "Not in your license, so off until a new one is installed: HR. To add them, ask +998 90 000 00 00." in done["message"]
    hr = {d["id"]: d for d in done["page"]["departments"]}["hr"]
    assert hr["on"] and not hr["running"] and done["license_off"] == ["HR"]
    off = page.apply({"moliya": False}, {}, "en")                  # switching off what it bought is always possible
    assert not {d["id"]: d for d in off["page"]["departments"]}["moliya"]["on"] and off["license_off"] == ["HR"]


def test_a_change_that_would_break_the_company_is_refused_and_nothing_is_saved(tmp_path):
    cfg = company(departments={"taminot": True, "hr": True},
                  fronts={"hr-bot": {"type": "telegram", "label": "HR bot", "entry": "hr.head"}})
    folder = folder_with(tmp_path, cfg)
    page = Org(folder, MARKET, restart=lambda f: True)
    with pytest.raises(DataError) as broken:
        page.apply({"hr": False}, {}, "en")                        # the HR bot answers through HR's head
    assert broken.value.code == "org.plan" and "hr-bot" in str(broken.value)
    assert read_company(folder / "company.yaml")[1]["departments"]["hr"] is True


def test_the_departments_page_needs_the_permission_and_every_change_is_audited(tmp_path):
    """Seeing the page is settings.view; switching is agents.manage, which only our installer's accounts hold (the
    owner's decision, 2026-10-23): the client's owner and admins see it and change nothing."""
    api, engine, _ = make_company(tmp_path)
    folder = tmp_path / "client-demo"
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    auth.accounts.create("korish", GOOD + "v", roles=["viewer"])
    auth.accounts.create("admin", GOOD + "a", roles=["admin"])
    auth.accounts.create("ornatuvchi", GOOD + "i", roles=["owner", "installer"])
    server = UIServer(folder, 0, token="k" * 20, auth=auth, data=Data(folder, MARKET, restart=lambda f: False))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        viewer, owner, admin, ours = Browser(server), Browser(server), Browser(server), Browser(server)
        viewer.call("POST", "/api/auth/login", {"login": "korish", "password": GOOD + "v"})
        owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
        admin.call("POST", "/api/auth/login", {"login": "admin", "password": GOOD + "a"})
        ours.call("POST", "/api/auth/login", {"login": "ornatuvchi", "password": GOOD + "i"})
        assert viewer.call("GET", "/api/data/departments")[1]["code"] == "auth.forbidden"
        assert viewer.call("POST", "/api/data/departments/apply", {"departments": {"hr": False}})[1]["code"] == "auth.installer_only"
        for who in (owner, admin):
            status, page, _ = who.call("GET", "/api/data/departments")
            assert status == 200 and any(d["id"] == "hr" and d["on"] for d in page["departments"])
            status, refused, _ = who.call("POST", "/api/data/departments/apply", {"departments": {"hr": False}})
            assert (status, refused["code"]) == (403, "auth.installer_only")
            assert refused["error"] == "Departments are switched on and off by your installer."
            status, refused, _ = who.call("POST", "/api/setup/step", {"action": "org"})     # nor through the setup page
            assert (status, refused["code"]) == (403, "auth.installer_only")
        assert read_company(folder / "company.yaml")[1]["departments"]["hr"] is True     # nothing changed
        status, done, _ = ours.call("POST", "/api/data/departments/apply", {"departments": {"bi": False}, "agents": {"hr.payroll": False}})
        assert status == 200 and done["message"].startswith("Saved")
        rows = engine.store.query("SELECT detail FROM audit WHERE agent='web' AND kind='org.changed'")
        detail = json.loads(rows[0]["detail"])
        assert len(rows) == 1 and (detail["user"], detail["on"], detail["off"]) == ("ornatuvchi", [], ["bi", "hr.payroll"])
    finally:
        server.shutdown()
        server.server_close()
