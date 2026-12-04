"""The owner reads HR's records through the hr-desk tools with the platform's masking on: the model gets placeholders
([PHONE_1]), the owner's answer the real phone (runtime/masking.py unmasks what leaves the model). The Engine, the plan
and the package are the real ones; the record is invented (no HR table is needed: the card is given)."""

from __future__ import annotations

import json
from pathlib import Path

from hrapp.apps.hr.agents import full

ROOT = Path(__file__).resolve().parents[2]
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
CARD = {"ref": "K-5", "candidate": "Behzod Rezervov", "pool": "reserve", "phone": "+998 93 444 55 66",
        "telegram_username": "behzod_rez", "headline": "Sotuv menejeri"}


def test_the_owner_gets_real_values_through_the_masking(monkeypatch):
    from hrapp.bundle import client_org
    from hrapp.catalog import load_catalog
    from hrapp.onboard import finalize
    from hrapp.resolver import resolve
    from hrapp.runtime.engine import Engine
    from hrapp.runtime.llm import ScriptedLLM
    from hrapp.runtime.packages import search_path
    from hrapp.runtime.store import Store
    from hrapp.schema import CompanyConfig
    monkeypatch.setattr(full, "candidate", lambda acc, who: dict(CARD))
    monkeypatch.setattr(full, "access", lambda asker, section: full.Access(True) if (asker or {}).get("owner")
                        else full.refusal("no"))
    cat = load_catalog(ROOT / "marketplace")
    cfg, _, _ = finalize({"company": {"name": "Demo Kompyuter", "industry_pack": "distribution", "language": "uz"}}, cat)
    cfg["departments"] = {**(cfg.get("departments") or {}), "hr": True}
    cfg["packages"] = {"hr-desk": True}
    cfg["people"] = [OWNER]
    cfg["backup"] = {"enabled": False}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    ask = {"tool": "hr-desk:hr_candidate", "input": {"who": "Behzod"}}
    engine = Engine(org, ScriptedLLM([ask, "Ha, rezervda. Telefoni [PHONE_1]"]), Store(), packages_path=search_path())
    assert "hr-desk:hr_candidate" in engine.agents["hr.head"]["tools"]          # the package's grant reached HR
    with engine.asking(OWNER):
        turn = engine.run("hr.head", "Behzod rezervdami? telefoni?")
    seen = json.dumps(engine.llm.calls[1]["messages"], ensure_ascii=False)
    assert "+998 93 444 55 66" not in seen and "[PHONE_1]" in seen             # the model: a placeholder
    assert turn.text == "Ha, rezervda. Telefoni +998 93 444 55 66"            # the owner: the real phone
    engine2 = Engine(org, ScriptedLLM([ask, "Yoʻq"]), Store(), packages_path=search_path())
    with engine2.asking({"name": "Begona", "telegram_id": 9}):
        engine2.run("hr.head", "Behzod telefoni?")
    assert "444 55 66" not in json.dumps(engine2.llm.calls[1]["messages"], ensure_ascii=False)   # refused in code
