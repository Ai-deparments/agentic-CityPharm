"""The Marketing page's copy for the agents (capability brand_page, connector marketing-page; docs/marketing.md):
the same numbers the owner sees on Marketing → Analytics, dated, read from the company's own database, real by default
(the platform's own data), never a customer's name; the content planners read the real account from it."""

from __future__ import annotations

import json
from pathlib import Path

from agentco import contracts
from agentco.apps.marketing.sync import marketing_tick
from agentco.catalog import load_catalog
from agentco.runtime import clock
from agentco.runtime.connectors import load_python_tools
from test_auth import site  # noqa: F401 (a fixture)
from test_marketing_pages import ENV, FakeEngine, social

MARKET = Path(__file__).resolve().parent.parent / "marketplace"


def page(monkeypatch, store=None, mode="real"):
    tools = load_python_tools("marketing-page", "tools.py", mode, MARKET, store=store)
    return tools["brand_page"]


def test_an_agent_reads_a_brands_page_as_the_owner_sees_it(site, monkeypatch):  # noqa: F811
    _, engine, _ = site
    monkeypatch.setenv("META_BRANDS", ENV["META_BRANDS"])                         # the brands, as the runtime has them
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "t" * 30)
    brand_page = page(monkeypatch, engine.store)
    assert brand_page()["unavailable"] is True                                   # nothing kept yet: said, not faked
    marketing_tick(FakeEngine(engine.store, social()), clock.company_now(), ENV)
    every = brand_page()
    assert [b["brand"] for b in every["brands"]] == ["Alfa", "Beta", "Gamma"] and "name a brand" in every["note"]
    assert every["brands"][0]["followers"] == 1000 and every["as_of"]
    out = brand_page(brand="alfa")
    assert contracts.problems(contracts.tool("brand_page", "brand_page").returns, out) == []
    assert (out["brand"], out["account"], out["tiles"]["reach"], out["followers_30_days_ago"]) == ("Alfa", "@alfa_official", 450, 997)
    post = out["posts"][0]
    assert (post["kind"], post["likes"], post["views"], post["engagement_pct"]) == ("reel", 20, 900, 7.0)
    assert out["audience"]["gender"][0] == ["F", 80] and out["competitors"]["accounts"][0]["username"] == "rival_one"
    assert brand_page(brand="@beta_official")["brand"] == "Beta"                 # by the Instagram username too
    gamma = brand_page(brand="Gamma")                                             # a brand never read: said so
    assert gamma["unavailable"] is True and "no Instagram numbers kept yet" in gamma["error"]
    assert "no brand «Delta»" in brand_page(brand="Delta")["error"]
    assert "Narxi qancha" not in json.dumps(out, ensure_ascii=False)             # never a Direct message


def test_demo_mode_and_outside_the_company(monkeypatch):
    demo = page(monkeypatch, mode="mock")()
    assert demo["demo"] is True and contracts.problems(contracts.tool("brand_page", "brand_page").returns, demo) == []
    assert page(monkeypatch)()["unavailable"] is True                            # not bound to a company's database


def test_the_page_is_the_platforms_own_data_real_by_default_and_the_planners_have_it():
    cat = load_catalog(MARKET)
    assert cat.connectors["marketing-page"].first_mode() == "real"
    holders = {a.id for a in cat.departments["marketing"].agents if "brand_page:brand_page" in a.tools}
    assert {"smm", "analytics", "head", "copywriter", "ads"} <= holders
    topic = (MARKET / "packages" / "marketing-playbook" / "library" / "content-plan.md").read_text(encoding="utf-8")
    assert "brand_page:brand_page(brand)" in topic and "Who you write for" in topic and "strongest ideas" in topic
