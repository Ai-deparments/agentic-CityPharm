"""The reserve's write tools through the real Engine, plan and package (2026-11-20): asked by the owner, a
`hr_add_to_reserve` call is checked by its dry run, kept with an approval and runs only once a person approves it (the
exact call); asked by someone without HR's rights, the dry run already refuses and no approval is even made. The HR
tables are not needed here: the reserve's functions are recorded instead (tests/hr/test_hr_reserve_agent.py runs them
for real). Every name here is invented."""

from __future__ import annotations

import json
from pathlib import Path

from hrapp.apps.hr.agents import full, reserve

ROOT = Path(__file__).resolve().parents[2]
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
STRANGER = {"name": "Begona", "telegram_id": 1003, "can_ask": ["hr"]}
ASK = {"tool": "hr-desk:hr_add_to_reserve",
       "input": {"name": "Jamshid Toirov", "telegram": "@jamshid_t", "position": "Sotuvchi"}}


def _org():
    from hrapp.bundle import client_org
    from hrapp.catalog import load_catalog
    from hrapp.onboard import finalize
    from hrapp.resolver import resolve
    from hrapp.schema import CompanyConfig
    cat = load_catalog(ROOT / "marketplace")
    cfg, _, _ = finalize({"company": {"name": "Demo Kompyuter", "industry_pack": "distribution", "language": "uz"}}, cat)
    cfg["departments"] = {**(cfg.get("departments") or {}), "hr": True}
    cfg["packages"] = {"hr-desk": True}
    cfg["people"] = [OWNER]
    cfg["backup"] = {"enabled": False}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    return json.loads(json.dumps(client_org(plan), default=str))


def test_an_approval_is_made_then_the_exact_call_runs_and_a_stranger_makes_none(monkeypatch):
    from hrapp.runtime.engine import Engine
    from hrapp.runtime.llm import ScriptedLLM
    from hrapp.runtime.packages import search_path
    from hrapp.runtime.store import Store
    calls = []

    def fake_add(acc, name, telegram="", phone="", position="", notes="", dry_run=False, **kw):
        calls.append({"name": name, "telegram": telegram, "position": position, "dry_run": dry_run,
                      "approval": (kw.get("acting_call") or {}).get("approval")})
        return {"preview": f"Rezervga qoʻshish: {name}"} if dry_run else {"done": True}

    monkeypatch.setattr(reserve, "add_to_reserve", fake_add)
    monkeypatch.setattr(full, "access", lambda asker, section: full.Access(True) if (asker or {}).get("owner")
                        else full.refusal("no"))
    org = _org()
    head, onboarding = org["agents"]["hr.head"]["tools"], org["agents"]["hr.onboarding"]["tools"]
    assert {"hr-desk:hr_find_candidates", "hr-desk:hr_add_to_reserve", "hr-desk:hr_move_to_vacancy"} <= set(head)
    assert "hr-desk:hr_add_to_reserve" in org["agents"]["hr.recruiter"]["tools"]
    assert not {"hr-desk:hr_find_candidates", "hr-desk:hr_add_to_reserve"} & set(onboarding)    # new hires' bot

    engine = Engine(org, ScriptedLLM([ASK, "Tasdiqlashga yubordim"]), Store(), packages_path=search_path())
    with engine.asking(OWNER):
        engine.run("hr.head", "Jamshid Toirovni rezervga qoʻsh, @jamshid_t, sotuvchi")
    assert "needs_approval" in json.dumps(engine.llm.calls[1]["messages"], ensure_ascii=False)
    assert [c["dry_run"] for c in calls] == [True]                       # only the check ran
    aid = int(engine.store.query("SELECT id FROM approvals ORDER BY id DESC LIMIT 1")[0]["id"])
    engine.store.decide_approval(aid, True, "Egasi")
    engine.run_approved(aid)
    assert calls[-1] == {"name": "Jamshid Toirov", "telegram": "@jamshid_t", "position": "Sotuvchi", "dry_run": False,
                         "approval": aid}                                 # the exact call, on that approval

    calls.clear()
    stranger = Engine(org, ScriptedLLM([ASK, "Yoʻq"]), Store(), packages_path=search_path())
    before = len(stranger.store.query("SELECT id FROM approvals"))
    with stranger.asking(STRANGER):
        stranger.run("hr.head", "Jamshid Toirovni rezervga qoʻsh")
    assert "refused" in json.dumps(stranger.llm.calls[1]["messages"], ensure_ascii=False)
    assert calls == [] and len(stranger.store.query("SELECT id FROM approvals")) == before
