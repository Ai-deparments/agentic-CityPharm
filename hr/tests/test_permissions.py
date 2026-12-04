"""The shared test company the HR tests build on: one HR department (the app's only one), its people with their
`can_ask`, and an engine with scripted answers."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import yaml

from hrapp import companyfile

from hrapp.bundle import client_org
from hrapp.catalog import load_catalog
from hrapp.onboard import finalize
from hrapp.resolver import resolve
from hrapp.runtime.api import CompanyAPI, FrontError
from hrapp.runtime.engine import Engine
from hrapp.runtime.llm import ScriptedLLM
from hrapp.runtime.store import Store
from hrapp.runtime.telegram import TelegramGateway
from hrapp.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER, DIRECTOR, SUPPLY, HR, BUYER, OLD = 1, 2, 3, 4, 5, 6
PEOPLE = [
    {"name": "Otabek", "telegram_id": OWNER, "owner": True},
    {"name": "Dilshod", "telegram_id": DIRECTOR, "role": "Bosh direktor", "can_ask": "*"},
    {"name": "Sardor", "telegram_id": SUPPLY, "role": "Ta'minot direktori", "can_ask": ["taminot", "data"], "approver_for": ["taminot"]},
    {"name": "Aziz", "telegram_id": HR, "role": "HR menejeri", "can_ask": ["hr"]},
    {"name": "Kamola", "telegram_id": BUYER, "role": "Xaridor", "can_ask": ["taminot.category-buyer#ingredientlar"]},
    {"name": "Eski", "telegram_id": OLD, "role": "Kassir"},                     # added before permissions: can ask everyone
]


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from hrapp import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def company(tmp_path, people=PEOPLE, fronts=None, replies=("OK",)):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "general"}}, cat)
    cfg["people"], cfg["fronts"] = people, fronts or {}
    folder = tmp_path / "client-demo"
    folder.mkdir(exist_ok=True)
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies) * 20), Store(), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine, plan
