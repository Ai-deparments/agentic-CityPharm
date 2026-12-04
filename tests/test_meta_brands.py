"""A company with several brands (META_BRANDS): each brand's Instagram account and ad account through one setting, the
right token and host for each, every brand at once where that is a read, and never a change on a guessed brand.
Also Instagram Direct (social:direct_messages): customers numbered, never named. Without META_BRANDS the connectors are
the one account they always were (tests/test_marketing.py)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from agentco.runtime.connectors import load_python_tools

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
SOON = (date.today() + timedelta(days=14)).isoformat()
BRANDS = {
    "alfa": {"name": "Alfa", "instagram": "alfa_official", "ig_user_id": "111", "ig_token": "IG_TOKEN_ALFA",
             "page_id": "901", "ad_account_id": "555"},
    "beta": {"name": "Beta", "instagram": "beta.uz", "ig_user_id": "222", "ig_token": "IG_TOKEN_BETA",
             "page_id": "902", "ad_account_id": "act_666"},
    "gamma": {"name": "Gamma", "instagram": "gamma_uz", "ig_user_id": "333", "ig_token": "IG_TOKEN_GAMMA"},
}


def tools(connector, mode="real"):
    return load_python_tools(connector, "tools.py", mode, MARKET)


class FakeGraph:
    """graph.facebook.com and graph.instagram.com for the paths these tests use; records host, path and token."""

    def __init__(self):
        self.calls = []
        self.campaign_account = "666"

    def _answer(self, method, url, params):
        host = url.split("//", 1)[1].split("/", 1)[0]
        path = url.split("/v25.0/", 1)[1]
        self.calls.append((host, method, path, dict(params)))
        now = datetime.now(timezone.utc)
        stamp = lambda h: (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S+0000")  # noqa: E731
        table = {
            ("GET", "111"): {"username": "alfa_official", "followers_count": 1000, "media_count": 10},
            ("GET", "222"): {"username": "beta.uz", "followers_count": 300, "media_count": 5},
            ("GET", "111/insights"): {"data": [{"name": params.get("metric"), "values": [{"value": 70}]}]},
            ("GET", "222/insights"): {"data": [{"name": params.get("metric"), "values": [{"value": 30}]}]},
            ("GET", "222/media"): {"data": []},
            ("GET", "111/conversations"): {"data": [
                {"messages": {"data": [{"message": "Narxi qancha? +998 90 123 45 67", "created_time": stamp(2),
                                        "from": {"id": "9001", "username": "aziza_customer"}}]}},
                {"messages": {"data": [{"message": "Ha, bor", "created_time": stamp(5), "from": {"id": "111", "username": "alfa_official"}},
                                       {"message": "Bormi?", "created_time": stamp(6), "from": {"id": "9002", "username": "bek"}}]}},
                {"messages": {"data": [{"message": "Eski savol", "created_time": stamp(24 * 20),
                                        "from": {"id": "9003", "username": "old"}}]}}]},
            ("GET", "act_555"): {"name": "Alfa ads", "currency": "USD", "timezone_name": "Asia/Tashkent", "account_status": 1,
                                 "amount_spent": "1000"},
            ("GET", "act_666"): {"name": "Beta ads", "currency": "USD", "timezone_name": "Asia/Tashkent", "account_status": 3,
                                 "amount_spent": "500", "balance": "220"},
            ("GET", "act_555/campaigns"): {"data": [{"id": "70001", "name": "Alfa oktabr", "status": "ACTIVE",
                                                     "objective": "OUTCOME_TRAFFIC", "daily_budget": "500"}]},
            ("GET", "act_666/campaigns"): {"data": [{"id": "80001", "name": "Beta oktabr", "status": "ACTIVE",
                                                     "objective": "OUTCOME_TRAFFIC", "daily_budget": "300"}]},
            ("GET", "act_555/adsets"): {"data": []}, ("GET", "act_666/adsets"): {"data": []},
            ("GET", "act_555/insights"): {"data": [{"campaign_id": "70001", "spend": "12.5", "clicks": "40"}]},
            ("GET", "act_666/insights"): {"data": [{"campaign_id": "80001", "spend": "7.5", "clicks": "10"}]},
            ("GET", "80001"): {"id": "80001", "name": "Beta oktabr", "status": "ACTIVE", "objective": "OUTCOME_TRAFFIC",
                               "account_id": self.campaign_account, "daily_budget": "300"},
            ("GET", "80001/adsets"): {"data": []},
            ("GET", "search"): {"data": [{"id": "6000000000079", "name": "Cosmetics"}]},
        }
        if (method, path) not in table:
            return 400, {"error": {"message": f"no such path {path}"}}
        return 200, table[(method, path)]

    def get(self, url, params=None, timeout=None):
        code, body = self._answer("GET", url, dict(params or {}))
        return httpx.Response(code, json=body)

    def post(self, url, data=None, timeout=None):
        code, body = self._answer("POST", url, dict(data or {}))
        return httpx.Response(code, json=body)


@pytest.fixture()
def graph(monkeypatch):
    fake = FakeGraph()
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(httpx, "post", fake.post)
    for k, v in {"META_BRANDS": json.dumps(BRANDS), "IG_TOKEN_ALFA": "IGAAalfa", "IG_TOKEN_BETA": "EAAbeta",
                 "META_SYSTEM_USER_TOKEN": "EAAcompany", "COMPANY_LANGUAGE": "en"}.items():
        monkeypatch.setenv(k, v)
    for k in ("META_IG_USER_ID", "META_AD_ACCOUNT_ID", "META_PAGE_ID", "IG_TOKEN_GAMMA", "META_API_VERSION"):
        monkeypatch.delenv(k, raising=False)
    return fake


def test_each_brand_reads_its_own_account_with_its_own_token_and_host(graph):
    ig = tools("instagram")
    out = ig["post_stats"](brand="Beta", days=7)
    assert out["brand"] == "Beta" and out["posts"] == []
    host, _, path, params = graph.calls[-1]
    assert (host, path, params["access_token"]) == ("graph.facebook.com", "222/media", "EAAbeta")
    ig["account_stats"](brand="@alfa_official", days=7)                    # found by its Instagram username too
    hosts = {(h, p.split("/")[0], prm["access_token"]) for h, _, p, prm in graph.calls if p.startswith("111")}
    assert hosts == {("graph.instagram.com", "111", "IGAAalfa")}           # an Instagram-login token: graph.instagram.com
    assert "Alfa, Beta, Gamma" in ig["post_stats"](days=7)["error"]        # several brands: never a guess
    assert "no brand «Delta»" in ig["comments"](brand="Delta")["error"]


def test_account_stats_without_a_brand_answers_for_every_brand_and_says_what_is_missing(graph):
    out = tools("instagram")["account_stats"](days=7)
    assert [b["brand"] for b in out["brands"]] == ["Alfa", "Beta"]
    assert out["followers"] == 1300 and out["totals"]["reach"] == 70 + 30     # each brand's numbers, summed
    assert out["errors"] == [{"brand": "Gamma", "error": "Instagram (Gamma) is not connected yet: IG_TOKEN_GAMMA missing in .env"}]
    assert "IGAAalfa" not in json.dumps(out) and "EAAbeta" not in json.dumps(out)


def test_direct_messages_number_the_customers_and_show_who_waits(graph):
    out = tools("instagram")["direct_messages"](brand="alfa", days=7)
    assert out["count"] == 2 and out["waiting"] == 1                       # the 20-day-old one is outside 7 days
    first, second = out["conversations"]
    assert first["customer"] == "#1" and first["waiting"] and first["window_open"]
    assert [m["from"] for m in second["messages"]] == ["customer", "company"] and not second["waiting"]
    text = json.dumps(out, ensure_ascii=False)
    assert "aziza_customer" not in text and "9001" not in text and "bek" not in text   # never who wrote it
    assert tools("instagram")["direct_messages"](brand="alfa", waiting_only=True)["count"] == 1
    demo = tools("instagram", "mock")["direct_messages"](brand="alfa", days=7)
    assert demo["demo"] and demo["waiting"] >= 1 and all(c["customer"].startswith("#") for c in demo["conversations"])


def test_ads_read_every_brand_and_never_mix_currencies_or_guess_a_brand_for_a_new_campaign(graph):
    ads = tools("meta-ads")
    stats = ads["campaign_stats"](days=7)
    assert {(c["brand"], c["name"], c["spend"]) for c in stats["campaigns"]} == {("Alfa", "Alfa oktabr", 12.5),
                                                                                 ("Beta", "Beta oktabr", 7.5)}
    assert stats["totals"]["spend"] == 20.0 and [b["brand"] for b in stats["brands"]] == ["Alfa", "Beta"]
    acc = ads["ad_account"]()
    assert [a["brand"] for a in acc["accounts"]] == ["Alfa", "Beta"] and "Beta: UNSETTLED" in acc["status"]
    assert "Alfa, Beta" in ads["create_campaign"]("X", "1", 5, SOON, link="https://t.me/x", dry_run=True)["error"]
    assert "Gamma has no ad account" in ads["ad_account"](brand="gamma")["error"]
    tokens = {prm["access_token"] for _, _, p, prm in graph.calls if p.startswith("act_")}
    assert tokens == {"EAAcompany"}                                         # no ads_token: the company's token


def test_a_change_to_a_campaign_finds_its_brand_from_the_campaigns_own_ad_account(graph):
    ads = tools("meta-ads")
    out = ads["pause_campaign"](campaign_id="80001", dry_run=True)
    assert out["brand"] == "Beta" and out["preview"].startswith("Pause «Beta oktabr» (80001)")
    assert "UNSETTLED" in ads["activate_campaign"]("80001", brand="beta", dry_run=True)["error"]   # the account owes
    graph.campaign_account = "999"                                          # in none of the company's accounts
    assert "none of the company's ad accounts" in ads["pause_campaign"](campaign_id="80001", dry_run=True)["error"]


def test_without_brands_the_connectors_take_no_brand_into_account(monkeypatch):
    monkeypatch.delenv("META_BRANDS", raising=False)
    ig, ads = tools("instagram", "mock"), tools("meta-ads", "mock")
    assert ig["account_stats"](days=7, brand="anything")["account"] == "@demo_brand"
    assert "campaigns" in ads["campaign_stats"](days=7, brand="anything")
