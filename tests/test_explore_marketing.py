"""Explore on Instagram and Meta ads (agentco/explore.py): an agent reads the Graph API's read endpoints on the company's
own Instagram account and ad account only, never another account's posts or campaigns, never a token or a permission,
never who wrote a comment; nothing in demo mode or without keys."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from agentco.runtime.connectors import load_python_tools

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
TOKEN = "EAAsecret123"


def tools(connector, mode="mock"):
    return load_python_tools(connector, "tools.py", mode, MARKET)


class FakeGraph:
    """Answers like graph.facebook.com for what explore reads; records every call."""

    def __init__(self):
        self.calls = []

    def _answer(self, method, url, params):
        path = url.split("/v25.0/", 1)[1]
        self.calls.append((method, path, params))
        fields = params.get("fields", "")
        nxt = f"https://graph.facebook.com/v25.0/{path}?access_token={params.get('access_token')}&after=QVFI"
        owners = {"17890001": {"owner": {"id": "1789"}}, "17890003": {"username": "brand"},   # made in the app: no owner
                  "17890002": {"username": "rival_shop"}}
        accounts = {"90001": "555", "90009": "999"}
        if method == "GET" and fields == "owner,username":
            if path in owners:
                return 200, dict(owners[path], id=path)
            return 400, {"error": {"message": f"Unsupported get request (token {params['access_token']})"}}
        if method == "GET" and fields == "account_id":
            if path in accounts:
                return 200, {"id": path, "account_id": accounts[path]}
            return 400, {"error": {"message": "Tried accessing nonexisting field (account_id)"}}
        table = {
            "1789": {"id": "1789", "username": "brand", "followers_count": 1000, "media_count": 10},
            "1789/insights": {"data": [{"name": "reach", "period": "day", "total_value": {"value": 5400}}]},
            "1789/media": {"data": [{"id": "17890001", "caption": "Salom", "like_count": 5, "username": "brand"}],
                           "paging": {"cursors": {"before": "QVFA", "after": "QVFI"}, "next": nxt}},
            "1789/tags": {"data": [{"id": "t1", "caption": "@brand zo'r", "username": "fan_99", "like_count": 3}]},
            "17890001/insights": {"data": [{"name": "reach", "values": [{"value": 500}]}]},
            "17890001/comments": {"data": [{"id": "c1", "text": "Narxi qancha?", "username": "ali_77",
                                            "from": {"id": "4411", "username": "ali_77"},
                                            "replies": {"data": [{"id": "r1", "text": "50 000 so'm", "username": "brand",
                                                                  "user": {"id": "1789"}}]}}]},
            "17890003": {"id": "17890003", "caption": "Ilovada qilingan", "username": "brand"},
            "act_555": {"name": "Acc", "currency": "USD", "account_status": 1, "amount_spent": "12345"},
            "act_555/campaigns": {"data": [{"id": "90001", "name": "Oktabr", "status": "ACTIVE"}], "paging": {"next": nxt}},
            "act_555/insights": {"data": [{"campaign_id": "90001", "campaign_name": "Oktabr", "spend": "41.20"}]},
            "act_555/activities": {"data": [{"event_type": "update_campaign_budget", "actor_name": "Otabek"}]},
            "90001/insights": {"data": [{"spend": "41.20", "clicks": "310"}]},
            "90001/adsets": {"data": [{"id": "90002", "name": "Oktabr — ad set", "status": "ACTIVE"}]},
        }
        return 200, table[path]

    def get(self, url, params=None, timeout=None):
        code, body = self._answer("GET", url, dict(params or {}))
        return httpx.Response(code, json=body)

    def post(self, url, data=None, timeout=None):
        raise AssertionError(f"explore must never POST ({url})")


@pytest.fixture()
def graph(monkeypatch):
    fake = FakeGraph()
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(httpx, "post", fake.post)
    for k, v in {"META_SYSTEM_USER_TOKEN": TOKEN, "META_IG_USER_ID": "1789", "META_AD_ACCOUNT_ID": "act_555",
                 "COMPANY_LANGUAGE": "en"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("META_API_VERSION", raising=False)
    return fake


def sent(fake, path):
    return [p for m, pth, p in fake.calls if pth == path]


# ------------------------------------------------------------------ what can be read

def module(connector):
    return tools(connector, "real")["explore"].__globals__


def test_both_list_only_reads_of_their_own_account_and_nothing_near_a_token():
    for connector in ("instagram", "meta-ads"):
        for e in module(connector)["EXPLORE"]:
            assert e["method"] == "GET", e["id"]
            words = set(e["path"].replace("/", " ").replace("{", " ").replace("}", " ").split())
            assert not words & {"me", "accounts", "permissions", "access_token", "debug_token", "promote_pages", "users"}, e["id"]
            assert e["path"].split("/")[0] in ("{ig_user_id}", "{media_id}", "{ad_account}", "{object_id}"), e["id"]
    ig = [e["id"] for e in module("instagram")["EXPLORE"]]
    assert {"account", "account_insights", "media", "post", "post_insights", "post_comments", "stories", "tagged"} <= set(ig)
    ads = [e["id"] for e in module("meta-ads")["EXPLORE"]]
    assert {"account", "campaigns", "adsets", "ads", "creatives", "insights", "item_insights", "custom_audiences",
            "activity"} <= set(ads)


def test_demo_mode_and_missing_keys_explore_nothing(monkeypatch):
    for k in ("META_SYSTEM_USER_TOKEN", "META_IG_USER_ID", "META_AD_ACCOUNT_ID"):
        monkeypatch.delenv(k, raising=False)
    assert "demo mode" in tools("instagram")["explore"]("media", {})["error"]
    assert "demo mode" in tools("meta-ads")["explore"]()["error"]
    assert tools("instagram", "real")["explore"]()["needs"] == ["META_SYSTEM_USER_TOKEN", "META_IG_USER_ID"]
    assert tools("meta-ads", "real")["explore"]("campaigns", {})["needs"] == ["META_SYSTEM_USER_TOKEN", "META_AD_ACCOUNT_ID"]
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", TOKEN)
    monkeypatch.setenv("META_IG_USER_ID", "me/accounts")                       # a broken setting never becomes a path
    assert "must be the Instagram account's number" in tools("instagram", "real")["explore"]("account", {})["error"]


# ------------------------------------------------------------------ Instagram

def test_instagram_reads_the_account_its_posts_and_their_numbers(graph):
    ex = tools("instagram", "real")["explore"]
    listed = ex()
    assert listed["system"] == "Instagram" and "post_comments" in [e["id"] for e in listed["endpoints"]]
    account = ex("account", {})
    assert account["data"]["username"] == "brand"                                   # the account's own name stays
    assert "followers_count" in sent(graph, "1789")[-1]["fields"]                   # useful fields by default
    ex("account_insights", {"metric": ["reach", "views"], "period": "day", "metric_type": "total_value", "since": "2026-10-01"})
    q = sent(graph, "1789/insights")[-1]
    assert (q["metric"], q["period"], q["since"], q["access_token"]) == ("reach,views", "day", "2026-10-01", TOKEN)
    media = ex("media", {"limit": 500})
    assert sent(graph, "1789/media")[-1]["limit"] == 100                            # a page stays small
    assert media["data"]["paging"] == {"cursors": {"before": "QVFA", "after": "QVFI"}}   # the next link carries the token
    assert TOKEN not in json.dumps(media) and "username" not in json.dumps(media["data"]["data"])
    stats = ex("post_insights", {"media_id": "17890001", "metric": "reach,saved"})
    assert stats["data"]["data"][0]["values"] == [{"value": 500}]
    assert [c[1] for c in graph.calls[-2:]] == ["17890001", "17890001/insights"]     # its owner was checked first
    made_in_app = ex("post", {"media_id": "17890003"})                              # no owner: its creator's name is the account's
    assert made_in_app["data"]["caption"] == "Ilovada qilingan" and "username" not in made_in_app["data"]


def test_instagram_never_passes_on_who_wrote_a_comment_or_tagged_the_account(graph):
    ex = tools("instagram", "real")["explore"]
    got = ex("post_comments", {"media_id": "17890001", "fields": "id,text,username,from,replies{text,username,user}"})
    text = json.dumps(got, ensure_ascii=False)
    assert "Narxi qancha?" in text and "50 000 so'm" in text
    assert "ali_77" not in text and "4411" not in text and '"username"' not in text and '"user"' not in text
    tagged = ex("tagged", {})
    assert "fan_99" not in json.dumps(tagged) and tagged["data"]["data"][0]["like_count"] == 3
    assert "error" in ex("post_comments", {"media_id": "17890001", "fields": "id,username.as(who)"})   # no renamed fields


def test_instagram_refuses_other_accounts_posts_and_anything_near_a_token(graph):
    ex = tools("instagram", "real")["explore"]
    before = len(graph.calls)
    assert "not a post of the company's Instagram account" in ex("post_insights", {"media_id": "17890002", "metric": "reach"})["error"]
    assert not sent(graph, "17890002/insights")                                    # nothing of another account was read
    wrong = ex("post_comments", {"media_id": "424242"})                             # not a media at all: Meta's error, no token
    assert "not a post" in wrong["error"] and TOKEN not in json.dumps(wrong) and "***" in wrong["error"]
    for bad in ({"media_id": "me"}, {"media_id": "../me/accounts"}, {"media_id": "1789?fields=access_token"}):
        assert "error" in ex("post", bad)
    assert "own Instagram account" in ex("media", {"ig_user_id": "17841400000000000"})["error"]
    for params in ({"method": "DELETE"}, {"access_token": "x"}, {"batch": "[]"}, {"fields": "id,access_token"},
                   {"fields": "business_discovery{permissions}"}, {"Fields": "id"}):
        assert "error" in ex("account", params), params
    assert "no endpoint" in ex("media_publish", {})["error"]
    went = [(path, q["fields"]) for _, path, q in graph.calls[before:]]             # only the owner checks went out
    assert went == [("17890002", "owner,username"), ("1789", "username"), ("424242", "owner,username")]


# ------------------------------------------------------------------ Meta ads

def test_ads_read_the_account_campaigns_and_insights_with_the_marketing_api_params(graph):
    ex = tools("meta-ads", "real")["explore"]
    listed = ex()
    assert listed["system"] == "Meta ads" and "item_children" in [e["id"] for e in listed["endpoints"]]
    assert ex("account", {})["data"]["amount_spent"] == "12345"
    camps = ex("campaigns", {"effective_status": ["ACTIVE", "PAUSED"], "limit": 1000})
    q = sent(graph, "act_555/campaigns")[-1]
    assert q["effective_status"] == '["ACTIVE", "PAUSED"]' and q["limit"] == 100 and "daily_budget" in q["fields"]
    assert TOKEN not in json.dumps(camps) and "paging" in camps["data"] and "next" not in camps["data"]["paging"]
    ex("insights", {"level": "campaign", "time_range": {"since": "2026-10-01", "until": "2026-10-13"},
                    "breakdowns": ["age", "gender"], "time_increment": 1})
    q = sent(graph, "act_555/insights")[-1]
    assert json.loads(q["time_range"]) == {"since": "2026-10-01", "until": "2026-10-13"} and q["level"] == "campaign"
    assert json.loads(q["breakdowns"]) == ["age", "gender"] and q["time_increment"] == 1
    assert {"spend", "campaign_id", "campaign_name"} <= set(q["fields"].split(","))     # rows say which campaign they are
    one = ex("item_insights", {"object_id": "90001", "date_preset": "last_7d"})
    assert one["data"]["data"][0]["spend"] == "41.20" and sent(graph, "90001/insights")[-1]["date_preset"] == "last_7d"
    assert sent(graph, "90001")[-1]["fields"] == "account_id"                        # checked as this account's first
    assert ex("item_children", {"object_id": "90001", "edge": "adsets"})["data"]["data"][0]["id"] == "90002"
    assert ex("activity", {"since": "2026-10-01"})["data"]["data"][0]["actor_name"] == "Otabek"


def test_ads_refuse_other_accounts_and_anything_that_could_change_or_reveal(graph):
    ex = tools("meta-ads", "real")["explore"]
    before = len(graph.calls)
    assert "not in this company's ad account" in ex("item_insights", {"object_id": "90009"})["error"]
    assert "not a campaign" in ex("item", {"object_id": "111222333"})["error"]       # a Page, a user: no account_id
    assert not sent(graph, "90009/insights") and [q["fields"] for q in sent(graph, "111222333")] == ["account_id"]
    assert "object_id must be the number" in ex("item", {"object_id": "act_999"})["error"]
    assert "own ad account" in ex("campaigns", {"ad_account": "act_999"})["error"]
    assert "must be one of" in ex("item_children", {"object_id": "90001", "edge": "copies"})["error"]
    for params in ({"method": "POST", "status": "ACTIVE"}, {"fields": "promote_pages{access_token}"},
                   {"fields": "assigned_users{permitted_tasks}", "access_token": "x"}, {"fields": "users{permissions}"},
                   {"fields": "name.as(x)"}):
        assert "error" in ex("account", params), params
    assert "no endpoint" in ex("set_budget", {})["error"]
    assert len(graph.calls) == before + 2                                           # only the two account checks went out
    assert all(m == "GET" for m, _, _ in graph.calls)


def test_the_marketing_agents_are_offered_explore_with_their_own_systems(tmp_path):
    from test_marketing import company
    _, engine, _ = company(tmp_path, ["ok"])
    assert engine._explorable(engine.agents["marketing.smm"]) == []          # demo systems: nothing to explore
    for cap in ("social", "ads"):
        engine.org["connectors"][cap]["mode"] = "real"                        # connected for real
    assert "social" in engine._explorable(engine.agents["marketing.smm"])
    assert "ads" in engine._explorable(engine.agents["marketing.ads"])
