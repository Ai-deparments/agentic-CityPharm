"""What each brand lacks to launch ads and to post (Marketing → Connections → Readiness; docs/marketing.md → Readiness):
the settings always, then what Meta says with the real system — read only, never a key on the page — through
`ads:readiness` and `social:publish_readiness`, run by `agentco read` in a process of its own, which refuses any tool
that changes something."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from agentco import cli, contracts
from agentco.runtime.connectors import load_python_tools
from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
SOON = (datetime.now() + timedelta(days=20)).date().isoformat()   # an end date within the 90 days
BRANDS = {"alfa": {"name": "Alfa", "instagram": "@alfa_official", "ig_user_id": "1789", "page_id": "111",
                   "ad_account_id": "act_555", "ads_token": "ADS_ALFA", "ig_token": "IG_ALFA"},
          "beta": {"name": "Beta", "instagram": "@beta_uz", "ig_user_id": "2789", "page_id": "222",
                   "ad_account_id": "act_666", "ig_token": "IG_BETA"}}


def tools(connector, mode):
    return load_python_tools(connector, "tools.py", mode, MARKET)


class Meta:
    """graph.facebook.com / graph.instagram.com for two brands: Alfa ready, Beta's ad account owing, unpaid, in so'm,
    its page linked to another Instagram account."""

    def __init__(self, monkeypatch):
        self.calls = []
        monkeypatch.setattr(httpx, "get", self.get)
        monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(400, json={"error": {"message": "no writes"}}))

    def get(self, url, params=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(params or {})
        self.calls.append((url.split("/v25.0/")[0], path))
        token, fields = p.get("access_token", ""), p.get("fields", "")
        table = {
            "me/permissions": {"data": [{"permission": x, "status": "granted"} for x in
                                        ({"EAAnone": [], "EAAnoig": ["ads_management", "ads_read"]}.get(
                                            token, ["ads_management", "ads_read", "instagram_basic", "instagram_content_publish"]))]},
            "act_555": {"name": "Alfa ads", "account_status": 1, "currency": "USD",
                        "funding_source_details": {"type": 1, "display_string": "Visa *1234"}},
            "act_666": {"name": "Beta ads", "account_status": 3, "currency": "UZS"},
            "111": {"name": "Alfa page", "instagram_business_account": {"id": "1789", "username": "alfa_official"}},
            "222": {"name": "Beta page", "instagram_business_account": {"id": "9999", "username": "someone_else"}},
            "act_555/instagram_accounts": {"data": [{"id": "1789", "username": "alfa_official"}]},
            "act_666/instagram_accounts": {"data": []},
            "1789": {"username": "alfa_official"}, "2789": {"username": "beta_uz"},
            "1789/content_publishing_limit": {"data": [{"quota_usage": 3, "config": {"quota_total": 100}}]},
            "2789/content_publishing_limit": {"data": [{"quota_usage": 100, "config": {"quota_total": 100}}]},
        }
        if path == "act_666" and "funding_source_details" in fields:
            return httpx.Response(400, json={"error": {"message": "(#100) Tried accessing nonexisting field (funding_source_details)"}})
        body = table.get(path)
        if token == "EAAnoig" and path == "111":                  # without instagram_basic Meta hides the account
            body = {"name": "Alfa page"}
        if token == "EAAnoig" and path.endswith("/instagram_accounts"):
            body = {"data": []}
        return httpx.Response(200 if body is not None else 404, json=body if body is not None else {"error": {"message": f"no {path}"}})


def checks(brand):
    return {c["id"]: c["ok"] for c in brand["checks"]}


def test_in_demo_mode_only_the_settings_are_checked_and_said_so(monkeypatch):
    for k in ("META_BRANDS", "META_AD_ACCOUNT_ID", "META_PAGE_ID", "META_IG_USER_ID", "META_SYSTEM_USER_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    out = tools("meta-ads", "mock")["readiness"]()
    assert out["demo"] is True and contracts.problems(contracts.tool("ads", "readiness").returns, out) == []
    one = out["brands"][0]
    assert one["ready"] is False and {"connector_real", "ad_account_id", "page_id", "ig_user_id", "token"} <= set(one["missing"])
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "IGAAinstagram-login")                       # an Instagram token cannot run ads
    alfa = tools("meta-ads", "mock")["readiness"](brand="alfa")["brands"]
    assert [b["brand"] for b in alfa] == ["Alfa"] and checks(alfa[0])["token_kind"] is False
    posts = tools("instagram", "mock")["publish_readiness"]()
    assert posts["demo"] and "carousel" in posts["kinds"]["can"] and posts["kinds"]["cannot"] == []
    assert contracts.problems(contracts.tool("social", "publish_readiness").returns, posts) == []


def test_with_the_real_system_each_brand_is_told_what_it_lacks_to_launch_ads(monkeypatch):
    meta = Meta(monkeypatch)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")                  # Beta has no ads_token: the company's
    monkeypatch.setenv("META_LEADFORM_PRIVACY_URL", "")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    out = tools("meta-ads", "real")["readiness"]()
    assert contracts.problems(contracts.tool("ads", "readiness").returns, out) == []
    alfa, beta = out["brands"]
    assert alfa["ready"] is True and alfa["missing"] == [] and alfa["ad_account"]["currency"] == "USD"
    assert checks(alfa)["lead_form"] is False                                    # optional: no privacy page yet
    assert {g for g, v in alfa["goals"].items() if v["ok"]} == {"messages", "profile_visits", "engagement", "link_clicks",
                                                                "reach", "video_views"}
    assert alfa["goals"]["lead_form"] == {"ok": False, "why": ["lead_form"]}       # every kind but a lead form
    assert beta["ready"] is False
    assert beta["missing"] == ["account_active", "daily_limit", "page_ig", "ad_account_ig"]
    assert all(not v["ok"] and v["why"][:4] == beta["missing"] for v in beta["goals"].values())   # none, and why
    assert checks(beta)["payment"] is None                                       # Meta would not say: unknown, not "no"
    limit = next(c for c in beta["checks"] if c["id"] == "daily_limit")
    assert (limit["cap"], limit["currency"]) == (50.0, "UZS")                    # 50 so'm a day stops every campaign
    assert next(c for c in beta["checks"] if c["id"] == "account_active")["status"] == "UNSETTLED"
    assert "EAAalfa" not in json.dumps(out) and "EAAcompany" not in json.dumps(out)
    assert all(path != "act_555/campaigns" for _, path in meta.calls)            # it only read


def test_a_token_of_an_app_in_development_mode_is_not_ready_and_the_ad_is_stopped_before_the_approval(monkeypatch):
    """A client, 2026-11-25: the campaign and its ad set passed the test, the owner approved, then Meta refused the ad
    itself: «Публикация оформления рекламы была создана приложением в режиме разработки. Приложение должно быть
    общедоступно» — the token's app was not Live. Meta says so to a creative's validate_only too: now asked first."""
    meta = Meta(monkeypatch)
    plain, posts = meta.get, []
    refusal = ("Публикация оформления рекламы была создана приложением в режиме разработки. Приложение должно быть "
               "общедоступно для создания данной рекламы.")

    def get(url, params=None, timeout=None):
        path = url.split("/v25.0/", 1)[1]
        if path == "1789/media":
            return httpx.Response(200, json={"data": [{"id": "1789001", "permalink": "https://www.instagram.com/reel/CtEsT0aBcDe/"}]})
        if path == "1789001":
            return httpx.Response(200, json={"media_type": "VIDEO", "media_product_type": "REELS",
                                             "permalink": "https://www.instagram.com/reel/CtEsT0aBcDe/"})
        return plain(url, params, timeout)

    def post(url, data=None, timeout=None):
        path = url.split("/v25.0/", 1)[1]
        posts.append(path)
        if path.endswith("/adcreatives"):
            return httpx.Response(400, json={"error": {"message": refusal, "code": 100, "error_subcode": 1885183}})
        return httpx.Response(200, json={"success": True})
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    fns = tools("meta-ads", "real")
    alfa = fns["readiness"](brand="alfa")["brands"][0]
    live = next(c for c in alfa["checks"] if c["id"] == "app_live")
    assert live["ok"] is False and "development mode" in live["fix"] and alfa["ready"] is False
    assert alfa["missing"] == ["app_live"] and all("app_live" in v["why"] for v in alfa["goals"].values())
    out = fns["launch_check"](brand="Alfa", goal="messages", post_id="https://www.instagram.com/reel/CtEsT0aBcDe/", daily_budget=1)
    assert out["can"] is False and {"app_live", "creative_check"} <= set(out["missing"])
    assert "make the app Live" in next(c for c in out["checks"] if c["id"] == "creative_check")["fix"]
    assert not [p for p in posts if not p.endswith(("/campaigns", "/adcreatives"))]   # nothing but checks was asked


def test_a_business_that_has_not_accepted_the_non_discrimination_policy_is_not_ready(monkeypatch):
    """A client's account, 2026-11-28: every check passed, the campaign, the ad set and the creative were made, and Meta refused
    the ad itself: «Certification Required — A business admin must review and accept our non-discrimination policy
    before you can run ads». Meta says it to an ad's validate_only too, when the ad has an ad set: now asked first."""
    meta = Meta(monkeypatch)
    plain, posts, accepted = meta.get, [], [False]
    refusal = ("Invalid parameter — Certification Required — A business admin must review and accept our "
               "non-discrimination policy before you can run ads.")

    def get(url, params=None, timeout=None):
        path = url.split("/v25.0/", 1)[1]
        if path == "1789/media":
            return httpx.Response(200, json={"data": [{"id": "1789001"}]})
        if path == "act_555/campaigns":
            return httpx.Response(200, json={"data": [{"id": "c7", "objective": "OUTCOME_AWARENESS"}]})
        return plain(url, params, timeout)

    def post(url, data=None, timeout=None):
        path = url.split("/v25.0/", 1)[1]
        posts.append((path, dict(data or {})))
        assert "validate_only" in data["execution_options"]                     # a test: nothing is ever made
        if path.endswith("/ads") and not accepted[0]:
            return httpx.Response(400, json={"error": {"message": refusal, "code": 100, "error_subcode": 2859024}})
        return httpx.Response(200, json={"success": True})
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    fns = tools("meta-ads", "real")
    alfa = fns["readiness"](brand="alfa")["brands"][0]
    policy = next(c for c in alfa["checks"] if c["id"] == "policy")
    assert policy["ok"] is False and "System users" in policy["fix"] and alfa["ready"] is False
    assert alfa["missing"] == ["policy"] and all("policy" in v["why"] for v in alfa["goals"].values())
    sent = next(d for p, d in posts if p.endswith("/ads"))
    adset = json.loads(sent["adset_spec"])
    assert (adset["campaign_id"], adset["status"], sent["status"]) == ("c7", "PAUSED", "PAUSED")
    assert json.loads(sent["creative"])["source_instagram_media_id"] == "1789001"
    accepted[0] = True                                                           # the admin accepted it
    alfa = fns["readiness"](brand="alfa")["brands"][0]
    assert checks(alfa)["policy"] is True and alfa["ready"] is True and alfa["missing"] == []


def test_a_token_that_only_reads_the_ad_account_is_not_ready_to_launch(monkeypatch):
    """A client, 2026-11-24: the new ad account read fine and passed every check, yet Meta refused every new ad («a
    role "Рекламодатель" or more»): the system user was not among the account's assigned users. Readiness now asks."""
    roles = {"act_555": [{"id": "su1", "tasks": ["DRAFT", "ANALYZE", "ADVERTISE", "MANAGE"]}],
             "act_666": [{"id": "su1", "tasks": ["ANALYZE"]}, {"id": "owner1", "tasks": ["MANAGE"]}]}
    meta = Meta(monkeypatch)
    plain = meta.get

    def get(url, params=None, timeout=None):
        path = url.split("/v25.0/", 1)[1]
        fields = dict(params or {}).get("fields", "")
        if path == "me" and fields == "id":
            meta.calls.append((url.split("/v25.0/")[0], path))
            return httpx.Response(200, json={"id": "su1"})
        if path in roles and fields == "business{id}":
            return httpx.Response(200, json={"id": path, "business": {"id": "b1"}})
        if path.endswith("/assigned_users"):
            assert dict(params)["business"] == "b1"
            return httpx.Response(200, json={"data": roles[path.split("/")[0]]})
        return plain(url, params, timeout)
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    alfa, beta = tools("meta-ads", "real")["readiness"]()["brands"]
    assert checks(alfa)["account_role"] is True and alfa["ready"] is True
    role = next(c for c in beta["checks"] if c["id"] == "account_role")
    assert role["ok"] is False and role["tasks"] == ["ANALYZE"]                  # it reads, it cannot make ads
    assert "account_role" in beta["missing"] and all("account_role" in v["why"] for v in beta["goals"].values())
    roles["act_555"] = [{"id": "owner1", "tasks": ["MANAGE"]}]                      # not assigned at all
    alfa = tools("meta-ads", "real")["readiness"](brand="alfa")["brands"][0]
    assert checks(alfa)["account_role"] is False and alfa["ready"] is False and alfa["missing"] == ["account_role"]
    monkeypatch.setattr(httpx, "get", plain)                                     # Meta will not say: unknown, not "no"
    alfa = tools("meta-ads", "real")["readiness"](brand="alfa")["brands"][0]
    assert checks(alfa)["account_role"] is None and alfa["ready"] is True


def test_a_token_without_its_role_on_the_page_is_not_ready_to_advertise_post_or_answer(monkeypatch):
    """A permission granted to the token is not a role on the brand's Facebook page: its user (the business's system
    user) must be given one there too — Ads to make ads in the page's name, Content to post, Messages to answer Direct
    (the owner, 2026-12-03: «yetarli role berilmagan»ni ham tekshirsin). Read from Meta's list of the user's pages;
    unknown, never "no", when Meta will not say."""
    pages = {"EAAalfa": [{"id": "111", "name": "Alfa page", "tasks": ["ANALYZE", "ADVERTISE"]}],
             "EAAcompany": [{"id": "222", "name": "Beta page", "tasks": ["ANALYZE"]}],
             "EAAalfa-page": [{"id": "111", "name": "Alfa page", "tasks": ["ANALYZE"]}]}
    meta = Meta(monkeypatch)
    plain = meta.get

    def get(url, params=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(params or {})
        if path == "me/accounts":
            meta.calls.append((url.split("/v25.0/")[0], path))
            return httpx.Response(200, json={"data": pages.get(p.get("access_token", ""), [])})
        return plain(url, params, timeout)
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.setenv("IG_ALFA", "EAAalfa-page")
    monkeypatch.setenv("IG_BETA", "IGAAbeta")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    alfa, beta = tools("meta-ads", "real")["readiness"]()["brands"]
    assert checks(alfa)["page_role"] is True and alfa["ready"] is True                # Ads on its page: ready
    role = next(c for c in beta["checks"] if c["id"] == "page_role")
    assert role["ok"] is False and role["tasks"] == ["ANALYZE"] and "page_role" in beta["missing"]
    assert all("page_role" in v["why"] for v in beta["goals"].values())             # no kind of campaign runs
    posts = tools("instagram", "real")["publish_readiness"]()["brands"]
    line = next(c for c in posts[0]["checks"] if c["id"] == "page_role")
    assert line["ok"] is False and line["tasks"] == ["ANALYZE"] and line["need"] == "CREATE_CONTENT / MANAGE"
    assert posts[0]["ready"] is False and "page_role" in posts[0]["missing"]       # it reads, it cannot post
    assert not any(c["id"] == "page_role" for c in posts[1]["checks"])             # an Instagram-login token: none
    pages["EAAalfa-page"] = [{"id": "111", "name": "Alfa page", "tasks": ["CREATE_CONTENT", "ANALYZE"]}]
    assert tools("instagram", "real")["publish_readiness"](brand="alfa")["brands"][0]["ready"] is True
    pages["EAAalfa-page"] = [{"id": "333", "name": "Another page", "tasks": ["MANAGE"]}]   # no role on Alfa's page at all
    alfa_posts = tools("instagram", "real")["publish_readiness"](brand="alfa")["brands"][0]
    assert checks(alfa_posts)["page_role"] is False and alfa_posts["missing"] == ["page_role"]
    monkeypatch.setattr(httpx, "get", plain)                                     # Meta will not say: unknown, not "no"
    alfa, _ = tools("meta-ads", "real")["readiness"]()["brands"]
    assert checks(alfa)["page_role"] is None and alfa["ready"] is True
    unknown = next(c for c in alfa["checks"] if c["id"] == "page_role")
    assert unknown["needs"] == "pages_show_list"


def test_a_brand_whose_page_is_linked_to_its_instagram_shows_its_ads_there_without_it_in_the_ad_account(monkeypatch):
    """Meta runs a brand's ads on its Instagram through the page linked to it (brands are usually set up so: the ad
    account's own list is empty): that is enough, never a missing step."""
    meta = Meta(monkeypatch)
    plain = meta.get

    def get(url, params=None, timeout=None):
        if url.endswith("act_555/instagram_accounts"):
            return httpx.Response(200, json={"data": []})
        return plain(url, params, timeout)
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    alfa, beta = tools("meta-ads", "real")["readiness"]()["brands"]
    line = next(c for c in alfa["checks"] if c["id"] == "ad_account_ig")
    assert line == {"id": "ad_account_ig", "ok": True, "via": "page"} and "ad_account_ig" not in alfa["missing"]
    assert next(c for c in beta["checks"] if c["id"] == "ad_account_ig")["ok"] is False   # its page is another's: neither


def test_an_ad_account_typed_for_two_brands_is_said_for_both(monkeypatch):
    """Mira given Luma's ad account ID by mistake: each brand is told the other has it too (its spend and results
    would be counted under both)."""
    Meta(monkeypatch)
    two = {**BRANDS, "gamma": {**BRANDS["alfa"], "name": "Gamma", "page_id": "222", "ig_user_id": "2789"}}
    monkeypatch.setenv("META_BRANDS", json.dumps(two))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    out = {b["brand"]: b for b in tools("meta-ads", "real")["readiness"]()["brands"]}
    assert next(c for c in out["Alfa"]["checks"] if c["id"] == "account_own") == {"id": "account_own", "ok": False, "also": "Gamma"}
    assert "account_own" in out["Gamma"]["missing"] and checks(out["Beta"])["account_own"] is True
    got = {b["brand"]: b for b in tools("instagram", "real")["account_check"]()["brands"]}
    assert {c["id"]: c for c in got["Gamma"]["checks"]}["ad_account_own"] == {"id": "ad_account_own", "ok": False, "also": "Alfa"}


def test_a_page_typed_for_two_brands_stays_with_the_one_its_instagram_is_and_the_other_is_told(monkeypatch):
    """aster given Mira's page: Mira's page is linked to Mira's Instagram, so Mira is ready; only aster, whose
    Instagram the page is not, is told to give its own page."""
    Meta(monkeypatch)
    two = {**BRANDS, "gamma": {**BRANDS["beta"], "name": "Gamma", "page_id": "111", "ad_account_id": "777"}}   # Alfa's page
    monkeypatch.setenv("META_BRANDS", json.dumps(two))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    out = {b["brand"]: b for b in tools("meta-ads", "real")["readiness"]()["brands"]}
    mine = next(c for c in out["Alfa"]["checks"] if c["id"] == "page_own")
    assert mine == {"id": "page_own", "ok": True, "typed_also_for": "Gamma"} and out["Alfa"]["ready"] is True
    assert "page_own" in out["Gamma"]["missing"] and "page_ig" in out["Gamma"]["missing"]


def test_without_instagram_basic_meta_hides_the_accounts_and_one_page_for_two_brands_is_said(monkeypatch):
    Meta(monkeypatch)
    two = {**BRANDS, "gamma": {**BRANDS["beta"], "name": "Gamma", "page_id": "111"}}       # Alfa's page again
    monkeypatch.setenv("META_BRANDS", json.dumps(two))
    monkeypatch.setenv("ADS_ALFA", "EAAnoig")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    out = {b["brand"]: b for b in tools("meta-ads", "real")["readiness"]()["brands"]}
    alfa = out["Alfa"]
    perm = next(c for c in alfa["checks"] if c["id"] == "permissions")
    assert perm["ok"] is False and perm["missing"] == ["instagram_basic"]
    assert next(c for c in alfa["checks"] if c["id"] == "ad_account_ig") == {"id": "ad_account_ig", "ok": None,
                                                                            "needs": "instagram_basic"}
    assert {c["id"]: c for c in out["Gamma"]["checks"]}["page_own"] == {"id": "page_own", "ok": False, "also": "Alfa"}
    assert "page_own" in alfa["missing"] and "page_own" in out["Gamma"]["missing"] and checks(out["Beta"])["page_own"]


def test_can_you_launch_this_is_answered_by_a_test_that_makes_nothing(monkeypatch):
    """The owner, 2026-11-14: «qila olasanmi?» is answered by testing exactly that on the brand's account — never from
    what was written down — and Meta's hourly limit is said as the reason when it stops the test."""
    meta = Meta(monkeypatch)
    plain, posts = meta.get, []

    def get(url, params=None, timeout=None):
        path = url.split("/v25.0/", 1)[1]
        if path == "1789/media":
            return httpx.Response(200, json={"data": [{"id": "1789001",
                                                       "permalink": "https://www.instagram.com/reel/CtEsT0aBcDe/"}]})
        if path == "1789001":
            return httpx.Response(200, json={"media_type": "VIDEO", "media_product_type": "REELS",
                                             "permalink": "https://www.instagram.com/reel/CtEsT0aBcDe/"})
        return plain(url, params, timeout)

    def post(url, data=None, timeout=None):
        posts.append((url.split("/v25.0/", 1)[1], dict(data or {})))
        if "validate_only" in str((data or {}).get("execution_options")):
            return httpx.Response(200, json={"success": True})           # Meta checked it and made nothing
        return httpx.Response(400, json={"error": {"message": "no writes"}})
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.setenv("META_LEADFORM_PRIVACY_URL", "")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    check = tools("meta-ads", "real")["launch_check"]
    out = check(brand="Alfa", goal="messages", post_id="https://www.instagram.com/reel/CtEsT0aBcDe/",
                instagram_positions=["reels", "story"], gender="female", age_min=18, age_max=34)
    assert contracts.problems(contracts.tool("ads", "launch_check").returns, out) == []
    assert out["can"] is True and out["missing"] == [] and out["brand"] == "Alfa"
    ok = {c["id"]: c["ok"] for c in out["checks"]}
    assert ok["post"] and ok["meta_validate"] and ok["campaign"] and ok["account_active"]
    assert set(out["assumed"]) == {"daily_budget", "end_date"} and "reels" in out["preview"].lower()
    assert {p for p, _ in posts} == {"act_555/campaigns", "act_555/adcreatives"}  # only Meta's validate_only: nothing made
    assert all("validate_only" in str(d.get("execution_options")) for _, d in posts)
    assert ok["creative_check"] is True and ok["app_live"] is True               # the ad itself, from that post
    as_text = check(brand="Alfa", goal="messages", post_id="CtEsT0aBcDe", instagram_positions='["reels", "story"]')
    assert as_text["can"] is True and "reels, story" in as_text["preview"]      # a list sent as its JSON text is a list
    form = check(brand="Alfa", goal="lead_form", post_id="CtEsT0aBcDe")
    assert form["can"] is False and form["missing"] == ["lead_form"]              # no privacy page yet: said, not guessed
    beta = check(brand="Beta", goal="messages")
    assert beta["can"] is False and "account_active" in beta["missing"] and "creative" in beta["unknown"]
    no_post = check(brand="Alfa", goal="messages")                              # the rest tested on a stand-in post…
    assert "creative" in no_post["unknown"] and "1000001" not in json.dumps(no_post, ensure_ascii=False)
    assert "no post given yet" in no_post["preview"]                              # …that is never shown as ours (2026-11-16)
    assert check(brand="Alfa", goal="link_clicks", post_id="CtEsT0aBcDe")["missing"] == ["campaign"]   # no link given
    monkeypatch.setattr(httpx, "post", lambda url, data=None, timeout=None: httpx.Response(
        400, json={"error": {"message": "(#80004) There have been too many calls to this ad-account. Wait a bit and try again."}}))
    busy = check(brand="Alfa", goal="messages", post_id="CtEsT0aBcDe")
    assert busy["can"] is None and busy["limited"] is True and "limit" in busy["say"]   # Meta's hour: not a no
    demo = tools("meta-ads", "mock")["launch_check"](brand="Alfa", goal="reach")
    assert demo["can"] is False and "connector_real" in demo["missing"] and demo["demo"] is True
    assert "EAAalfa" not in json.dumps(out) and "EAAcompany" not in json.dumps(busy)


def test_places_are_metas_own_and_its_check_of_the_ad_set_stops_a_refusal_before_the_approval(monkeypatch):
    """A campaign's places: «Nukus» became a village of that name (Meta's `subcity`) and «Toshkent viloyati» the
    town of Angren — the first thing Meta's search gave — and Meta refused the ad set only after the approval («City
    targeting isn't supported in the country you selected»). A city is now only a whole city of that name, a region
    goes in `regions`, the preview names Meta's place for each, and launch_check has Meta check the very ad set
    (validate_only) under a campaign of the same goal already in the account."""
    meta = Meta(monkeypatch)
    plain, posts = meta.get, []
    places = {
        ("city", "Nukus"): [{"key": "sub-nukus", "name": "Nukus", "type": "subcity", "region": "Xorazm Region"},
                            {"key": "c-nukus", "name": "Nukus", "type": "city", "region": "Karakalpakstan"}],
        ("city", "Buxoro"): [{"key": "c-bukhara", "name": "Bukhara", "type": "city", "region": "Bukhara Region"}],
        ("city", "Sirdaryo"): [{"key": "sub-sirdaryo", "name": "Sirdaryo", "type": "subcity", "region": "Sirdaryo Region"},
                               {"key": "c-gulistan", "name": "Gulistan, Sirdaryo, Uzbekistan", "type": "city",
                                "region": "Sirdaryo Region"}],
        ("region", "Sirdaryo"): [{"key": "r-sirdaryo", "name": "Sirdaryo Region", "type": "region"}],
        ("region", "Karakalpakstan"): [{"key": "r-kk", "name": "Karakalpakstan", "type": "region"}],
    }
    refuse = {"adset": ""}

    def get(url, params=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(params or {})
        if path == "search" and p.get("type") == "adgeolocation":
            assert p.get("locale") == "en_US"                                      # Meta's English names, to compare
            found = places.get((json.loads(p["location_types"])[0], p["q"]), [])
            return httpx.Response(200, json={"data": [dict(h, country_code="UZ") for h in found]})
        if path == "act_555/campaigns" and "adsets" not in p["fields"]:            # the policy check: nothing to ask it under
            return httpx.Response(200, json={"data": []})
        if path == "act_555/campaigns":                                            # one with its own budget: not usable
            assert "adsets.limit(100){optimization_goal}" in p["fields"]
            return httpx.Response(200, json={"data": [{"id": "7002", "objective": "OUTCOME_ENGAGEMENT", "daily_budget": "500"},
                                                     # its sets optimise for another result: Meta would refuse the
                                                     # test there, not the new campaign
                                                     {"id": "7000", "objective": "OUTCOME_ENGAGEMENT",
                                                      "adsets": {"data": [{"optimization_goal": "POST_ENGAGEMENT"}]}},
                                                     {"id": "7001", "objective": "OUTCOME_ENGAGEMENT",
                                                      "adsets": {"data": [{"optimization_goal": "CONVERSATIONS"}]}},
                                                     {"id": "7003", "objective": "OUTCOME_LEADS"}]})
        if path == "1789/media":
            return httpx.Response(200, json={"data": [{"id": "1789001", "permalink": "https://www.instagram.com/reel/Ddi6ttWuiAe/"}]})
        if path == "1789001":
            return httpx.Response(200, json={"media_type": "VIDEO", "media_product_type": "REELS"})
        return plain(url, params, timeout)

    def post(url, data=None, timeout=None):
        path, data = url.split("/v25.0/", 1)[1], dict(data or {})
        posts.append((path, data))
        if "validate_only" not in str(data.get("execution_options")):
            return httpx.Response(400, json={"error": {"message": "no writes"}})
        if path == "act_555/adsets" and refuse["adset"]:
            return httpx.Response(400, json={"error": {"message": refuse["adset"]}})
        return httpx.Response(200, json={"success": True})                     # Meta checked it and made nothing
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("ADS_ALFA", "EAAalfa")
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAAcompany")
    monkeypatch.delenv("ADS_MAX_DAILY_BUDGET", raising=False)
    ads = tools("meta-ads", "real")
    asked = dict(brand="Alfa", goal="messages", post_id="Ddi6ttWuiAe", daily_budget=5, cities=["Nukus", "Buxoro"],
                 regions=["Sirdaryo"], instagram_positions=["reels", "story"])
    out = ads["launch_check"](**asked)
    assert contracts.problems(contracts.tool("ads", "launch_check").returns, out) == []
    assert out["can"] is True and out["missing"] == [], out
    found = next(c for c in out["checks"] if c["id"] == "place")["found"]
    assert found == ("Nukus (Meta: Nukus, Karakalpakstan), Buxoro (Meta: Bukhara, Bukhara Region), "
                     "Sirdaryo (Meta: Sirdaryo Region)")
    assert "Nukus (Meta: Nukus, Karakalpakstan)" in out["preview"]              # the approver reads Meta's places
    (path, adset), = [(p, d) for p, d in posts if p == "act_555/adsets"]
    assert adset["campaign_id"] == "7001" and "validate_only" in adset["execution_options"]
    assert json.loads(adset["targeting"])["geo_locations"] == {"cities": [{"key": "c-nukus"}, {"key": "c-bukhara"}],
                                                               "regions": [{"key": "r-sirdaryo"}]}
    assert all("validate_only" in str(d.get("execution_options")) for _, d in posts)   # nothing was made
    refuse["adset"] = "City targeting isn't supported in the country you selected."
    stopped = ads["launch_check"](**asked)
    assert stopped["can"] is False and stopped["missing"] == ["meta_adset"]     # said now, not after the approval
    assert "City targeting" in next(c for c in stopped["checks"] if c["id"] == "meta_adset")["error"]
    refuse["adset"] = ""
    whole = ads["launch_check"](**dict(asked, cities=[], regions=["Qoraqalpog'iston"]))     # Meta knows it in English
    assert whole["can"] is True and "Qoraqalpog'iston (Meta: Karakalpakstan)" in whole["preview"]
    both = ads["launch_check"](**dict(asked, cities=["Nukus"], regions=["Qoraqalpog'iston"]))   # Meta: «conflicting»
    assert "«Nukus» is inside «Qoraqalpog'iston»" in next(c for c in both["checks"] if c["id"] == "place")["error"]
    region_as_city = ads["launch_check"](**dict(asked, cities=["Toshkent viloyati"], regions=[]))
    assert region_as_city["can"] is False and {"campaign", "place"} <= set(region_as_city["missing"])
    assert "give it in regions" in next(c for c in region_as_city["checks"] if c["id"] == "place")["error"]
    town = ads["create_campaign"](**dict(asked, cities=["Sirdaryo"], regions=[], name="T", end_date=SOON, dry_run=True))
    assert "no city called «Sirdaryo»" in town["error"] and "Gulistan" in town["error"]   # never Gulistan for it
    assert [r["name"] for r in ads["find_targeting"]("Nukus", kind="city")["results"]] == ["Nukus"]   # no village
    assert ads["find_targeting"]("Karakalpakstan", kind="region")["results"][0]["key"] == "r-kk"
    demo = tools("meta-ads", "mock")["create_campaign"]("D", "1", 5, SOON, brand="Alfa", goal="messages", regions=["Sirdaryo"],
                                                      dry_run=True)
    assert "Sirdaryo" in demo["preview"]


def test_posting_readiness_reads_the_account_its_permission_and_todays_quota(monkeypatch):
    meta = Meta(monkeypatch)
    monkeypatch.setenv("META_BRANDS", json.dumps(BRANDS))
    monkeypatch.setenv("IG_ALFA", "EAAalfa-page")
    monkeypatch.setenv("IG_BETA", "IGAAbeta")
    out = tools("instagram", "real")["publish_readiness"]()
    alfa, beta = out["brands"]
    assert alfa["ready"] is True and checks(alfa)["publish_permission"] is True
    assert next(c for c in alfa["checks"] if c["id"] == "quota") == {"id": "quota", "ok": True, "used": 3, "total": 100}
    assert checks(beta)["publish_permission"] is None                            # an Instagram-login token: told on posting
    assert beta["missing"] == ["quota"] and beta["ready"] is False               # today's 100 posts are used
    assert ("https://graph.instagram.com", "2789") in meta.calls                 # its own token, its own host


def test_agentco_read_answers_a_reading_question_as_the_runtime_would_and_never_runs_a_change(tmp_path, capsys):
    from test_marketing import company as marketing_company
    marketing_company(tmp_path, ["ok"])
    folder = tmp_path / "client-demo"
    saved = dict(os.environ)
    try:
        assert cli.main(["read", "ads:create_campaign", "--company", str(folder)]) == 1
        assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "write"
        assert cli.main(["read", "ads:nothing", "--company", str(folder)]) == 1
        assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "no_tool"
        assert cli.main(["read", "ads:readiness", "--company", str(folder)]) == 0
        answer = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert answer["mode"] == "mock" and answer["brands"]
    finally:
        os.environ.clear()
        os.environ.update(saved)


def test_the_page_reads_the_last_check_and_checks_again_only_when_asked(site, monkeypatch):  # noqa: F811
    from agentco.apps.pages.services.data import Data
    server, engine, _ = site
    asked = []

    def read(self, what, args=None):
        asked.append(what)
        return {"brands": [{"brand": "Alfa", "ready": what == "ads:readiness", "checks": [], "missing": []}]}
    monkeypatch.setattr(Data, "read", read)
    owner = signed_in(server, engine, "boss", "owner")
    st, page, _ = owner.call("GET", "/api/marketing/readiness")
    assert st == 200 and page == {"checked_at": None} and asked == []           # opening never asks Meta
    st, page, _ = owner.call("POST", "/api/marketing/readiness/check", {})
    assert st == 200 and asked == ["social:account_check", "ads:readiness", "social:publish_readiness",
                                   "social:direct_readiness"]                    # ids, ads, posts, Direct
    assert page["ads"]["brands"][0]["ready"] is True and page["checked_at"]
    assert owner.call("GET", "/api/marketing/readiness")[1]["ads"] == page["ads"]  # kept for the next visit
    viewer = signed_in(server, engine, "watcher", "viewer")
    assert viewer.call("POST", "/api/marketing/readiness/check", {})[0] == 403
