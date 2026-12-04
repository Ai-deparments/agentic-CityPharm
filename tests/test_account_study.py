"""What works on one brand's Instagram account, from its own history (agentco/apps/marketing/study.py; brand_page
contract's account_study; the owner, 2026-11-16: «Instagram content planner … instagram alogirtmini o'rganib borsin
o'sha account uchun qanday ishlayotganini, iloji bo'richa boshida to'liq analiz qilib olsin»): its history read once a
year back, then each hour; the formats, hours, topics and captions that reach more people than its usual post, the
signals its best posts had more of, month by month, promoted and planned posts — findings only with their numbers."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from agentco import contracts
from agentco.apps.marketing.models import MarketingDay, MarketingPost
from agentco.apps.marketing.study import study
from agentco.catalog import load_catalog
from agentco.runtime import clock
from agentco.runtime.connectors import load_python_tools
from test_auth import site  # noqa: F401 (a fixture)

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def post(n, kind, reach, days_ago, hour=19, caption="Yangi to'plam", shares=None, saves=None, watch=None, link=None):
    at = (NOW - timedelta(days=days_ago)).replace(hour=hour - 5)                 # 19:00 in Tashkent
    shares = reach // 50 if shares is None else shares
    saves = reach // 80 if saves is None else saves
    return {"brand": "Alfa", "media_id": str(1000 + n), "posted_at": at, "kind": kind, "caption": caption,
            "link": link or f"https://www.instagram.com/p/CODE{n:03d}/", "reach": reach, "views": reach * 2,
            "likes": reach // 20, "comments": reach // 200, "shares": shares, "saves": saves,
            "watch_s": watch if kind == "reel" else None, "score": (shares * 4 + saves * 3) / max(reach, 1) * 100,
            "read_at": NOW}


def local(when):
    return clock.local(when)


def history():
    """Twelve reels that reach far (shared a lot), twelve photos that do not, at two hours, over five months."""
    rows = [post(n, "reel", 3000 + n * 10, n * 5, hour=19, caption="Qanday surtish kerak? Izohda yozing", watch=8.0,
                 shares=90) for n in range(12)]
    rows += [post(100 + n, "photo", 900 + n * 10, n * 5 + 2, hour=10, caption="Yangi to'plam #aksiya #chegirma",
                  shares=3) for n in range(12)]
    return rows


def test_the_study_says_what_reaches_people_on_this_account_with_the_numbers_it_rests_on():
    days = [{"day": (NOW - timedelta(days=d)).date(), "followers": 5000, "reach": 0, "new_followers": 3} for d in range(60)]
    out = study("Alfa", history(), local, days=days, followers=5000, promoted_ids=["1003", "CODE105"],
                planned=[{"status": "published", "link": "https://www.instagram.com/p/CODE004/"},
                         {"status": "scheduled", "link": None}])
    assert out["posts"] == 24 and out["usual_post"]["median_reach"] == 2005.0
    formats = {r["group"]: r for r in out["formats"]}
    assert formats["reel"]["lift"] > 1.5 and formats["photo"]["lift"] < 0.5 and formats["reel"]["median_watch_s"] == 8.0
    assert sorted(r["posts"] for r in out["hours"]) == [12, 12]                   # two hours, on the company's clock
    assert out["signals"]["signals"][0]["signal"] == "shares per 100 reached"      # what reach answered here
    assert [p["link"] for p in out["promoted"]] == ["https://www.instagram.com/p/CODE105/",
                                                     "https://www.instagram.com/p/CODE003/"]   # by share code and by id
    assert out["planned"] == {"published": 1, "found": 1, "median_reach": 3040.0}
    assert out["months"][-1]["followers_gained"] is not None
    text = " ".join(out["findings"])
    assert "Reels reach" in text and "Photos reach less" in text and "shares per 100 reached" in text
    assert "posts at " in text.lower() and "captions with a question to the reader reach" in text.lower()
    assert all(any(ch.isdigit() for ch in f) for f in out["findings"])          # every finding with its numbers
    assert "guess" not in text                                                   # enough posts: not called a guess


def test_few_posts_are_said_to_be_a_guess_and_none_says_nothing_is_kept():
    few = study("Alfa", history()[:2] + history()[12:14], local)
    assert few["signals"] is None and "guess" in few["findings"][-1]
    assert study("Alfa", [], local)["notes"][0].startswith("no post of this account is kept yet")


def test_an_agent_reads_the_study_of_the_brand_from_the_companys_copy(site, monkeypatch):  # noqa: F811
    _, engine, _ = site
    tools = load_python_tools("marketing-page", "tools.py", "real", MARKET, store=engine.store)
    assert tools["account_study"]()["unavailable"] is True                       # nothing kept yet
    now = datetime.now(timezone.utc)
    with engine.store.using():
        for name, followers in (("Alfa", 5000), ("Beta", 300)):
            engine.store.manager(MarketingDay).put([{"brand": name, "account": f"@{name.lower()}_official",
                                                     "day": clock.company_date(), "followers": followers, "posts_total": 30,
                                                     "reach": 100, "new_followers": 2, "totals": {}, "audience": None,
                                                     "read_at": now}])
        engine.store.manager(MarketingPost).put([dict(p, posted_at=now - (NOW - p["posted_at"])) for p in history()])
        from agentco.apps.operations.models import Approval
        made = engine.store.manager(Approval).ask("marketing.ads", "marketing.head", "ads:create_campaign", 0, "test",
                                                  payload=json.dumps({"tool": "ads:create_campaign", "args": {
                                                      "brand": "alfa", "post_id": "https://www.instagram.com/reel/CODE002/"}}))
        engine.store.manager(Approval).filter(id=made).update(status="done")
    assert "name a brand" in tools["account_study"]()["note"]                    # two brands: each studied on its own
    out = tools["account_study"](brand="@alfa_official")
    assert contracts.problems(contracts.tool("brand_page", "account_study").returns, out) == []
    assert out["brand"] == "Alfa" and out["posts"] == 24 and out["account"] == "@alfa_official" and out["as_of"]
    assert [p["link"] for p in out["promoted"]] == ["https://www.instagram.com/p/CODE002/"]   # what the targetologist promoted
    assert out["usual_post"]["reach_per_follower"] == round(2005 / 5000, 2) and out["findings"]
    assert "no brand «Delta»" in tools["account_study"](brand="Delta")["error"]
    demo = load_python_tools("marketing-page", "tools.py", "mock", MARKET)["account_study"]()
    assert demo["demo"] is True and contracts.problems(contracts.tool("brand_page", "account_study").returns, demo) == []


def test_the_content_planner_and_the_team_have_the_study():
    cat = load_catalog(MARKET)
    holders = {a.id for a in cat.departments["marketing"].agents if "brand_page:account_study" in a.tools}
    assert {"smm", "head", "ads", "analytics", "copywriter"} <= holders
    smm = next(a for a in cat.departments["marketing"].agents if a.id == "smm")
    assert "account_study" in smm.prompt["en"] and "account_study" in smm.prompt["uz"]


def test_the_history_is_read_page_by_page_once(monkeypatch):
    """post_stats reads past one page (Meta's cursor) up to its limit and stops at the first post older than `days`."""
    today = datetime.now(timezone.utc)

    def media(n, ago):
        return {"id": f"m{n}", "caption": f"post {n}", "media_type": "VIDEO", "media_product_type": "REELS",
                "timestamp": (today - timedelta(days=ago)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                "permalink": f"https://www.instagram.com/reel/m{n}/", "like_count": 5, "comments_count": 1}
    pages = {"": ([media(1, 1), media(2, 100)], "A1"), "A1": ([media(3, 200), media(4, 400)], "A2")}
    asked = []

    def get(url, params=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(params or {})
        if path.endswith("/insights"):
            return httpx.Response(200, json={"data": [{"name": "reach", "values": [{"value": 100}]}]})
        asked.append(p.get("after", ""))
        data, after = pages[p.get("after", "")]
        return httpx.Response(200, json={"data": data, "paging": {"cursors": {"after": after}}})
    monkeypatch.setattr(httpx, "get", get)
    for k, v in {"META_SYSTEM_USER_TOKEN": "EAAsecret", "META_IG_USER_ID": "1789"}.items():
        monkeypatch.setenv(k, v)
    for k in ("META_BRANDS", "META_API_VERSION"):
        monkeypatch.delenv(k, raising=False)
    ig = load_python_tools("instagram", "tools.py", "real", MARKET)
    got = ig["post_stats"](days=365, limit=200)
    assert [r["id"] for r in got["posts"]] == ["m1", "m2", "m3"] and asked == ["", "A1"]   # stopped at 400 days ago
    assert "more_in_period" not in got                                                     # the whole year was read
    asked.clear()
    cut = ig["post_stats"](days=365, limit=2)
    assert [r["id"] for r in cut["posts"]] == ["m1", "m2"] and asked == [""]
    assert cut["more_in_period"] is True and "limit=" in cut["note"]   # 2026-11-25: never a period's best from its newest
    assert "more_in_period" not in ig["post_stats"](days=50, limit=2)  # m3 is older than 50 days: the period was all read
