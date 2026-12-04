"""Marketing: the instagram and meta-ads connectors (demo data, limits in code, the official API's shapes) and how a change
that touches the outside world happens — a person approves the exact change, and approving it runs it, once."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import yaml

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER = 1
SOON = (date.today() + timedelta(days=14)).isoformat()


def tools(connector, mode="mock"):
    return load_python_tools(connector, "tools.py", mode, MARKET)


def company(tmp_path, script, lang="uz"):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food", "language": lang}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"].update({"social": {"use": "instagram", "mode": "mock"}, "ads": {"use": "meta-ads", "mode": "mock"}})
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    told = []
    engine = Engine(org, ScriptedLLM(script), Store(), notifier=lambda to, text: told.append((to, text)), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine, told


def budget(engine, cid="demo-c1"):
    return {c["id"]: c for c in engine.connector_tools["ads"]["campaign_stats"](7)["campaigns"]}[cid]


# ------------------------------------------------------------------ demo data and limits in code

def test_instagram_demo_shows_what_people_love_and_ask_for():
    ig = tools("instagram")
    stats = ig["post_stats"](days=30)
    assert stats["demo"] and stats["how_ranked"].startswith("ranked by what people do")
    assert stats["top"][0]["caption"].startswith("Oshxonamiz ichidan")             # the behind-the-scenes reel people shared
    assert stats["by_format"]["reel"]["avg_reach"] > stats["by_format"]["photo"]["avg_reach"] and stats["best_hours"]
    said = ig["comments"](days=30)
    assert said["count"] >= 10 and said["unanswered"] <= said["count"]
    assert all(set(c) == {"post", "post_caption", "text", "date", "likes", "answered"} for c in said["comments"])   # no authors
    rival = ig["competitor_posts"]("@rival_burger")
    assert rival["account"] == "@rival_burger" and rival["posts_per_week"] > 0 and len(rival["top"]) == 3
    assert "username" in ig["competitor_posts"]("not a name!")["error"]
    assert ig["account_stats"](days=7, audience=True)["audience"]["city"][0][0] == "Tashkent"


def test_a_post_is_checked_before_anyone_is_asked_to_approve_it(monkeypatch):
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")                                   # previews are in the company's language
    ig = tools("instagram")
    assert "https://" in ig["publish_post"]("reel", "http://cdn/v.mp4", "Salom")["error"]
    assert "2200" in ig["publish_post"]("photo", "https://cdn/a.jpg", "x" * 2201)["error"]
    assert "30" in ig["publish_post"]("photo", "https://cdn/a.jpg", " ".join(f"#t{i}" for i in range(31)))["error"]
    assert "2–10" in ig["publish_post"]("carousel", "https://cdn/a.jpg")["error"]          # one picture is not a carousel
    assert "2–10" in ig["publish_post"]("carousel", media_urls=[f"https://cdn/{i}.jpg" for i in range(11)])["error"]
    assert "https://" in ig["publish_post"]("carousel", media_urls=["https://cdn/1.jpg", "http://cdn/2.jpg"])["error"]
    slides = ig["publish_post"]("carousel", media_urls=["https://cdn/1.jpg", "https://cdn/2.mp4"], caption="Yangi", dry_run=True)
    assert "a carousel of 2 slides" in slides["preview"] and "https://cdn/1.jpg, https://cdn/2.mp4" in slides["preview"]
    preview = ig["publish_post"]("reel", "https://cdn/v.mp4", "Yangi ta'm! #yangilik", dry_run=True)
    assert preview == {"ok": True, "preview": "Publish a reel on Instagram @demo_brand: «Yangi ta'm! #yangilik» "
                                              "(21 characters, 1 hashtags). Media: https://cdn/v.mp4"}
    done = ig["publish_post"]("reel", "https://cdn/v.mp4", "Yangi ta'm! #yangilik")
    assert done["ok"] and done["demo"] and ig["post_stats"](days=1)["posts"][0]["id"] == done["id"]


def test_ad_limits_are_in_the_code_not_in_the_prompt(monkeypatch):
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")                                  # an Engine of an earlier test set it
    ads = tools("meta-ads")
    assert "above the company's limit of 50.00 USD" in ads["set_daily_budget"]("demo-c1", 80, dry_run=True)["error"]
    assert "every campaign must end" in ads["create_campaign"]("A", "p1", 10, "", link="https://t.me/x")["error"]
    far = (date.today() + timedelta(days=120)).isoformat()
    assert "more than 90 days" in ads["create_campaign"]("A", "p1", 10, far, link="https://t.me/x")["error"]
    assert "link" in ads["create_campaign"]("A", "p1", 10, SOON, link="")["error"]
    made = ads["create_campaign"]("Oktabr", "demo-post-4", 12, SOON, link="https://t.me/demo_bot")
    rows = {c["id"]: c for c in ads["campaign_stats"](7)["campaigns"]}
    assert made["status"] == "PAUSED" and rows[made["campaign_id"]]["status"] == "PAUSED" and rows[made["campaign_id"]]["spend"] == 0
    assert any("tired" in w for w in rows["demo-c3"]["warnings"]) and any("few clicks" in w for w in rows["demo-c3"]["warnings"])
    assert "already on" in ads["activate_campaign"]("demo-c1", dry_run=True)["error"]
    assert "not running" in ads["pause_campaign"]("demo-c2", dry_run=True)["error"]
    on = ads["create_campaign"]("Tez", "demo-post-4", 5, SOON, link="https://t.me/demo_bot", start=True)
    assert on["status"] == "ACTIVE" and "switched it on" in on["message"]           # asked to run it: one approval, on
    assert {c["id"]: c for c in ads["campaign_stats"](7)["campaigns"]}[on["campaign_id"]]["status"] == "ACTIVE"
    monkeypatch.setenv("ADS_MAX_DAILY_BUDGET", "10")                              # the company lowers its limit
    assert "above the company's limit of 10.00 USD" in ads["activate_campaign"](made["campaign_id"], dry_run=True)["error"]
    assert ads["ad_account"]()["limits"]["max_daily_budget"] == 10


# ------------------------------------------------------------------ approve the exact change, then it runs once

def test_a_change_waits_for_a_person_and_runs_once_approved(tmp_path):
    api, engine, told = company(tmp_path, [{"tool": "ads:set_daily_budget", "input": {"campaign_id": "demo-c1", "daily_budget": 12}},
                                            "Tasdiqqa yubordim."])
    owner = api.person(telegram_id=OWNER)
    turn = api.ask("main", "Kuzgi aksiya byudjetini 12 ga oshir", person=owner, agent="marketing.ads")
    assert turn.text == "Tasdiqqa yubordim."
    result = engine.llm.calls[-1]["messages"][-1]["content"][0]["content"]
    assert '"needs_approval"' in result and "do not call it again" in result
    (to, text), = told
    assert to == str(OWNER) and text.startswith("🟡 Tasdiq kerak #") and "10.00 USD dan 12.00 USD ga" in text   # the owner
    assert "the person you are working for" in result                              # asked: they confirm it themselves
    waiting, = engine.store.pending_approvals()
    assert waiting["action"] == "ads:set_daily_budget" and json.loads(waiting["payload"])["args"]["daily_budget"] == 12
    assert budget(engine)["daily_budget"] == 10                                    # nothing changed yet
    out = api.decide("main", owner, waiting["id"], True)
    assert out.startswith(f"#{waiting['id']} tasdiqlandi.\n✅ Bajarildi: «Kuzgi aksiya — trafik» endi kuniga 12.00 USD sarflaydi")
    assert budget(engine)["daily_budget"] == 12
    with pytest.raises(FrontError) as again:                                        # it runs once
        api.decide("main", owner, waiting["id"], True)
    assert again.value.code == "approval_missing"
    assert engine.store.query("SELECT status FROM approvals WHERE id=%s", (waiting["id"],)) == [{"status": "done"}]


def test_refused_rejected_or_stale_changes_never_run(tmp_path):
    api, engine, told = company(tmp_path, [
        {"tool": "ads:set_daily_budget", "input": {"campaign_id": "demo-c1", "daily_budget": 80}}, "Limitdan oshadi.",
        {"tool": "ads:pause_campaign", "input": {"campaign_id": "demo-c3"}}, "Yubordim.",
        {"tool": "ads:pause_campaign", "input": {"campaign_id": "demo-c3", "dry_run": False}}, "Yana yubordim."])
    owner = api.person(telegram_id=OWNER)
    api.ask("main", "80 qil", person=owner, agent="marketing.ads")
    assert "above the company's limit" in engine.llm.calls[-1]["messages"][-1]["content"][0]["content"]
    assert not engine.store.pending_approvals() and not told                        # refused by the tool: nobody is asked
    api.ask("main", "c3 ni to'xtat", person=owner, agent="marketing.ads")
    first, = engine.store.pending_approvals()
    assert api.decide("main", owner, first["id"], False) == f"#{first['id']} rad etildi."
    assert budget(engine, "demo-c3")["status"] == "ACTIVE"
    api.ask("main", "c3 ni to'xtat", person=owner, agent="marketing.ads")
    second, = engine.store.pending_approvals()
    engine.store.execute("UPDATE approvals SET ts = ts - %s WHERE id=%s", (4 * 86400, second["id"]))
    assert "72 soatdan eski" in api.decide("main", owner, second["id"], True)
    assert budget(engine, "demo-c3")["status"] == "ACTIVE"
    engine.agents["marketing.ads"]["authority"]["level"] = "auto"                    # an agent trusted to act alone
    assert engine._run_tool(engine.agents["marketing.ads"], "ads__pause_campaign", {"campaign_id": "demo-c3"}, 0)["status"] == "PAUSED"


def test_the_marketing_department_gets_instagram_and_ads_from_its_pack():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"] = {k: v for k, v in cfg["connectors"].items() if k not in ("social", "ads")}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert (plan.connectors["social"].connector, plan.connectors["social"].mode) == ("instagram", "mock")
    assert (plan.connectors["ads"].connector, plan.connectors["ads"].mode) == ("meta-ads", "mock")
    assert {"social:post_stats", "social:comments", "social:publish_post", "builtin:web_search"} <= set(plan.agents["marketing.smm"].tools)
    assert {"ads:create_campaign", "ads:activate_campaign"} <= set(plan.agents["marketing.ads"].tools)
    assert plan.agents["marketing.analytics"].schedules and "ADAMARI" not in json.dumps(plan.agents["marketing.smm"].role)


# ------------------------------------------------------------------ real mode: the official API, and no token in errors

class FakeMeta:
    """Answers like graph.facebook.com for the paths the connectors use; records every call."""

    def __init__(self, account_status=1, account_id="555"):
        self.calls, self.account_status, self.account_id = [], account_status, account_id
        self.adset_end, self.refuse = SOON + "T23:59:00+0500", set()
        self.ad_state = {"effective_status": "ACTIVE"}             # the ad as Meta has it, read right after it is on

    def _answer(self, method, url, params):
        path = url.split("/v25.0/", 1)[1]
        self.calls.append((method, path, params))
        if (method, path) in self.refuse:
            return 400, {"error": {"message": "Not allowed now"}}
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
        if method == "GET" and path == "1789" and "business_discovery" in params.get("fields", ""):
            return 400, {"error": {"message": f"Invalid OAuth token {params['access_token']}"}}
        table = {
            ("GET", "1789"): {"username": "brand", "followers_count": 1000, "media_count": 10},
            ("GET", "1789/media"): {"data": [{"id": "m1", "caption": "Salom", "media_type": "VIDEO", "media_product_type": "REELS",
                                              "timestamp": now, "permalink": "https://instagram.com/p/m1", "like_count": 5, "comments_count": 1}]},
            ("GET", "m1/insights"): {"data": [{"name": "reach", "values": [{"value": 500}]}, {"name": "shares", "total_value": {"value": 12}},
                                              {"name": "saved", "total_value": {"value": 9}}]},
            ("POST", "1789/media"): {"id": "container1"}, ("GET", "container1"): {"status_code": "FINISHED"},
            ("POST", "1789/media_publish"): {"id": "m2"}, ("GET", "m2"): {"permalink": "https://instagram.com/p/m2"},
            ("GET", "act_555"): {"name": "Acc", "currency": "USD", "timezone_name": "Asia/Tashkent", "account_status": self.account_status,
                                 "amount_spent": "12345"},
            ("GET", "search"): {"data": [{"key": "2215", "name": "Tashkent", "country_code": "UZ"}]},
            ("GET", "178000"): {"boost_eligibility_info": {"eligible_to_boost": True}},   # Meta lets this post be promoted
            ("POST", "act_555/campaigns"): {"id": "90001"}, ("POST", "act_555/adsets"): {"id": "90002"},
            ("POST", "act_555/adcreatives"): {"id": "90003"}, ("POST", "act_555/ads"): {"id": "90004"},
            ("GET", "90001"): {"id": "90001", "name": "Oktabr", "status": "PAUSED", "objective": "OUTCOME_TRAFFIC", "account_id": self.account_id},
            ("GET", "90001/adsets"): {"data": [{"id": "90002", "daily_budget": "1200",
                                                **({"end_time": self.adset_end} if self.adset_end else {})}]},
            ("GET", "90001/ads"): {"data": [{"id": "90004"}]},
            ("GET", "90004"): self.ad_state,
            ("POST", "90001"): {"success": True}, ("POST", "90002"): {"success": True}, ("POST", "90004"): {"success": True},
        }
        return 200, table[(method, path)]

    def get(self, url, params=None, timeout=None):
        code, body = self._answer("GET", url, dict(params or {}))
        return httpx.Response(code, json=body)

    def post(self, url, data=None, timeout=None):
        code, body = self._answer("POST", url, dict(data or {}))
        return httpx.Response(code, json=body)


@pytest.fixture()
def real(monkeypatch):
    fake = FakeMeta()
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(httpx, "post", fake.post)
    for k, v in {"META_SYSTEM_USER_TOKEN": "EAAsecret123", "META_IG_USER_ID": "1789", "META_AD_ACCOUNT_ID": "act_555",
                 "META_PAGE_ID": "111", "COMPANY_LANGUAGE": "en"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("META_API_VERSION", raising=False)
    return fake


def test_instagram_real_mode_reads_and_publishes_through_the_graph_api(real):
    ig = tools("instagram", "real")
    stats = ig["post_stats"](days=7)
    assert stats["posts"][0]["reach"] == 500 and stats["posts"][0]["shares"] == 12 and stats["posts"][0]["type"] == "reel"
    wrong = ig["competitor_posts"]("rival")
    assert "EAAsecret123" not in json.dumps(wrong) and "***" in wrong["error"]
    done = ig["publish_post"]("reel", "https://cdn.example.com/v.mp4", "Salom #yangilik")
    assert done["link"] == "https://instagram.com/p/m2"
    container = [p for m, path, p in real.calls if (m, path) == ("POST", "1789/media")][0]
    assert container["video_url"] == "https://cdn.example.com/v.mp4" and container["media_type"] == "REELS"
    assert container["caption"] == "Salom #yangilik"


def test_a_competitor_is_read_back_60_days_page_by_page(monkeypatch):
    """The owner, 2026-11-16: «boshida 60 kun ichidagisini»: `days` reads every post of those days, page by page through
    business discovery's cursor, and stops once a page reaches past them; without it the latest few, one page."""
    import re
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone.utc)

    def post(n, ago):
        return {"caption": f"post {n}", "media_type": "IMAGE", "media_product_type": "FEED", "like_count": 10,
                "comments_count": 1, "permalink": f"https://instagram.com/p/{n}/",
                "timestamp": (today - timedelta(days=ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")}
    pages = {"": ([post(1, 1), post(2, 20)], "C1"), "C1": ([post(3, 40), post(4, 58)], "C2"),
             "C2": ([post(5, 61), post(6, 80)], "C3"), "C3": ([post(7, 90)], "")}
    asked = []

    def get(url, params=None, timeout=None):
        found = re.search(r"media\.after\(([^)]*)\)", (params or {}).get("fields", ""))
        cursor = found.group(1) if found else ""
        asked.append(cursor)
        data, after = pages[cursor]
        return httpx.Response(200, json={"business_discovery": {
            "username": "rival", "followers_count": 5000, "media_count": 7,
            "media": {"data": data, **({"paging": {"cursors": {"after": after}}} if after else {})}}})
    monkeypatch.setattr(httpx, "get", get)
    for k, v in {"META_SYSTEM_USER_TOKEN": "EAAsecret123", "META_IG_USER_ID": "1789"}.items():
        monkeypatch.setenv(k, v)
    for k in ("META_BRANDS", "META_API_VERSION"):
        monkeypatch.delenv(k, raising=False)
    ig = tools("instagram", "real")
    got = ig["competitor_posts"]("rival", days=60)
    assert [p["caption"] for p in got["recent"]] == ["post 1", "post 2", "post 3", "post 4"] and got["days"] == 60
    assert asked == ["", "C1", "C2"]                                                    # stopped past the 60 days
    asked.clear()
    assert len(ig["competitor_posts"]("rival", limit=2)["recent"]) == 2 and asked == [""]     # the latest: one page


def test_a_competitor_is_read_through_another_brands_account_when_this_ones_is_not_linked(monkeypatch):
    """Business discovery reads public numbers: a brand whose own Instagram account the company's token does not reach
    yet (its page not linked) has its competitors read through another brand's account that it does."""
    calls, linked = [], {"2001": True}

    def get(url, params=None, timeout=None):
        path = url.split("/v25.0/", 1)[1]
        calls.append(path)
        if path == "1789" or not linked.get(path):
            return httpx.Response(400, json={"error": {"message": "(#10) Application does not have permission for this action",
                                                       "code": 10}})
        return httpx.Response(200, json={"business_discovery": {"username": "rival", "name": "Rival", "followers_count": 5000,
                                                                "media_count": 3, "media": {"data": []}}})
    monkeypatch.setattr(httpx, "get", get)
    brands = {"a": {"name": "Alfa", "ig_user_id": "1789", "ig_token": "IG_A"},
              "b": {"name": "Beta", "ig_user_id": "2001", "ig_token": "IG_B", "instagram": "beta_uz"}}
    for k, v in {"META_SYSTEM_USER_TOKEN": "EAAsecret123", "META_IG_USER_ID": "1789", "IG_A": "EAAbrandA",
                 "IG_B": "EAAbrandB", "META_BRANDS": json.dumps(brands)}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("META_API_VERSION", raising=False)
    ig = tools("instagram", "real")
    got = ig["competitor_posts"]("rival", brand="Alfa")
    assert got["followers"] == 5000 and "beta_uz" in got["read_through"] and calls == ["1789", "2001"]
    assert "EAA" not in json.dumps(got)
    assert "read_through" not in ig["competitor_posts"]("rival", brand="Beta")          # its own account reaches it
    linked["2001"] = False                                                              # no account reaches it: said so
    assert "cannot read other accounts" in ig["competitor_posts"]("rival", brand="Alfa")["error"]



def test_each_brands_ids_and_tokens_are_checked_working_and_its_own_never_showing_a_token(monkeypatch):
    """The Brands page's check (social:account_check): each token opens Meta and until when, the account id is the
    brand's own username, its page is linked to its own Instagram (not another brand's), its ad account is active and
    has its Instagram, its competitors are found; a token never comes back."""
    def get(url, params=None, timeout=None):
        path, token = url.split("/v25.0/", 1)[1], (params or {}).get("access_token")
        if path == "me":
            return httpx.Response(200, json={"id": "1", "name": "Company app"} if token != "EAAbroken"
                                  else {"error": {"message": "Error validating access token: Session has expired"}})
        if path == "debug_token":
            return httpx.Response(200, json={"data": {"expires_at": 0, "type": "SYSTEM_USER", "scopes": ["ads_read", "instagram_basic"]}})
        if path == "1789":
            fields = (params or {}).get("fields", "")
            if "business_discovery" in fields:
                if "nobody" in fields:
                    return httpx.Response(400, json={"error": {"message": "Invalid user id"}})
                return httpx.Response(200, json={"business_discovery": {"username": "rival"}})
            return httpx.Response(200, json={"id": "1789", "username": "alfa_official"})
        if path == "555":                                      # Beta's page: linked to Alfa's Instagram
            return httpx.Response(200, json={"id": "555", "name": "Alfa page", "instagram_business_account": {"id": "1789", "username": "alfa_official"}})
        if path == "444":
            return httpx.Response(200, json={"id": "444", "name": "Alfa page", "instagram_business_account": {"id": "1789", "username": "alfa_official"}})
        if path == "act_900":
            return httpx.Response(200, json={"name": "alfa ads", "account_status": 3, "currency": "USD"})
        if path == "act_900/instagram_accounts":
            return httpx.Response(200, json={"data": [{"id": "1789", "username": "alfa_official"}]})
        if path == "2001":
            return httpx.Response(200, json={"id": "2001", "username": "beta_uz"})
        return httpx.Response(400, json={"error": {"message": f"unknown {path}"}})
    monkeypatch.setattr(httpx, "get", get)
    brands = {"alfa": {"name": "Alfa", "instagram": "alfa_official", "ig_user_id": "1789", "page_id": "444",
                       "ad_account_id": "act_900", "ig_token": "IG_TOKEN_ALFA", "competitors": ["rival", "nobody"]},
              "beta": {"name": "Beta", "instagram": "beta_uz", "ig_user_id": "2001", "page_id": "555", "ads_token": "META_ADS_TOKEN"}}
    for k, v in {"META_SYSTEM_USER_TOKEN": "EAAmain123", "IG_TOKEN_ALFA": "EAAalfa456", "META_ADS_TOKEN": "EAAbroken",
                 "META_BRANDS": json.dumps(brands)}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("META_API_VERSION", raising=False)
    ig = tools("instagram", "real")
    got = ig["account_check"]()
    assert "EAA" not in json.dumps(got)                                                # never a token
    alfa = {c["id"]: c for c in got["brands"][0]["checks"]}
    assert alfa["ig_token"]["ok"] and alfa["ig_token"]["var"] == "IG_TOKEN_ALFA" and alfa["ig_token"]["expires"] == "never"
    assert alfa["ig_account"] == {"id": "ig_account", "ok": True, "username": "alfa_official"}
    assert alfa["page_ig"]["ok"] and alfa["page_ig"]["linked"] == "alfa_official"
    assert alfa["ad_account"]["ok"] is False and alfa["ad_account"]["status"] == "UNSETTLED"
    assert alfa["ad_account_ig"]["ok"] is True
    assert alfa["competitors"] == {"id": "competitors", "ok": False, "found": ["rival"], "missing": ["nobody"]}
    beta = {c["id"]: c for c in got["brands"][1]["checks"]}
    assert beta["page_ig"]["ok"] is False and beta["page_ig"]["linked"] == "alfa_official"   # another brand's page
    assert beta["ad_account_id"]["ok"] is False                                           # no ad account: no ads
    assert beta["ads_token"]["ok"] is False and "expired" in beta["ads_token"]["error"]
    assert got["brands"][1]["ready"] is False and "page_ig" in got["brands"][1]["missing"]
    assert [b["brand"] for b in ig["account_check"](brand="beta_uz")["brands"]] == ["Beta"]
    main = ig["account_check"](main_only=True)["brands"][0]["checks"][0]
    assert main["id"] == "main_token" and main["ok"] and main["kind"] == "SYSTEM_USER" and main["scopes"] == ["ads_read", "instagram_basic"]
    one = ig["account_check"](token="META_ADS_TOKEN")["brands"][0]["checks"][0]
    assert one["id"] == "token" and one["ok"] is False and "expired" in one["error"]          # the shared ads token, alone
    assert "error" in ig["account_check"](token="DATABASE_URL")                              # never another key
    demo = tools("instagram", "mock")["account_check"]()
    assert demo["demo"] is True and demo["brands"][0]["checks"][0] == {"id": "connector_real", "ok": False}

def test_instagram_publishes_a_carousel_of_pictures_and_a_video_as_one_post(real):
    ig = tools("instagram", "real")
    urls = ["https://cdn.example.com/1.jpg", "https://cdn.example.com/2.jpg", "https://cdn.example.com/3.mp4"]
    done = ig["publish_post"]("carousel", media_urls=urls, caption="Yangi to'plam #yangilik")
    assert done["ok"] and done["link"] == "https://instagram.com/p/m2"
    made = [p for m, path, p in real.calls if (m, path) == ("POST", "1789/media")]
    slides, carousel = made[:3], made[3]
    assert [s.get("is_carousel_item") for s in slides] == ["true", "true", "true"]
    assert (slides[0]["image_url"], slides[2]["video_url"], slides[2]["media_type"]) == (urls[0], urls[2], "VIDEO")
    assert "caption" not in slides[0]                                                    # the caption is the carousel's
    assert carousel["media_type"] == "CAROUSEL" and carousel["children"] == "container1,container1,container1"
    assert carousel["caption"] == "Yangi to'plam #yangilik"
    assert [path for m, path, _ in real.calls if m == "POST"][-1] == "1789/media_publish"


def test_ads_real_mode_creates_paused_campaigns_and_refuses_what_the_rules_forbid(real):
    ads = tools("meta-ads", "real")
    made = ads["create_campaign"]("Oktabr", "178000", 12, SOON, link="https://t.me/demo_bot", cities=["Toshkent"])
    assert made["status"] == "PAUSED" and made["campaign_id"] == "90001"
    posted = {path: p for m, path, p in real.calls if m == "POST"}
    assert posted["act_555/campaigns"]["status"] == "PAUSED" and posted["act_555/ads"]["status"] == "PAUSED"
    adset = posted["act_555/adsets"]
    assert adset["status"] == "PAUSED" and adset["daily_budget"] == 1200 and adset["end_time"] > 0
    assert json.loads(adset["targeting"])["geo_locations"] == {"cities": [{"key": "2215"}]}
    assert json.loads(posted["act_555/adcreatives"]["call_to_action"])["value"]["link"] == "https://t.me/demo_bot"
    assert ads["activate_campaign"]("90001", dry_run=True)["preview"].startswith("Switch ON «Oktabr» (90001): 12.00 USD a day")
    real.account_status = 3                                                         # the account has an unpaid balance
    assert "UNSETTLED" in ads["activate_campaign"]("90001", dry_run=True)["error"]
    assert "UNSETTLED" in ads["create_campaign"]("B", "178000", 5, SOON, link="https://t.me/x")["error"]
    real.account_status, real.account_id = 1, "999"                                 # a campaign of another ad account
    assert "not in this company's ad account" in ads["pause_campaign"]("90001")["error"]
    assert "campaign's number" in ads["set_daily_budget"]("../act_1", 5)["error"]


# ------------------------------------------------------------------ Higgsfield and the SMM agent

def test_higgsfield_real_mode_prices_waits_and_hands_back_the_links(monkeypatch):
    from test_contracts import FakeApi, _module
    soul = "higgsfield-ai/soul/v2/standard"
    fake = FakeApi("https://api.higgsfield.ai", {
        ("POST", f"/estimate/{soul}"): [{"credits": 2, "usd": 0.12}],
        ("POST", f"/{soul}"): [{"status": "queued", "request_id": "r1"}],
        ("GET", "/requests/r1/status"): [{"status": "in_progress"},
                                         {"status": "completed", "images": [{"url": "https://cdn.example/r1.png"}]}],
    })
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("HIGGSFIELD_KEY_ID", "kid")
    monkeypatch.setenv("HIGGSFIELD_KEY_SECRET", "very-secret")
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    hf = tools("higgsfield", "real")
    _module(hf)["POLL_SECONDS"] = 0
    preview = hf["generate_image"]("A glass of ayran on a wooden table, morning light", dry_run=True)
    assert "about $0.12" in preview["preview"] and soul in preview["preview"]
    assert [c["path"] for c in fake.calls] == [f"/estimate/{soul}"]                      # a preview makes nothing
    done = hf["generate_image"]("A glass of ayran on a wooden table, morning light")
    assert done["status"] == "completed" and done["url"] == "https://cdn.example/r1.png" and done["cost"] == 0.12
    submit = next(c for c in fake.calls if c["path"] == f"/{soul}")
    assert submit["headers"]["Authorization"] == "Key kid:very-secret" and submit["headers"].get("Idempotency-Key")
    assert submit["json"] == {"prompt": "A glass of ayran on a wooden table, morning light"}

    fake.routes[("POST", f"/estimate/{soul}")] = [{"credits": 90, "usd": 5.4}]               # above the $3 limit
    assert "HIGGSFIELD_MAX_USD" in hf["generate_image"]("expensive", dry_run=True)["error"]
    fake.routes[("POST", f"/estimate/{soul}")] = [{"usd": 0.12}]
    fake.routes[("POST", f"/{soul}")] = [{"status": "queued", "request_id": "r2"}]
    fake.routes[("GET", "/requests/r2/status")] = [{"status": "nsfw"}]
    assert "nothing was charged" in hf["generate_image"]("x")["error"]
    fake.routes[("POST", f"/{soul}")] = [(400, {"detail": "Maximum number of concurrent requests (2) has been reached"})]
    assert "try again in a minute" in hf["generate_image"]("x")["error"]
    fake.routes[("POST", f"/{soul}")] = [(401, {"detail": "bad key very-secret"})]
    refused = hf["generate_image"]("x")["error"]
    assert "did not accept the key" in refused and "very-secret" not in refused

    assert "HIGGSFIELD_VIDEO_MODEL" in hf["generate_video"]("a reel", dry_run=True)["error"]   # video needs its model first
    monkeypatch.setenv("HIGGSFIELD_VIDEO_MODEL", "kling/v3/image-to-video")
    monkeypatch.setenv("HIGGSFIELD_VIDEO_BODY", '{"prompt": "{prompt}", "image_url": "{start_image_url}", "duration": "{seconds}"}')
    monkeypatch.setenv("HIGGSFIELD_WAIT_VIDEO", "0")
    fake.routes.update({("POST", "/estimate/kling/v3/image-to-video"): [{"usd": 0.9}],
                        ("POST", "/kling/v3/image-to-video"): [{"status": "queued", "request_id": "v1"}],
                        ("GET", "/requests/v1/status"): [{"status": "in_progress"},
                                                         {"status": "completed", "video": {"url": "https://cdn.example/v1.mp4"}}]})
    running = hf["generate_video"]("the glass turns slowly", seconds=5, start_image_url="https://cdn.example/r1.png")
    assert running["status"] == "in_progress" and running["request_id"] == "v1"
    sent = next(c for c in fake.calls if c["path"] == "/kling/v3/image-to-video")["json"]
    assert sent == {"prompt": "the glass turns slowly", "image_url": "https://cdn.example/r1.png", "duration": 5}
    assert hf["generation_status"]("v1")["url"] == "https://cdn.example/v1.mp4"


def test_the_smm_agent_makes_the_visuals_and_an_smm_employee_reaches_only_it(tmp_path):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"].update({"social": {"use": "instagram", "mode": "mock"}, "creative": {"use": "higgsfield", "mode": "mock"}})
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True},
                     {"name": "Malika", "telegram_id": 77, "role": "SMM", "can_ask": ["marketing.smm"]}]
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert "creative:generate_video" in plan.agents["marketing.smm"].tools
    assert "marketing.creative" not in plan.agents                       # folded into SMM, which makes them itself
    engine = Engine(json.loads(json.dumps(client_org(plan), default=str)), ScriptedLLM([]), Store(), packages_path=[],
                    notifier=lambda to, text: None)
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))

    engine.llm = ScriptedLLM([{"tool": "delegate", "input": {"to": "marketing.smm", "task": "Juma uchun post va rasm"}},
                              {"tool": "creative:generate_image", "input": {"prompt": "Burger on a dark plate, steam"}},
                              "Juma — burger kuni! 🍔", "Juma — burger kuni! 🍔"])
    turn = engine.run("marketing.head", "Juma uchun post tayyorla")             # the CMO hands the post to SMM
    assert turn.text == "Juma — burger kuni! 🍔" and engine.store.pending_approvals() == []   # no approval to make it
    assert [m["path"].endswith("demo-image.png") for m in engine.take_media()] == [True]   # the picture goes with it
    engine.llm = ScriptedLLM([{"tool": "social:publish_post", "input": {"kind": "photo", "media_url": "https://cdn.example/a.png",
                                                                       "caption": "Juma — burger kuni!"}}, "Tasdiqqa yubordim."])
    engine.run("marketing.smm", "joyla")                                         # publishing still asks a person
    waiting = engine.store.pending_approvals()
    assert len(waiting) == 1 and json.loads(waiting[0]["payload"])["tool"] == "social:publish_post"

    malika = api.person(telegram_id=77)
    engine.llm = ScriptedLLM(["Salom!"] * 3)
    assert api.ask("main", "salom", person=malika).agent == "marketing.smm"      # her agent answers her
    for other in ("marketing.head", "marketing.ads", "marketing", "moliya.head"):
        with pytest.raises(FrontError):
            api.ask("main", "x", person=malika, agent=other)
    engine.store.remember("marketing.head", "marketing", "CMO: reklama byudjeti 50 mln, raqobatchi narxi")
    engine.store.remember("marketing.smm", "marketing", "SMM: juma kuni reels yaxshi ishladi")
    engine.llm = ScriptedLLM([{"tool": "recall", "input": {"query": ""}}, "ok"])
    api.ask("main", "eslatmalarni ko'r", person=malika)
    seen = [b["content"] for m in engine.llm.calls[-1]["messages"] if m["role"] == "user" and isinstance(m["content"], list)
            for b in m["content"] if b.get("type") == "tool_result"][0]
    assert "juma kuni reels" in seen and "reklama byudjeti" not in seen          # the CMO's notes stay the CMO's
    with pytest.raises(FrontError):
        api.decide("main", malika, waiting[0]["id"], True)                       # spending is approved by others
    done = api.decide("main", api.person(telegram_id=OWNER), waiting[0]["id"], True)
    assert "#" in done


def test_a_post_arrives_as_one_message_the_file_with_its_caption(tmp_path, monkeypatch):
    from agentco.runtime import telegram as tg
    api, engine, told = company(tmp_path, [])
    gw = tg.TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    sent, uploads = [], []

    def call(method, **p):
        sent.append((method, p))
        if method == "sendVideo" and str(p.get("video", "")).endswith("too-big.mp4"):
            raise tg.TelegramError(method, "Bad Request: failed to get HTTP URL content", 400)
        return {"message_id": len(sent)}
    gw.me, gw.call = {"username": "demo_bot"}, call
    made = {"generate_image": {"ok": True, "status": "completed", "url": "https://cdn.example/a.png",
                               "urls": ["https://cdn.example/a.png", "https://cdn.example/b.png"], "cost": 0.1, "unit": "USD"},
            "generate_video": {"ok": True, "status": "completed", "url": "https://cdn.example/too-big.mp4", "seconds": 5,
                               "cost": 0.9, "unit": "USD"}}
    for name, result in made.items():                                          # a connected Higgsfield, faked
        engine.connector_tools.setdefault("creative", {})[name] = \
            (lambda r: lambda **kw: {"ok": True, "preview": "Higgsfield", "cost": r["cost"]} if kw.get("dry_run") else r)(result)
    monkeypatch.setattr(tg, "fetch_media", lambda url, limit: f"bytes of {url}".encode())
    monkeypatch.setattr(tg, "tg_upload", lambda token, method, fields, files: uploads.append((method, fields, files)))
    dm = lambda text: gw.handle_updates([{"update_id": len(sent) + len(uploads) + 1, "message": {  # noqa: E731
        "message_id": 9, "chat": {"id": OWNER, "type": "private"}, "from": {"id": OWNER}, "text": text}}], wait=True)

    engine.llm = ScriptedLLM([{"tool": "delegate", "input": {"to": "marketing.smm", "task": "Juma uchun burger posti"}},
                              {"tool": "creative:generate_image", "input": {"prompt": "Burger, steam"}},
                              "Juma — burger kuni! 🍔 #burger", "Juma — burger kuni! 🍔 #burger"])
    dm("/marketing Juma uchun burger posti tayyorla")
    method, fields, files = uploads[-1]                                        # the files, full quality, as one album
    assert method == "sendMediaGroup" and [x["type"] for x in fields["media"]] == ["document", "document"]
    assert "burger kuni" in fields["media"][0]["caption"] and "caption" not in fields["media"][1]
    assert files["f0"] == ("a.png", b"bytes of https://cdn.example/a.png")
    assert [p["text"] for m, p in sent if m == "sendMessage"] == []            # no separate text: one message; while it
    assert "sendMessageDraft" in [m for m, _ in sent]                            # worked, the live draft (no ⏳ to remove)
    assert engine.store.pending_approvals() == [] and engine.store.spent_today() >= 0.1   # no approval; cost counted

    engine.llm = ScriptedLLM([{"tool": "creative:generate_video", "input": {"prompt": "Burger turns", "seconds": 5}}, "Video 🎬"])
    dm("/agent marketing.smm reels yasa")
    assert ("sendVideo", "https://cdn.example/too-big.mp4") in [(m, p.get("video")) for m, p in sent]
    method, fields, files = uploads[-1]                                        # Telegram could not fetch it: uploaded
    assert method == "sendVideo" and files["video"][0] == "too-big.mp4" and fields["caption"].startswith("Video")

    engine.connector_tools["creative"] = tools("higgsfield")                  # demo mode: the placeholder picture
    engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "x"}}, "x" * 1200])
    dm("/agent marketing.smm rasm")
    method, fields, files = uploads[-1]
    assert method == "sendDocument" and files["document"][0] == "demo-image.png" and files["document"][1].startswith(b"\x89PNG")
    assert "caption" not in fields and sent[-1][0] == "sendMessage"            # a long answer: text first, then the file

    engine.connector_tools.setdefault("social", {})                            # what does wait for a person is listed
    engine.llm = ScriptedLLM([{"tool": "social:publish_post", "input": {"kind": "photo", "media_url": "https://cdn.example/a.png",
                                                                       "caption": "x"}}, "Tasdiqqa yubordim."])
    engine.run("marketing.smm", "joyla")
    dm("/approve N")
    waiting = engine.store.pending_approvals()[0]["id"]
    assert f"/approve {waiting}" in [p for m, p in sent if m == "sendMessage"][-1]["text"]


def test_a_generation_the_budget_cannot_cover_is_refused(tmp_path):
    api, engine, _ = company(tmp_path, [])
    engine.connector_tools.setdefault("creative", {})["generate_image"] = \
        lambda **kw: {"ok": True, "preview": "x", "cost": 2.5} if kw.get("dry_run") else {"ok": True, "status": "completed",
                                                                                         "url": "https://cdn.example/x.png", "cost": 2.5}
    engine.budget = 1.0
    engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "x"}}, "Bo'lmadi."])
    engine.run("marketing.smm", "rasm yasa")
    seen = [b["content"] for m in engine.llm.calls[-1]["messages"] if m["role"] == "user" and isinstance(m["content"], list)
            for b in m["content"] if b.get("type") == "tool_result"][0]
    assert "today's budget" in seen and engine.take_media() == []


def test_a_finished_generation_comes_back_with_the_answer(tmp_path):
    api, engine, _ = company(tmp_path, [])
    engine.connector_tools.setdefault("creative", {})["generation_status"] = lambda request_id: {
        "request_id": request_id, "status": "completed", "url": "https://cdn.example/v1.mp4",
        "urls": ["https://cdn.example/v1.mp4"]}
    engine.llm = ScriptedLLM([{"tool": "creative:generation_status", "input": {"request_id": "v1"}}, "Video tayyor."])
    turn = api.ask("main", "video tayyormi?", person=api.person(telegram_id=OWNER), agent="marketing.smm")
    assert turn.text == "Video tayyor." and engine.take_media() == [{"kind": "video", "url": "https://cdn.example/v1.mp4"}]
    assert engine.take_media() == []                                           # taken once


def test_ads_continue_a_campaign_without_an_end_date_and_start_one_asked_to_run(real):
    """The owner, 2026-11-14: a paused campaign made in Ads Manager (no end date) is continued with the end date the
    person gave, set with the switch-on; «shunga target yoqib ber» makes the ad and runs it on one approval."""
    ads = tools("meta-ads", "real")
    real.adset_end = None                                                           # made in Ads Manager: no end
    assert "ask the person until when" in ads["activate_campaign"]("90001", dry_run=True)["error"]
    far = (date.today() + timedelta(days=120)).isoformat()
    assert "more than 90 days" in ads["activate_campaign"]("90001", end_date=far, dry_run=True)["error"]
    preview = ads["activate_campaign"]("90001", end_date=SOON, dry_run=True)["preview"]
    assert preview.startswith(f"Switch ON «Oktabr» (90001): 12.00 USD a day until {SOON}")
    assert preview.endswith(f"Its end date is set to {SOON}.")
    assert not [c for c in real.calls if c[0] == "POST"]                             # a dry run changes nothing
    done = ads["activate_campaign"]("90001", end_date=SOON)
    assert done["status"] == "ACTIVE" and SOON in done["message"]
    posts = [(path, p) for m, path, p in real.calls if m == "POST"]
    assert posts[0][0] == "90002" and int(posts[0][1]["end_time"]) > 0             # the end first, then on
    assert [path for path, p in posts if p.get("status") == "ACTIVE"] == ["90001", "90002", "90004"]

    real.calls.clear()
    asked = ads["create_campaign"]("Noyabr", "178000", 12, SOON, link="https://t.me/demo_bot", start=True, dry_run=True)
    assert asked["preview"].startswith("Create and switch ON a campaign «Noyabr»")
    assert asked["preview"].endswith("it starts spending at once.")
    made = ads["create_campaign"]("Noyabr", "178000", 12, SOON, link="https://t.me/demo_bot", start=True)
    assert made["status"] == "ACTIVE" and "switched it on" in made["message"]
    posted = [(path, p.get("status")) for m, path, p in real.calls if m == "POST"]
    assert [x for x in posted if x[0].startswith("act_555/") and x[1]] ==         [("act_555/campaigns", "PAUSED"), ("act_555/adsets", "PAUSED"), ("act_555/ads", "PAUSED")]   # made whole, paused
    assert posted[-3:] == [("90001", "ACTIVE"), ("90002", "ACTIVE"), ("90004", "ACTIVE")]           # then on

    real.calls.clear()                                                              # on, but Meta keeps the ad off
    real.ad_state = {"effective_status": "WITH_ISSUES", "issues_info": [{"level": "AD", "error_code": 2875006,
                     "error_summary": "Media too narrow", "error_type": "HARD_ERROR",
                     "error_message": "Your ad will not run on Instagram: a media file narrower than 500 pixels."}]}
    off = ads["create_campaign"]("Noyabr", "178000", 12, SOON, link="https://t.me/demo_bot", start=True)
    assert off["status"] == "NOT_SHOWN" and "switched it on" in off["message"]
    assert "Meta does not show 1 of its 1 ad(s)" in off["message"] and "narrower than 500 pixels" in off["message"]
    assert off["not_shown"] == [{"ad": "90004", "status": "WITH_ISSUES",
                                 "why": ["Your ad will not run on Instagram: a media file narrower than 500 pixels."]}]
    real.ad_state = {"effective_status": "ACTIVE"}

    real.calls.clear()
    real.refuse = {("POST", "90002")}                                               # Meta refuses switching the set on
    half = ads["create_campaign"]("Noyabr", "178000", 12, SOON, link="https://t.me/demo_bot", start=True)
    assert half["status"] == "PAUSED" and "stays paused" in half["start_error"]
    assert ("90001", "PAUSED") in [(path, p.get("status")) for m, path, p in real.calls if m == "POST"]   # never half on
