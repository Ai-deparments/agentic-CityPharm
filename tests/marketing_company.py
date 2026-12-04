"""A made-up company with the Marketing department on a scripted model, for the marketing tests: its CompanyAPI, its
engine and the model, which records what it was asked."""

from __future__ import annotations

import json
from pathlib import Path

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.packages import search_path
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
CONFIG = {"company": {"id": "t", "name": "Test Co", "industry_pack": "general"},
          "people": [{"name": "Owner", "telegram_id": 1, "owner": True}],
          "departments": {"marketing": True, "savdo": False, "taminot": False, "moliya": False, "hr": False,
                          "bi": False},
          "packages": {"knowledge": False}}


def company(tmp_path, replies, config=None):
    folder = tmp_path / "client-t"
    folder.mkdir(exist_ok=True)
    cat = load_catalog(MARKET, company_dir=folder)
    plan = resolve(cat, CompanyConfig(**(config or CONFIG)))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    llm = ScriptedLLM(list(replies))
    engine = Engine(org, llm, Store(), packages_path=search_path(), company_dir=folder)
    return CompanyAPI(engine, folder, owner_chat="1"), engine, llm
