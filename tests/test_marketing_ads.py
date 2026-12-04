"""The ads and the people they bring (docs/marketing.md → Ads and leads): a campaign counts the people it brought (leads,
Direct conversations started, 3-second video views) and is judged by its own goal; the runtime keeps each brand's ad
account beside its Instagram (each day, a day nothing ran as 0, the 30 days before read once, never a demo answer);
the Analytics page shows it with every post's numbers; and the targetologist has the tools to see all of it, the
seller desk's customers counted by where they came from included, never a name or a phone."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from agentco import contracts
from agentco.apps.marketing.models import MarketingAdDay, MarketingCampaign, MarketingSync
from agentco.apps.marketing.sync import ad_brands, marketing_tick
from agentco.apps.seller.models import SellerCustomer, SellerMessage, SellerOrder
from agentco.catalog import load_catalog
from agentco.runtime import clock
from agentco.runtime.connectors import load_python_tools
from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in
from test_marketing_pages import social

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
NOW = datetime.now(timezone.utc)
ENV = {"META_BRANDS": json.dumps({"alfa": {"name": "Alfa", "ad_account_id": "555"},
                                  "beta": {"name": "Beta", "ad_account_id": "666"}, "gamma": {"name": "Gamma"}})}
ACTIONS = [{"action_type": "link_click", "value": "120"}, {"action_type": "lead", "value": "6"},
           {"action_type": "onsite_conversion.lead_grouped", "value": "4"},
           {"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "15"},
           {"action_type": "video_view", "value": "900"}]


class Engine:
    """What marketing_tick uses of the runtime's engine: its store and the social and ads connectors' tools."""

    def __init__(self, store, social=None, ads=None):
        self.store, self.tools = store, {"social": social or {}, "ads": ads or {}}

    def _impl(self, cap):
        return self.tools.get(cap) or {}


def ads(asked, demo=False, ids=("c1",)):
    def campaign_stats(days=7, by_day=False, brand=""):
        asked.append((brand, days))
        if brand == "Beta":
            return {"error": "Meta ads (Beta) are not connected yet: META_SYSTEM_USER_TOKEN missing in .env"}
        today = clock.company_date()
        out = {"days": days, "currency": "USD", "totals": {},
               "campaigns": [{"id": cid, "name": f"{brand} {cid}", "status": "ACTIVE", "goal": "engagement",
                              "result_type": "conversations", "daily_budget": 5, "ends": None, "spend": 30.0,
                              "impressions": 9000, "reach": 3000, "clicks": 120, "frequency": 3.0, "ctr_pct": 1.33,
                              "results": 15, "leads": 6, "conversations": 15, "video_views": 900,
                              "warnings": ["the audience is tired"]} for cid in ids],
               "by_day": [{"day": (today - timedelta(days=n)).isoformat(), "spend": 3.0, "impressions": 900, "clicks": 12,
                           "leads": 1, "conversations": 2, "video_views": 90} for n in (0, 1, 2, 40)]}
        return dict(out, demo=True) if demo else out
    return {"campaign_stats": campaign_stats}


def kept(store, model, **where):
    with store.using():
        return list(store.manager(model).filter(**where).order_by("id").values())


def meta(monkeypatch, asked):
    """graph.facebook.com for one ad account: a Direct campaign and a traffic one."""
    today = clock.company_date()

    def get(url, params=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(params or {})
        asked.append((path, p))
        table = {
            "act_555": {"name": "A", "currency": "USD", "timezone_name": "Asia/Tashkent", "account_status": 1},
            "act_555/campaigns": {"data": [
                {"id": "70001", "name": "Direct oktabr", "status": "ACTIVE", "objective": "OUTCOME_ENGAGEMENT", "daily_budget": "500"},
                {"id": "70002", "name": "Trafik", "status": "PAUSED", "objective": "OUTCOME_TRAFFIC", "daily_budget": "300"}]},
            "act_555/adsets": {"data": [{"campaign_id": "70001", "optimization_goal": "CONVERSATIONS"},
                                        {"campaign_id": "70002", "optimization_goal": "LINK_CLICKS"}]}}
        if path == "act_555/insights" and p.get("level") == "account":
            body = {"data": [{"date_start": (today - timedelta(days=1)).isoformat(), "spend": "25", "impressions": "6000",
                              "clicks": "90", "actions": ACTIONS},
                             {"date_start": today.isoformat(), "spend": "15", "impressions": "3000", "clicks": "70",
                              "actions": ACTIONS[:1]}]}
        elif path == "act_555/insights":
            body = {"data": [{"campaign_id": "70001", "spend": "30", "impressions": "9000", "reach": "3000",
                              "frequency": "3", "clicks": "150", "ctr": "1.67", "actions": ACTIONS},
                             {"campaign_id": "70002", "spend": "10", "impressions": "4000", "reach": "3500",
                              "frequency": "1.1", "clicks": "40", "ctr": "1.0", "actions": ACTIONS[:1]}]}
        else:
            body = table.get(path)
        return httpx.Response(200 if body else 400, json=body or {"error": {"message": f"no such path {path}"}})

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "555")
    monkeypatch.delenv("META_BRANDS", raising=False)
    monkeypatch.delenv("META_API_VERSION", raising=False)


def test_a_campaign_counts_the_people_it_brought_and_is_judged_by_its_own_goal(monkeypatch):
    asked = []
    meta(monkeypatch, asked)
    stats = load_python_tools("meta-ads", "tools.py", "real", MARKET)["campaign_stats"]
    out = stats(days=29, by_day=True)
    assert contracts.problems(contracts.tool("ads", "campaign_stats").returns, out) == []
    direct, traffic = (next(c for c in out["campaigns"] if c["id"] == i) for i in ("70001", "70002"))
    assert (direct["result_type"], direct["results"]) == ("conversations", 15)        # a messages campaign: conversations
    assert (direct["leads"], direct["conversations"], direct["video_views"]) == (6, 15, 900)   # Meta's "lead", never a sum
    assert (direct["cost_per_conversation"], direct["cost_per_lead"]) == (2.0, 5.0)
    assert (traffic["result_type"], traffic["results"], traffic["leads"], traffic["cost_per_lead"]) == ("link_click", 120, 0, None)
    assert (out["totals"]["leads"], out["totals"]["conversations"], out["totals"]["cost_per_lead"]) == (6, 15, 6.667)
    assert [(d["spend"], d["leads"], d["conversations"]) for d in out["by_day"]] == [(25.0, 6, 15), (15.0, 0, 0)]
    daily = [p for path, p in asked if path == "act_555/insights" and p.get("level") == "account"]
    assert len(daily) == 1 and daily[0]["time_increment"] == 1
    asked.clear()
    assert "by_day" not in stats(days=7)                                                # asked only when wanted
    assert not [p for path, p in asked if p.get("level") == "account"]
    demo = load_python_tools("meta-ads", "tools.py", "mock", MARKET)["campaign_stats"](days=29, by_day=True)
    assert demo["demo"] and len(demo["by_day"]) == 30 and "leads" in demo["campaigns"][0]
    assert contracts.problems(contracts.tool("ads", "campaign_stats").returns, demo) == []
    monkeypatch.setenv("META_BRANDS", json.dumps({"alfa": {"name": "Alfa"}}))           # brands, none with an ad account
    mine = load_python_tools("meta-ads", "tools.py", "mock", MARKET)["campaign_stats"](days=29, by_day=True)
    assert mine["demo"] and mine["campaigns"]          # the company's own account: never an empty answer kept as real


def test_campaign_stats_says_which_changes_were_approved_and_made(monkeypatch):
    """The owner, 2026-11-18 («o'chirilgan yoki o'chirilmaganini biladigan qilgin»): the CMO answered «#33 hali
    tasdiqlanganmi, bilmayman» 25 minutes after #33 paused the campaign. campaign_stats carries each campaign's changes
    of the last 3 days from the company's approvals, waiting or done, and the new campaigns still waiting. #36 (a Bento Lab
    pause) was approved and failed — Meta refused it, the ad account UNSETTLED with 18.21 USD due — and the CMO said
    «tasdiqlanmagan»: a failed change and an ad account Meta has stopped are said as they are."""
    import time

    from agentco.apps.operations.models import Approval
    from agentco.runtime.store import Store
    meta(monkeypatch, [])
    store = Store()

    def ask(tool, **args):
        with store.using():
            return store.manager(Approval).ask("marketing.ads", "marketing.head", tool, 0, "test",
                                               payload=json.dumps({"tool": tool, "args": args}))

    def made(aid):
        store.decide_approval(aid, True, "Begzod")
        store.finish_approval(aid, "done")
    paused = ask("ads:pause_campaign", campaign_id="70001")
    created = ask("ads:create_campaign", name="Trafik", daily_budget=3)
    budget = ask("ads:set_daily_budget", campaign_id="70002", daily_budget=7)
    new = ask("ads:create_campaign", name="Yangi link", daily_budget=5)
    old = ask("ads:activate_campaign", campaign_id="70001")
    refused = ask("ads:activate_campaign", campaign_id="70002")
    no = ask("ads:pause_campaign", campaign_id="70002")
    talk = store.create_approval("marketing.head", "owner", "Bloger bilan shartnoma", 0, "no tool call")
    made(paused), made(created), made(old)
    store.decide_approval(refused, True, "Begzod")
    store.finish_approval(refused, "failed")                                           # approved, Meta refused it
    store.decide_approval(no, False, "Begzod")
    with store.using():
        store.manager(Approval).filter(id=old).update(ts=time.time() - 4 * 86400)      # older than 3 days: left out
    stats = load_python_tools("meta-ads", "tools.py", "real", MARKET, store=store)["campaign_stats"]
    out = stats(days=7)
    assert contracts.problems(contracts.tool("ads", "campaign_stats").returns, out) == []
    direct, traffic = (next(c for c in out["campaigns"] if c["id"] == i) for i in ("70001", "70002"))
    assert [(c["approval"], c["change"], c["status"]) for c in direct["changes"]] == [(paused, "pause", "done")]
    assert direct["changes"][0]["when"].startswith(clock.company_today() + " ")     # when it was approved, our clock
    assert [(c["approval"], c["change"], c["status"]) for c in traffic["changes"]] == [
        (no, "pause", "rejected"), (refused, "activate", "failed"), (budget, "budget", "waiting"),
        (created, "create", "done")]                                                   # a new one found by its name
    assert traffic["changes"][2]["daily_budget"] == 7 and "Meta did not make it" in traffic["changes"][1]["note"]
    assert "account_problem" not in out                                                # an active ad account
    assert [(w["approval"], w["name"], w["status"]) for w in out["waiting"]] == [(new, "Yangi link", "waiting")]
    listed = [c["approval"] for row in out["campaigns"] for c in row.get("changes") or []] + [new]
    assert talk not in listed and old not in listed                                     # not a campaign's change / too old
    served = httpx.get

    def unsettled(url, params=None, timeout=None):                                     # a balance Meta wants paid
        answer = served(url, params, timeout)
        if url.endswith("/act_555"):
            return httpx.Response(200, json=dict(answer.json(), account_status=3, balance="1821"))
        return answer
    monkeypatch.setattr(httpx, "get", unsettled)
    stopped = stats(days=7)
    assert stopped["account_problem"]["status"] == "UNSETTLED" and stopped["account_problem"]["balance_due"] == 18.21
    assert stopped["account_problem"]["can_spend"] is False and "still says ACTIVE" in stopped["account_problem"]["note"]
    assert contracts.problems(contracts.tool("ads", "campaign_stats").returns, stopped) == []
    monkeypatch.setattr(httpx, "get", served)
    plain = load_python_tools("meta-ads", "tools.py", "real", MARKET)["campaign_stats"](days=7)
    assert "waiting" not in plain and not any("changes" in c for c in plain["campaigns"])   # no database: as before


def test_the_runtime_keeps_each_brands_ad_account_by_day_and_never_a_demo_one(site):  # noqa: F811
    _, engine, _ = site
    assert ad_brands(ENV) == ["Alfa", "Beta"] and ad_brands({}) == []               # no brand: nothing read
    now, asked = clock.company_now(), []
    line = marketing_tick(Engine(engine.store, ads=ads(asked)), now, ENV)
    assert line == "ads: 1/2 ad account(s) read, 1 campaigns; not read: Beta"
    assert asked == [("Alfa", 29), ("Alfa", 59), ("Beta", 29)]              # the 30 days before, read once
    days = kept(engine.store, MarketingAdDay, brand="Alfa")
    assert len(days) == 60 and sum(float(d["spend"]) for d in days) == 12.0      # a day nothing ran is kept as 0
    assert [c["name"] for c in kept(engine.store, MarketingCampaign)] == ["Alfa c1"]
    with engine.store.using():
        state = engine.store.manager(MarketingSync).state("meta_ads")
    assert state["ok"] is True and state["counts"]["failed"] == ["Beta"]
    asked.clear()
    marketing_tick(Engine(engine.store, ads=ads(asked, ids=("c2",))), now + timedelta(minutes=61), ENV)
    assert asked == [("Alfa", 29), ("Beta", 29)]                            # kept now: not read again
    assert [c["campaign_id"] for c in kept(engine.store, MarketingCampaign)] == ["c2"]   # one Meta no longer lists: gone
    engine.store.execute("DELETE FROM marketing_ad_days")
    engine.store.execute("DELETE FROM marketing_sync")
    assert marketing_tick(Engine(engine.store, ads=ads([], demo=True)), now, ENV) is None
    assert kept(engine.store, MarketingAdDay) == []


def test_a_read_cut_off_by_a_restart_is_read_again_at_once_not_an_hour_later():
    """A client, 2026-11-24: a brand saved during the first read restarted the runtime; the read's start was kept as
    if it had run, so the Analytics page stayed empty for an hour, and the brand's change was never seen."""
    from agentco.apps.marketing.sync import cut_off, due
    began = datetime(2026, 11, 24, 14, 43, tzinfo=timezone.utc)
    now = began + timedelta(minutes=7)
    cut = {"last_run_at": began, "last_ok_at": None, "ok": None, "counts": None}
    assert cut_off(cut) and due(cut, now, ["Alfa"], "s1", first=True)          # a new process: read again now
    assert not due(cut, now, ["Alfa"], "s1")                                   # the process that began it: still reading
    done = {"last_run_at": began, "last_ok_at": began, "ok": True, "counts": {"names": ["Alfa"], "setup": "s1"}}
    assert not cut_off(done) and not due(done, now, ["Alfa"], "s1", first=True)    # it ended: an hour, as before
    again = dict(done, last_run_at=now)                                        # a later read that never ended
    assert cut_off(again) and due(again, now + timedelta(minutes=1), ["Alfa"], "s1", first=True)
    failed = dict(again, ok=False)                                             # a failure: 15 minutes, as before
    assert not cut_off(failed) and not due(failed, now + timedelta(minutes=1), ["Alfa"], "s1", first=True)


def seller_customers(store):
    """Four of the seller's customers: one from an Alfa ad (left a lead), one by themselves (ordered), one from a
    Telegram link, one from a Beta ad."""
    def one(channel, ref, brand, source, name):
        with store.using():
            c = store.manager(SellerCustomer).touch(channel, ref, NOW, brand=brand, name=name)
            store.manager(SellerCustomer).set_source_once(c["id"], source)
            store.manager(SellerMessage).log(c["id"], "in", "customer", "Narxi qancha?", NOW)
        return c["id"]
    ad = one("ig", "9001", "Alfa", "ad:120 · Kuzgi aksiya", "Aziza Karimova")
    own = one("ig", "9002", "Alfa", "organic", "Bek")
    one("tg", "5001", "", "tg:promo", "Ali")
    one("ig", "9003", "Beta", "ad:777 · Beta reklama", "Vali")
    with store.using():
        store.manager(SellerOrder).add(ad, "lead", "Krem", NOW, name="Aziza Karimova", phone="+998 90 123 45 67",
                                       source="ad:120 · Kuzgi aksiya")
        store.manager(SellerOrder).add(own, "order", "Krem 2", NOW, name="Bek", phone="+998 91 000 00 00", source="organic")


def test_the_analytics_page_shows_the_ads_and_every_posts_numbers(site, tmp_path):  # noqa: F811
    from test_marketing_pages import brands_now
    server, engine, _ = site
    env = {"META_BRANDS": json.dumps({"alfa": {"name": "Alfa", "ig_user_id": "1", "ad_account_id": "555", "competitors": ["rival_one"]},
                                      "beta": {"name": "Beta", "ig_user_id": "2"}, "gamma": {"name": "Gamma", "ig_user_id": "3"}})}
    marketing_tick(Engine(engine.store, social=social(), ads=ads([])), clock.company_now(), env)
    brands_now(tmp_path, env)
    seller_customers(engine.store)
    owner = signed_in(server, engine, "egasi", "owner")
    status, page, _ = owner.call("GET", "/api/marketing/analytics?brand=Alfa")
    assert status == 200, page
    a = page["ads"]
    assert (a["brand"], a["own"], a["currency"]) == ("Alfa", True, "USD")
    t = a["totals"]
    assert (t["spend"], t["leads"], t["conversations"], t["people"], t["cost_per_person"]) == (9.0, 3, 6, 9, 1.0)
    assert a["previous"]["spend"] == 3.0 and len(a["days"]) == 30                 # the 30 days before, kept once
    c = a["campaigns"][0]
    assert (c["name"], c["cost_per_conversation"], c["cost_per_lead"], c["warnings"]) == ("Alfa c1", 2.0, 5.0, ["the audience is tired"])
    assert "people" not in page                       # who wrote and from where is off the page (the owner, 2026-11-24)
    text = json.dumps(page, ensure_ascii=False)
    assert "Aziza" not in text and "123 45 67" not in text and "Bek" not in text      # never named
    assert "post_table" not in page                                                  # the table of every number is gone
    assert (page["tiles"]["video_views"], page["tiles"]["engagement_pct"]) == (900, 7.0)
    beta = owner.call("GET", "/api/marketing/analytics?brand=Beta")[1]
    assert beta["ads"] is None and beta["missing"]["ads"] == ["ad_account_id"]          # no ad account given: none


def test_the_targetologist_sees_instagram_whole_and_the_people_who_came(tmp_path):
    from test_seller_desk import CONFIG, company
    cat = load_catalog(MARKET)
    zayn = next(a for a in cat.departments["marketing"].agents if a.id == "ads")
    assert {"social:account_stats", "social:account_days", "social:post_stats", "social:direct_messages",
            "ads:campaign_stats"} <= set(zayn.tools)
    CONFIG["departments"]["marketing"]["agents"]["ads"] = True
    try:
        _, engine, llm = company(tmp_path, [{"tool": "seller-desk:lead_stats", "input": {"days": 30}},
                                            "30 kunda reklamadan 1 kishi keldi."])
    finally:
        CONFIG["departments"]["marketing"]["agents"].pop("ads")
    seller_customers(engine.store)
    with engine.store.using():
        d = engine.store.manager(SellerCustomer).arrivals(NOW - timedelta(days=30), "UTC", "Alfa")
    assert (d["new_customers"], d["by_channel"], d["leads"], d["orders"]) == (3, {"tg": 1, "ig": 2}, 1, 1)   # not Beta's
    assert d["by_origin"] == {"ad": 1, "post": 0, "story": 0, "link": 1, "organic": 1}
    assert d["from_ads"] == {"customers": 1, "leads": 1, "orders": 0}
    assert d["ads"] == [{"ad_id": "120", "title": "Kuzgi aksiya", "customers": 1, "leads": 1, "orders": 0}]
    assert "Aziza" not in json.dumps(d, ensure_ascii=False, default=str)                # counted, never named
    turn = engine.run("marketing.ads", "Reklamadan nechta odam keldi?")
    assert turn.text.startswith("30 kunda")
    assert {"seller-desk__lead_stats", "social__account_days", "social__direct_messages"} <= set(llm.calls[0]["tools"])
    seen = json.dumps(llm.calls[1], ensure_ascii=False)
    assert '\\"new_customers\\": 4' in seen or '"new_customers": 4' in seen
    assert "Aziza" not in seen and "123 45 67" not in seen
