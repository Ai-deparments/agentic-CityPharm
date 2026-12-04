"""Metricool: the social media planner (`planner`) and its numbers per network (`social`) — demo data, the checks made
before anyone approves a post, Metricool's official API (a fake of it: paths, shapes, the token never shown), and a post
that waits for a person and is scheduled once approved."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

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
TASHKENT = ZoneInfo("Asia/Tashkent")
LATER = (date.today() + timedelta(days=3)).isoformat() + " 19:00"          # a time ahead on any server clock


def tools(mode="mock"):
    return load_python_tools("metricool", "tools.py", mode, MARKET)


@pytest.fixture(autouse=True)
def _company_clock(monkeypatch):
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")


# ------------------------------------------------------------------ demo data and the checks before approval

def test_the_demo_brand_has_three_networks_their_numbers_and_a_calendar():
    mc = tools()
    have = mc["channels"]()
    assert have["demo"] and [c["network"] for c in have["channels"]] == ["instagram", "facebook", "tiktok"]
    ig, tt = mc["post_stats"](days=30), mc["post_stats"](days=30, network="tiktok")
    assert ig["network"] == "instagram" and tt["network"] == "tiktok" and ig["posts"] != tt["posts"]
    assert ig["how_ranked"].startswith("ranked by what people do") and ig["top"] and ig["bottom"]
    assert mc["account_stats"](7, network="fb")["network"] == "facebook"                      # names people use
    assert "not connected to this brand" in mc["account_stats"](7, network="youtube")["error"]
    said = mc["comments"](days=30)
    assert said["count"] >= 5 and all(set(c) == {"post", "post_caption", "text", "date", "likes", "answered"}
                                      for c in said["comments"])                              # never who wrote them
    assert "does not offer this for TikTok" in mc["competitor_posts"]("@rival", network="tiktok")["error"]
    best = mc["best_times"]("instagram", days=7)
    assert len(best["best"]) == 10 and best["best"][0]["score"] >= best["best"][-1]["score"] and best["by_weekday"]
    planned = mc["scheduled_posts"](14)
    assert planned["count"] == 2 and planned["posts"][0]["date"] < planned["posts"][1]["date"]


def test_a_post_is_checked_before_anyone_is_asked_to_approve_it():
    mc = tools()
    check = lambda **kw: mc["schedule_post"](**{"networks": ["instagram"], "date": LATER, "text": "Salom",  # noqa: E731
                                                "media_urls": ["https://cdn.example.com/a.jpg"], "dry_run": True, **kw})
    assert "which networks" in check(networks=[])["error"]
    assert "unknown network 'myspace'" in check(networks=["myspace"])["error"]
    assert "Pinterest board" in check(networks=["pinterest"])["error"]
    assert "YYYY-MM-DD HH:MM" in check(date="tomorrow")["error"]
    assert "has passed" in check(date="2020-01-01 10:00")["error"]
    assert "at most 365 days" in check(date="2031-01-01 10:00")["error"]
    assert "needs a picture or a video" in check(media_urls=[])["error"]
    assert "reel needs a video" in check(kind="reel")["error"]
    assert "only on Instagram and Facebook" in check(networks=["tiktok"], kind="story")["error"]
    assert "https://" in check(media_urls=["http://cdn.example.com/a.jpg"])["error"]
    assert "Instagram allows 2200" in check(text="x" * 2201)["error"]
    assert "30 hashtags" in check(text=" ".join(f"#t{i}" for i in range(31)))["error"]
    assert "Bluesky allows 300" in mc["schedule_post"](["bluesky"], LATER, "x" * 301, dry_run=True)["error"]
    assert "write the post's text" in check(networks=["instagram", "facebook"], text="")["error"]
    assert "YouTube needs the video's title" in check(networks=["youtube"], media_urls=["https://c/v.mp4"])["error"]
    assert "YouTube needs a video" in check(networks=["youtube"], title="Burger")["error"]
    assert "not connected" in check(networks=["youtube"], media_urls=["https://c/v.mp4"], title="Burger")["error"]
    preview = check(networks=["instagram", "facebook"], kind="reel", media_urls=["https://cdn.example.com/v.mp4"],
                    text="Yangi menyu! #burger", ai_generated=True)["preview"]
    when = datetime.strptime(LATER, "%Y-%m-%d %H:%M").strftime("%d.%m.%Y %H:%M")
    assert preview == (f"Schedule a reel — Instagram (@demo_brand), Facebook (Demo Brand), {when} (Asia/Tashkent): "
                       "«Yangi menyu! #burger» (20 characters). Media: 1 (https://cdn.example.com/v.mp4). Labelled as made "
                       "with AI. Metricool publishes it by itself then.")
    assert check(draft=True)["preview"].endswith("Nothing is published.")


def test_a_scheduled_post_shows_in_the_calendar_and_can_be_removed():
    mc = tools()
    done = mc["schedule_post"](["instagram", "facebook"], LATER, "Yangi menyu!", ["https://cdn.example.com/a.jpg"])
    assert done["ok"] and done["demo"] and done["networks"] == ["instagram", "facebook"] and done["date"] == LATER
    planned = {p["id"]: p for p in mc["scheduled_posts"](14)["posts"]}
    assert planned[done["id"]]["text"] == "Yangi menyu!" and mc["scheduled_posts"](14, network="tiktok")["count"] == 0
    assert mc["cancel_post"](done["id"], dry_run=True)["preview"].startswith("Remove a planned post — Instagram, Facebook")
    assert mc["cancel_post"](done["id"])["ok"] and done["id"] not in {p["id"] for p in mc["scheduled_posts"](14)["posts"]}
    assert "no scheduled post" in mc["cancel_post"](done["id"])["error"]


def test_instagram_alone_refuses_other_networks_instead_of_answering_with_instagram():
    ig = load_python_tools("instagram", "tools.py", "mock", MARKET)
    assert "Instagram account only: tiktok" in ig["post_stats"](network="tiktok")["error"]
    assert ig["post_stats"](network="instagram")["posts"] and ig["account_stats"](network="")["account"] == "@demo_brand"
    assert "Instagram account only" in ig["publish_post"]("photo", "https://c/a.jpg", network="facebook")["error"]


# ------------------------------------------------------------------ real mode: Metricool's official API (a fake)

def _stamp(days_ago: float, hour: int, tz: str = "Asia/Tashkent") -> dict:
    moment = (datetime.now(TASHKENT) - timedelta(days=days_ago)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return {"dateTime": moment.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%dT%H:%M:%S"), "timezone": tz}


class FakeMetricool:
    """Answers like app.metricool.com/api for the paths the connector uses (swagger.json); records every call."""

    def __init__(self):
        self.calls, self.token, self.planned = [], "mc-secret-token", []

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        assert url.startswith("https://app.metricool.com/api/")
        path, params = url.split("/api", 1)[1], dict(params or {})
        self.calls.append((method, path, params, json))
        if (headers or {}).get("X-Mc-Auth") != self.token:
            return httpx.Response(401, json={"message": f"Invalid token {headers.get('X-Mc-Auth')}"})
        assert params["userId"] == "42" and (path == "/admin/simpleProfiles" or params["blogId"] == "777")
        recent = datetime.now(timezone.utc) - timedelta(days=1)
        table = {
            ("GET", "/admin/simpleProfiles"): [
                {"id": 1, "label": "Another brand", "instagram": "other"},
                {"id": 777, "label": "Burger Brand", "timezone": "Europe/Madrid", "instagram": "burger_uz", "facebook": "Burger UZ",
                 "facebookPageId": "1001", "tiktok": "burger.uz", "youtube": "UCxyz", "youtubeChannelName": "Burger TV",
                 "twitter": None, "instagramConnectionType": "BUSINESS"}],
            ("GET", "/v2/analytics/posts/instagram"): {"data": [
                {"postId": "p1", "type": "CAROUSEL_ALBUM", "publishedAt": _stamp(2, 12), "url": "https://instagram.com/p/p1",
                 "content": "Menyu", "reach": 1000, "views": 1500, "likes": 50, "comments": 5, "shares": 20, "saved": 30}]},
            ("GET", "/v2/analytics/reels/instagram"): {"data": [
                {"reelId": "r1", "publishedAt": _stamp(1, 19, "Europe/Madrid"), "url": "https://instagram.com/reel/r1",
                 "content": "Oshxona ichidan", "reach": 5000, "views": 9000, "likes": 300, "comments": 12, "shares": 150, "saved": 80}]},
            ("GET", "/v2/analytics/timelines"): {"data": [{"metric": "followers", "values": [
                {"dateTime": "2026-10-27T00:00:00+05:00", "value": 12000}, {"dateTime": "2026-10-28T00:00:00+05:00", "value": 12050}]}]},
            ("GET", "/stats/timeline/yttotalSubscribers"): [["20261027", "900"], ["20261028", "910"]],
            ("GET", "/v2/analytics/posts/youtube"): {"data": []},
            ("GET", "/v2/scheduler/besttimes/instagram"): {"data": [
                {"dayOfWeek": 1, "bestTimesByHour": [{"hourOfDay": 19, "value": 90}, {"hourOfDay": 9, "value": 10}]},
                {"dayOfWeek": 2, "bestTimesByHour": [{"hourOfDay": 12, "value": 70}]}]},
            ("GET", "/actions/normalize/image/url"): f"https://static.metricool.com/copy/{len(self.calls)}",
            ("POST", "/v2/scheduler/posts"): {"data": {"id": 5551, "uuid": "u-1", "providers": [{"network": "instagram", "status": "PENDING"}]}},
            ("GET", "/v2/scheduler/posts"): {"data": self.planned + [
                {"id": 9, "uuid": "u-9", "text": "Old", "publicationDate": _stamp(0.1, 9), "providers": [{"network": "instagram", "status": "PUBLISHED"}]}]},
            ("DELETE", "/v2/scheduler/posts/5551"): {"data": True},
            ("GET", "/v2/inbox/post-comments"): {"data": [
                {"id": "t1", "status": "PENDING", "participants": [{"id": "u9", "name": "Aziza Karimova", "email": "aziza@example.com"}],
                 "root": {"element": {"id": "m1", "owner": {"id": "brand1", "name": "burger_uz"}, "link": "https://instagram.com/p/m1",
                                      "text": "Yangi menyu"}, "id": "c1", "creationDate": recent.strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "owner": "aziza_k", "text": "Narxi qancha?", "comments": [{"id": "c2", "owner": "brand1", "text": "50 000"}]}},
                {"id": "t2", "status": "READ", "participants": [{"id": "u8", "name": "Bekzod"}],
                 "root": {"element": {"id": "m1", "owner": {"id": "brand1"}, "link": "https://instagram.com/p/m1"}, "id": "c3",
                          "creationDate": recent.strftime("%Y-%m-%dT%H:%M:%SZ"), "owner": "bek", "text": "Yetkazib berasizlarmi?"}}]},
            ("GET", "/v2/analytics/competitors/instagram"): {"data": [{"id": "c-77", "screenName": "rival_burger", "followers": 30000}]},
            ("GET", "/v2/analytics/competitors/instagram/c-77/posts"): {"data": [
                {"publishedAt": _stamp(3, 12), "type": "IMAGE", "content": "Aksiya", "likes": 600, "comments": 20}]},
            ("GET", "/v2/analytics/competitors/instagram/c-77/reels"): {"data": [
                {"publishedAt": _stamp(1, 20), "content": "Reel", "likes": 1500, "comments": 40}]},
            ("GET", "/v2/analytics/campaigns/googleads"): {"data": [{"name": "Brand search", "spent": 12.5, "clicks": 300}]},
        }
        if path == "/v2/scheduler/posts" and method == "POST":
            self.planned.append(dict(json, id=5551, uuid="u-1"))
        return httpx.Response(200, json=table[(method, path)])


@pytest.fixture()
def real(monkeypatch):
    fake = FakeMetricool()
    monkeypatch.setattr(httpx, "request", fake.request)
    for k, v in {"METRICOOL_USER_TOKEN": "mc-secret-token", "METRICOOL_USER_ID": "42", "METRICOOL_BLOG_ID": "777"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("METRICOOL_NETWORK", raising=False)
    return fake


def test_real_mode_reads_the_brand_its_networks_and_their_numbers(real):
    mc = tools("real")
    have = mc["channels"]()
    assert have["brand"] == "Burger Brand" and have["timezone"] == "Asia/Tashkent" and have["brand_timezone"] == "Europe/Madrid"
    assert have["channels"] == [{"network": "instagram", "account": "@burger_uz"}, {"network": "facebook", "account": "Burger UZ"},
                                {"network": "tiktok", "account": "@burger.uz"}, {"network": "youtube", "account": "Burger TV"}]
    stats = mc["post_stats"](days=7)
    reel, carousel = stats["posts"]
    assert (reel["id"], reel["type"], reel["shares"], reel["saves"]) == ("r1", "reel", 150, 80)
    assert reel["date"].endswith("19:00")                       # Madrid's time read on the company's clock (Tashkent)
    assert (carousel["type"], carousel["reach"]) == ("carousel", 1000) and stats["top"][0]["id"] == "r1" and stats["as_of"]
    acc = mc["account_stats"](days=7)
    assert acc["followers"] == 12050 and acc["totals"]["reach"] == 6000 and acc["other_networks"] == ["facebook", "tiktok", "youtube"]
    timeline = next(p for m, path, p, _ in real.calls if path == "/v2/analytics/timelines")
    assert timeline["subject"] == "account" and timeline["metric"] == "followers" and timeline["from"].endswith("+05:00")
    assert mc["account_stats"](days=7, network="youtube")["followers"] == 910                  # the older /stats timeline
    sunday = mc["best_times"]("instagram", days=7)["best"][0]
    assert (sunday["weekday"], sunday["hour"], sunday["score"]) == ("Sunday", "19:00", 90)     # Metricool's 1 = Sunday
    rival = mc["competitor_posts"]("@rival_burger")
    assert rival["followers"] == 30000 and len(rival["recent"]) == 2 and rival["top"][0]["caption"] == "Reel"
    assert "Added now: rival_burger" in mc["competitor_posts"]("@unknown_brand")["error"]


def test_comments_come_from_metricools_inbox_without_their_authors(real):
    said = tools("real")["comments"](days=7)
    assert said["count"] == 2 and said["unanswered"] == 1
    assert {c["text"]: c["answered"] for c in said["comments"]} == {"Narxi qancha?": True, "Yetkazib berasizlarmi?": False}
    shown = json.dumps(said, ensure_ascii=False)
    assert not any(who in shown for who in ("Aziza", "aziza", "Bekzod", "bek\"", "u9"))
    assert next(p for m, path, p, _ in real.calls if path == "/v2/inbox/post-comments")["provider"] == "INSTAGRAMBUSINESS"


def test_real_mode_schedules_the_exact_post_from_metricools_copy_of_the_media(real):
    mc = tools("real")
    done = mc["schedule_post"](["instagram", "facebook"], LATER, "Yangi menyu! #burger", ["https://cdn.example.com/v.mp4"],
                               "reel", first_comment="Manzil profilda", ai_generated=True)
    assert done["ok"] and done["id"] == "5551" and "demo" not in done
    normalize = [p for m, path, p, _ in real.calls if path == "/actions/normalize/image/url"]
    assert [p["url"] for p in normalize] == ["https://cdn.example.com/v.mp4"]
    body = next(b for m, path, p, b in real.calls if (m, path) == ("POST", "/v2/scheduler/posts"))
    assert body["providers"] == [{"network": "instagram"}, {"network": "facebook"}] and body["autoPublish"] is True
    assert body["publicationDate"] == {"dateTime": LATER.replace(" ", "T") + ":00", "timezone": "Asia/Tashkent"}
    assert body["media"][0].startswith("https://static.metricool.com/copy/") and body["text"] == "Yangi menyu! #burger"
    assert body["instagramData"] == {"type": "REEL", "isAiGenerated": True, "showReelOnFeed": True}
    assert body["facebookData"] == {"type": "REEL"} and body["firstCommentText"] == "Manzil profilda" and body["draft"] is False
    planned = mc["scheduled_posts"](14)
    assert [p["id"] for p in planned["posts"]] == ["5551"]                                     # the published one is left out
    assert planned["posts"][0]["networks"] == ["instagram", "facebook"] and planned["posts"][0]["kind"] == "reel"
    assert mc["cancel_post"]("5551", dry_run=True)["preview"].startswith("Remove a planned post — Instagram, Facebook")
    assert mc["cancel_post"]("5551")["ok"] and ("DELETE", "/v2/scheduler/posts/5551") in {(m, path) for m, path, *_ in real.calls}
    assert "not connected" in mc["schedule_post"](["linkedin"], LATER, "x", dry_run=True)["error"]


def test_the_token_never_shows_and_explore_reads_only_this_brand(real):
    real.token = "a-different-token"                                    # Metricool refuses ours and echoes it back
    wrong = tools("real")["channels"]()
    assert "refused the API token" in wrong["error"] and "mc-secret-token" not in json.dumps(wrong)
    real.token = "mc-secret-token"
    mc = tools("real")
    ads = mc["explore"]("ads_campaigns", {"platform": "googleads", "from": "2026-10-01T00:00:00", "to": "2026-10-28T23:59:59"})
    assert ads["data"]["data"][0]["name"] == "Brand search"
    assert "must be one of" in mc["explore"]("ads_campaigns", {"platform": "linkedinads"})["error"]
    assert "cannot be used here" in mc["explore"]("posts", {"network": "instagram", "userId": "1"})["error"]
    assert tools()["explore"]("posts", {"network": "instagram"})["error"].startswith("Metricool is in demo mode")


# ------------------------------------------------------------------ in a company: the plan and an approved post

def company(tmp_path, script, social="instagram"):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food", "language": "uz"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"] = {k: v for k, v in cfg["connectors"].items() if k not in ("social", "planner")}
    cfg["connectors"]["social"] = {"use": social, "mode": "mock"}
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    told = []
    engine = Engine(org, ScriptedLLM(script), Store(), notifier=lambda to, text: told.append((to, text)), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine, told, plan


def test_the_planner_comes_from_metricool_and_everything_can_come_from_it(tmp_path):
    *_, plan = company(tmp_path, [])
    assert (plan.connectors["social"].connector, plan.connectors["planner"].connector) == ("instagram", "metricool")
    assert plan.connectors["planner"].mode == "mock"                                            # demo until it is connected
    assert {"planner:schedule_post", "planner:best_times", "social:comments"} <= set(plan.agents["marketing.smm"].tools)
    assert "planner:scheduled_posts" in plan.agents["marketing.head"].tools
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"] = {k: v for k, v in cfg["connectors"].items() if k not in ("social", "planner")}
    cfg["connectors"]["social"] = {"use": "metricool", "mode": "mock"}                        # one system for both
    only = resolve(cat, CompanyConfig(**cfg))
    assert only.ok, only.errors
    assert only.connectors["planner"].connector == "metricool" and only.connectors["social"].connector == "metricool"
    assert {"social:comments", "social:publish_post", "social:competitor_posts"} <= set(only.agents["marketing.smm"].tools
                                                                                        + only.agents["marketing.analytics"].tools)


def test_a_planned_post_waits_for_a_person_and_is_scheduled_once_approved(tmp_path):
    post = {"networks": ["instagram", "facebook"], "date": LATER, "text": "Juma kuni yangi burger 🍔",
            "media_urls": ["https://cdn.example.com/burger.jpg"], "ai_generated": True}
    api, engine, told, _ = company(tmp_path, [{"tool": "planner:schedule_post", "input": post}, "Tasdiqqa yubordim."])
    owner = api.person(telegram_id=OWNER)
    turn = api.ask("main", "Juma uchun postni rejalashtir", person=owner, agent="marketing.smm")
    assert turn.text == "Tasdiqqa yubordim."
    result = engine.llm.calls[-1]["messages"][-1]["content"][0]["content"]
    assert '"needs_approval"' in result
    (to, text), = told
    when = datetime.strptime(LATER, "%Y-%m-%d %H:%M").strftime("%d.%m.%Y %H:%M")
    assert to == str(OWNER) and f"Rejalashtirish (post) — Instagram (@demo_brand), Facebook (Demo Brand), {when}" in text
    assert "AI bilan yasalgan" in text
    planner = engine.connector_tools["planner"]
    assert [p["id"] for p in planner["scheduled_posts"](14)["posts"]] == ["demo-plan-1", "demo-plan-2"]   # nothing yet
    waiting, = engine.store.pending_approvals()
    assert waiting["action"] == "planner:schedule_post"
    out = api.decide("main", owner, waiting["id"], True)
    assert out.startswith(f"#{waiting['id']} tasdiqlandi.") and f"Rejalashtirildi: Instagram, Facebook, {when}." in out
    assert "Juma kuni yangi burger 🍔" in {p["text"] for p in planner["scheduled_posts"](14)["posts"]}
    with pytest.raises(FrontError):                                                       # it runs once
        api.decide("main", owner, waiting["id"], True)
