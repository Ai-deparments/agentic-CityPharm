"""The kernel's two changes for H.B.B (02.12, ported from the template's other line):

- an agent may stay out of routing (`routed: false`): the router never offers HR's team, only its head H.B.B
  (hr.head); named or delegated they still work;
- after an approval the agent that asked carries on in the approver's conversation (api._carry_on), only when the
  approver is the person who asked for it.

Every name and number here is invented."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from hrapp.catalog import load_catalog
from hrapp.onboard import finalize
from hrapp.resolver import resolve
from hrapp.schema import CompanyConfig
from hrapp.who import identity
from test_permissions import MARKET, PEOPLE, company

TEAM = ("hr.recruiter", "hr.payroll", "hr.analyst", "hr.onboarding")
FRONT = {"main": {"type": "telegram", "label": "HR bot", "entry": "hr", "reach": ["hr"]}}


def test_hr_s_team_is_out_of_routing_and_its_head_is_in():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Namuna HR", "industry_pack": "general"}}, cat)
    cfg["people"] = PEOPLE
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert plan.agents["hr.head"].routed is True
    for sub in TEAM:
        assert plan.agents[sub].routed is False, sub


def test_the_router_is_offered_h_b_b_only_never_its_team(tmp_path, monkeypatch):
    monkeypatch.setenv("HRAPP_ROUTING", "on")
    api, engine, _ = company(tmp_path, fronts=FRONT)
    offered = {}

    def route(task, candidates, usual, recent=(), names=()):
        offered["candidates"], offered["usual"] = list(candidates), usual
        return None

    monkeypatch.setattr(engine, "route", route)
    api.route("main", "Oshpazga nomzod topib ber", None)
    assert offered, "the router was not asked"
    assert "hr.head" in offered["candidates"]
    assert not set(TEAM) & set(offered["candidates"])
    for sub in TEAM:                                  # still in the plan: reached by name or delegation
        assert sub in engine.agents and engine.agents[sub].get("routed") is False


def test_after_an_approval_the_asker_s_own_request_carries_on(tmp_path, monkeypatch):
    api, engine, _ = company(tmp_path, fronts=FRONT)
    person = {"name": "Aziz", "telegram_id": 4}
    asked = []

    def ask(fid, text, person=None, agent=None, chat=None, sender=None):
        asked.append({"fid": fid, "text": text, "agent": agent})
        return SimpleNamespace(text="Aziz Karimov nomzod qilib qoʻshildi va unga yozildi.")

    monkeypatch.setattr(api, "ask", ask)
    approval = {"id": 7, "agent": "hr.head", "action": "hr-desk:hr_add_candidate", "asked_by": identity(person)}
    said = api._carry_on("main", person, approval, None, None, "✅ Bajarildi: K-12")
    assert said == "Aziz Karimov nomzod qilib qoʻshildi va unga yozildi."
    assert asked[0]["agent"] == "hr.head" and "Its result: ✅ Bajarildi: K-12" in asked[0]["text"]
    assert "do not run this change again" in asked[0]["text"]
    # another person approved it: the tool's own line stands, nobody is asked
    other = {"name": "Dilshod", "telegram_id": 2}
    assert api._carry_on("main", other, approval, None, None, "✅ Bajarildi: K-12") is None
    # nobody asked for it (a schedule): the same
    assert api._carry_on("main", person, {**approval, "asked_by": None}, None, None, "✅") is None
    assert len(asked) == 1
