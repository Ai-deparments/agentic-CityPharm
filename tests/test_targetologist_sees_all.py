"""Everything the targetologist reads to judge the ads (the owner, 2026-11-10: «profilarni ko'rish, story likelar,
commentlar soni commentlar, hamma hamma qismini»): the stories up now with how people moved through them, kept by the
hourly read after Instagram forgets them and given back by brand_page; what people did with each ad and how far a video
ad was watched; the comments under the ads themselves, never who wrote them; when posts, stories and ads worked best
(«soat nechalarda qo'ysa yaxshi ishlaganini ham tekshirsin»); and the agent holds every one of them."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import yaml

from agentco import contracts
from agentco.apps.marketing.models import MarketingPost, MarketingStory
from agentco.apps.marketing.sync import marketing_tick
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime import clock
from agentco.runtime.connectors import load_python_tools
from agentco.schema import CompanyConfig
from test_ads_report import CONV, Graph, ads
from test_auth import site  # noqa: F401 (a fixture)
from test_marketing_pages import ENV, FakeEngine, social, stamp

MARKET = Path(__file__).resolve().parent.parent / "marketplace"


def instagram(mode="real"):
    return load_python_tools("instagram", "tools.py", mode, MARKET)


def meta_time(**ago):
    return (datetime.now(timezone.utc) - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


# ------------------------------------------------------------------ stories

class StoryGraph:
    """graph.facebook.com for one Instagram account (1789) with one story up: Meta refuses link_clicks for it."""

    def __init__(self, monkeypatch):
        self.calls = []
        monkeypatch.setattr(httpx, "get", self.get)
        for k, v in {"META_SYSTEM_USER_TOKEN": "EAAstory", "META_IG_USER_ID": "1789", "COMPANY_LANGUAGE": "en"}.items():
            monkeypatch.setenv(k, v)
        for k in ("META_API_VERSION", "META_BRANDS"):
            monkeypatch.delenv(k, raising=False)

    def _body(self, path, p):
        metric = p.get("metric", "")
        if path == "1789":
            return {"username": "tiniq_uz"}
        if path == "1789/stories":
            return {"data": [{"id": "s1", "media_type": "VIDEO", "media_product_type": "STORY", "timestamp": meta_time(hours=3),
                              "permalink": "https://instagram.com/stories/tiniq_uz/s1"}]}
        if path == "s1/insights" and metric == "navigation":
            results = [("TAP_FORWARD", 500), ("TAP_BACK", 20), ("TAP_EXIT", 120), ("SWIPE_FORWARD", 60)]
            return {"data": [{"name": "navigation", "total_value": {"value": 700, "breakdowns": [
                {"dimension_keys": ["story_navigation_action_type"],
                 "results": [{"dimension_values": [k], "value": v} for k, v in results]}]}}]}
        if path == "s1/insights" and "link_clicks" not in metric:
            values = {"reach": 800, "views": 1000, "replies": 4, "shares": 2, "follows": 1, "profile_visits": 30,
                      "total_interactions": 6}
            return {"data": [{"name": m, "total_value": {"value": values[m]}} for m in metric.split(",")]}
        return None

    def get(self, url, params=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(params or {})
        self.calls.append((path, p))
        body = self._body(path, p)
        if body is None:
            return httpx.Response(400, json={"error": {"message": f"(#100) not supported: {path} {p.get('metric', '')}"}})
        return httpx.Response(200, json=body)


def test_the_stories_up_now_come_with_their_numbers_and_how_people_moved_through_them(monkeypatch):
    g = StoryGraph(monkeypatch)
    out = instagram()["stories"]()
    assert contracts.problems(contracts.tool("social", "stories").returns, out) == []
    story = out["stories"][0]
    assert (story["type"], story["reach"], story["views"], story["replies"], story["profile_visits"]) == ("video", 800, 1000, 4, 30)
    assert (story["taps_forward"], story["exits"], story["next_account"], story["exits_pct"]) == (500, 120, 60, 12.0)
    assert story["link_clicks"] == 0                                  # Meta refused it for this story: left at nothing
    assert out["totals"]["stories"] == 1 and out["account"] == "@tiniq_uz" and "no likes of a story" in out["note"]
    assert "EAAstory" not in json.dumps(out)
    assert any(p.get("breakdown") == "story_navigation_action_type" for _, p in g.calls)


def test_demo_stories_answer_the_contract():
    out = instagram("mock")["stories"]()
    assert out["demo"] is True and out["count"] == 4
    assert contracts.problems(contracts.tool("social", "stories").returns, out) == []


def with_stories(fns, views=1000):
    def stories(network="", brand=""):
        return {"account": f"@{brand.lower()}_official", "count": 1, "stories": [
            {"id": f"{brand}-s1", "date": stamp(hours=3), "type": "video", "link": None, "reach": 800, "views": views,
             "replies": 4, "shares": 2, "follows": 1, "profile_visits": 30, "link_clicks": 5, "taps_forward": 500,
             "taps_back": 10, "exits": 120, "next_account": 80, "exits_pct": round(120 / views * 100, 1)}]}
    return dict(fns, stories=stories)


def test_the_hourly_read_keeps_each_story_and_brand_page_gives_the_last_30_days(site, monkeypatch):  # noqa: F811
    _, engine, _ = site
    now = clock.company_now()
    marketing_tick(FakeEngine(engine.store, with_stories(social())), now, ENV)
    marketing_tick(FakeEngine(engine.store, with_stories(social(), views=1200)), now + timedelta(minutes=61), ENV)
    with engine.store.using():
        kept = engine.store.manager(MarketingStory)
        assert kept.count() == 2                                       # Alfa's and Beta's (Gamma failed), each once
        assert {r["views"] for r in kept.values("views")} == {1200}    # the newest reading stays
        kept.put([{"brand": "Alfa", "media_id": "old", "posted_at": datetime.now(timezone.utc) - timedelta(days=40),
                   "kind": "photo", "reach": 9, "views": 9, "read_at": datetime.now(timezone.utc)}])
    monkeypatch.setenv("META_BRANDS", ENV["META_BRANDS"])
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "t" * 30)
    page = load_python_tools("marketing-page", "tools.py", "real", MARKET, store=engine.store)["brand_page"](brand="alfa")
    assert contracts.problems(contracts.tool("brand_page", "brand_page").returns, page) == []
    stories = page["stories"]
    assert (stories["count"], stories["avg_views"], stories["totals"]["profile_visits"]) == (1, 1200, 30)  # 40 days ago: out
    assert stories["items"][0]["exits_pct"] == 10.0 and stories["items"][0]["kind"] == "video"


# ------------------------------------------------------------------ the ads themselves

def test_the_report_shows_what_people_did_with_each_ad_and_how_far_its_video_was_watched(monkeypatch):
    g = Graph(monkeypatch)
    t = clock.company_date()
    since = (t - timedelta(days=7)).isoformat()
    watched = lambda v: [{"action_type": "video_view", "value": v}]  # noqa: E731
    row = {"campaign_id": "70001", "spend": "40", "impressions": "12000", "reach": "3000", "inline_link_clicks": "60",
           "actions": [{"action_type": CONV, "value": "20"}, {"action_type": "post_reaction", "value": "30"},
                       {"action_type": "comment", "value": "4"}, {"action_type": "post", "value": "6"},
                       {"action_type": "onsite_conversion.post_save", "value": "3"},
                       {"action_type": "video_view", "value": "900"}],
           "video_thruplay_watched_actions": watched("250"), "video_avg_time_watched_actions": watched("5.4"),
           "video_p25_watched_actions": watched("600"), "video_p50_watched_actions": watched("400"),
           "video_p75_watched_actions": watched("300"), "video_p100_watched_actions": watched("200")}
    g.rows.update({("campaign", since, ""): [row], ("account", since, ""): [row]})
    out = ads()["ads_report"](compare=False)
    assert contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    direct = out["rows"][0]
    assert direct["engagement"] == {"reactions": 30, "comments": 4, "shares": 6, "saves": 3}
    assert direct["video"] == {"plays_3s": 900, "thruplays": 250, "avg_watch_s": 5.4, "watched_25pct": 600,
                               "watched_50pct": 400, "watched_75pct": 300, "watched_100pct": 200}
    assert "video_p25_watched_actions" in [p for m, path, p in g.calls if path == "act_555/insights"][0]["fields"]

    refusing = g.get                                                  # an account whose API refuses the video depth

    def get(url, params=None, timeout=None):
        if "video_p25" in dict(params or {}).get("fields", ""):
            return httpx.Response(400, json={"error": {"message": "(#100) video_p25_watched_actions is not a valid field"}})
        return refusing(url, params, timeout)
    monkeypatch.setattr(httpx, "get", get)
    again = ads()["ads_report"](compare=False)
    assert again["rows"][0]["engagement"]["reactions"] == 30 and "error" not in again


class AdGraph(Graph):
    """One ad with an Instagram post and comments on it, one ad that shows on Facebook only."""

    def __init__(self, monkeypatch, comments=True):
        super().__init__(monkeypatch)
        self.comments = comments
        since = (clock.company_date() - timedelta(days=6)).isoformat()
        self.rows[("ad", since, "")] = [{"ad_id": "60001", "spend": "20", "impressions": "5000"},
                                        {"ad_id": "60002", "spend": "5", "impressions": "900"}]

    def _get(self, path, p):
        if path == "act_555/ads":
            return {"data": [
                {"id": "60001", "name": "Video A", "adset_id": "80001", "campaign_id": "70001", "effective_status": "ACTIVE",
                 "creative": {"id": "c1", "effective_instagram_media_id": "IGM1",
                              "instagram_permalink_url": "https://instagram.com/p/AD1"}},
                {"id": "60002", "name": "Facebook only", "campaign_id": "70002", "effective_status": "ACTIVE",
                 "creative": {"id": "c2"}}]}
        if path == "IGM1":
            return {"username": "tiniq_uz", "permalink": "https://instagram.com/p/AD1", "comments_count": 4}
        if path == "IGM1/comments":
            return {"data": [
                {"text": "Narxi qancha?", "timestamp": meta_time(hours=5), "like_count": 2, "username": "customer_one"},
                {"text": "Rahmat, yozdik", "timestamp": meta_time(hours=4), "username": "tiniq_uz"},
                {"text": "Eski izoh", "timestamp": meta_time(days=20), "username": "customer_old"},
                {"text": "Yetkazib berasizmi?", "timestamp": meta_time(hours=2), "username": "customer_two",
                 "replies": {"data": [{"id": "r1"}]}}]} if self.comments else None
        return super()._get(path, p)


def test_the_comments_under_the_ads_that_ran_come_without_who_wrote_them(monkeypatch):
    g = AdGraph(monkeypatch)
    out = ads()["ad_comments"]()
    assert contracts.problems(contracts.tool("ads", "ad_comments").returns, out) == []
    assert [c["text"] for c in out["comments"]] == ["Yetkazib berasizmi?", "Narxi qancha?"]   # newest first
    assert (out["count"], out["unanswered"]) == (2, 1)                 # the company's own reply and an old one left out
    assert out["comments"][1] == {"text": "Narxi qancha?", "date": out["comments"][1]["date"], "likes": 2,
                                  "answered": False, "ad": "Video A", "campaign": "Direct noyabr"}
    assert out["ads"] == [{"ad": "Video A", "campaign": "Direct noyabr", "link": "https://instagram.com/p/AD1",
                           "comments_total": 4}]
    text = json.dumps(out, ensure_ascii=False)
    assert "customer_one" not in text and "customer_two" not in text and "EAAsecret" not in text
    assert all(m == "GET" for m, _, _ in g.calls)                     # it only reads


def test_ad_comments_meta_will_not_show_are_said_with_what_fixes_them(monkeypatch):
    AdGraph(monkeypatch, comments=False)
    out = ads()["ad_comments"]()
    assert "instagram_manage_comments" in out["error"]
    demo = ads("mock")["ad_comments"](days=3)
    assert demo["demo"] is True and demo["days"] == 3
    assert all(c["date"] >= stamp(days=3) for c in demo["comments"])  # dated within the days asked
    assert contracts.problems(contracts.tool("ads", "ad_comments").returns, demo) == []


# ------------------------------------------------------------------ the agent holds every part

def test_the_targetologist_holds_every_part_of_the_picture(tmp_path):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo", "industry_pack": "fast-food", "language": "uz"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"].update({"social": {"use": "instagram", "mode": "mock"}, "ads": {"use": "meta-ads", "mode": "mock"}})
    (tmp_path / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    held = set(plan.agents["marketing.ads"].tools)
    assert {"social:account_stats", "social:post_stats", "social:stories", "social:comments", "social:competitor_posts",
            "social:direct_messages", "ads:ads_report", "ads:ad_comments", "brand_page:brand_page",
            "video:watch_video"} <= held
    assert {"social:stories", "ads:ad_comments"} <= set(plan.agents["marketing.analytics"].tools)
    assert "social:stories" in plan.agents["marketing.smm"].tools
    prompt = {a.id: a for a in cat.departments["marketing"].agents}["ads"].prompt["en"]
    assert "ads:ad_comments" in prompt and "stories" in prompt and "competitor_posts" in prompt


# ------------------------------------------------------------------ when it worked: the hour and the weekday

def test_post_stats_says_which_hours_and_weekdays_did_best():
    out = instagram("mock")["post_stats"](days=30)
    assert contracts.problems(contracts.tool("social", "post_stats").returns, out) == []
    assert out["best_hours"] and {"hour", "posts", "avg_reach", "avg_engagement_pct"} <= set(out["best_hours"][0])
    assert out["best_days"] and out["best_days"][0]["day"] in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                                                                "Saturday", "Sunday")
    assert out["best_hours"][0]["avg_reach"] >= out["best_hours"][-1]["avg_reach"] and "one post says little" in out["when_note"]


def test_brand_page_reads_every_kept_post_and_story_by_the_hour_and_weekday_it_went_up(site, monkeypatch):  # noqa: F811
    _, engine, _ = site
    marketing_tick(FakeEngine(engine.store, social()), clock.company_now(), ENV)
    zone = clock.company_tz()
    day = clock.company_date() - timedelta(days=10)

    def at(hour, back=0):
        d = day - timedelta(days=back)
        return datetime(d.year, d.month, d.day, hour, 5, tzinfo=zone)
    now = datetime.now(timezone.utc)
    posts = [("a", at(19), 5000), ("b", at(19, 7), 5000), ("c", at(12), 1000), ("d", at(12, 7), 1000),
             ("e", at(9), 9000)]                                   # 09:00 once: the most reach, but one post says little
    with engine.store.using():
        engine.store.manager(MarketingPost).put([
            {"brand": "Alfa", "media_id": m, "posted_at": when, "kind": "reel", "caption": "", "reach": reach,
             "views": reach, "likes": reach // 20, "comments": 0, "shares": 0, "saves": 0, "score": 0, "read_at": now}
            for m, when, reach in posts])
        engine.store.manager(MarketingStory).put([
            {"brand": "Alfa", "media_id": f"s{n}", "posted_at": at(18, n), "kind": "video", "reach": 900, "views": 1000,
             "navigation": {"exits": 100 + n}, "read_at": now} for n in range(2)])
    monkeypatch.setenv("META_BRANDS", ENV["META_BRANDS"])
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "t" * 30)
    page = load_python_tools("marketing-page", "tools.py", "real", MARKET, store=engine.store)["brand_page"](brand="Alfa")
    assert contracts.problems(contracts.tool("brand_page", "brand_page").returns, page) == []
    when = page["best_times"]
    assert when["posts"] == 6 and sum(h["posts"] for h in when["by_hour"]) == 6     # and the hourly read's own post
    assert {"hour": "09:00", "posts": 1, "avg_reach": 9000, "avg_engagement_pct": 5.0} in when["by_hour"]
    assert when["best"]["hour_by_reach"] == "19:00"                # 09:00 has one post: not "best"
    assert when["best"]["story_hour_by_views"] == "18:00"
    assert when["stories_by_hour"] == [{"hour": "18:00", "stories": 2, "avg_views": 1000, "avg_exits_pct": 10.1}]
    assert sum(d["posts"] for d in when["by_weekday"]) == 6 and when["best"]["weekday_by_reach"]


def test_the_ads_by_hour_name_the_cheapest_hours_and_never_ask_meta_for_reach_by_the_hour(monkeypatch):
    g = Graph(monkeypatch)
    since = (clock.company_date() - timedelta(days=7)).isoformat()
    hourly = "hourly_stats_aggregated_by_advertiser_time_zone"

    def hour(h, spend, impressions, clicks, chats):
        return {hourly: f"{h:02d}:00:00 - {h:02d}:59:59", "spend": str(spend), "impressions": str(impressions),
                "inline_link_clicks": str(clicks), "actions": [{"action_type": CONV, "value": str(chats)}]}
    only = {"campaign_id": "70001", "spend": "21", "impressions": "5100", "reach": "3000", "inline_link_clicks": "70",
            "actions": [{"action_type": CONV, "value": "15"}]}
    g.rows.update({("campaign", since, ""): [only], ("account", since, ""): [only],
                   ("account", since, hourly): [hour(19, 10, 3000, 60, 10), hour(3, 1, 100, 0, 1), hour(12, 10, 2000, 10, 4)]})
    out = ads()["ads_report"](breakdown="hour", compare=False)
    assert contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    b = out["breakdown"]
    assert [s["segment"] for s in b["segments"]] == ["03:00", "12:00", "19:00"]          # the day in order
    assert b["cheapest_hours"] == [{"hour": "19:00", "results": 10, "cost_per_result": 1.0},
                                   {"hour": "12:00", "results": 4, "cost_per_result": 2.5}]   # 03:00: one result, not ranked
    assert [h["hour"] for h in b["best_ctr_hours"]] == ["19:00", "12:00"] and "lifetime budget" in b["note"]
    asked = [p for m, path, p in g.calls if path == "act_555/insights" and p.get("breakdowns") == hourly][0]
    assert "reach" not in asked["fields"].split(",")


def test_the_targetologist_is_told_to_read_when_things_worked():
    cat = load_catalog(MARKET)
    agents = {a.id: a for a in cat.departments["marketing"].agents}
    for lang in ("en", "uz"):
        assert "best_times" in agents["ads"].prompt[lang] and "breakdown hour" in agents["ads"].prompt[lang]
    assert "brand_page's best_times" in agents["smm"].prompt["en"]
    assert "breakdown: hour" in (MARKET / "packages" / "marketing-playbook" / "library" / "ads-analysis.md").read_text(encoding="utf-8")


def test_the_demo_report_by_hour_comes_through_the_same_arithmetic():
    out = ads("mock")["ads_report"](breakdown="hour")
    assert out["demo"] is True and contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    b = out["breakdown"]
    assert b["by"] == "hour" and b["segments"][0]["segment"] == "08:00" and b["cheapest_hours"][0]["hour"] == "20:00"
