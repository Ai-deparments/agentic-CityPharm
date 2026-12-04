"""The Marketing pages (docs/marketing.md → Marketing pages): the runtime's thread keeps each brand's Instagram (a day's
reading, the days before it, the recent posts, the competitors, the Direct conversations) through the company's social
connector, never from a demo one and never with a customer's name; the pages read that copy one brand at a time for
marketing.view and never call Meta."""

from __future__ import annotations

import json
from datetime import timedelta

from agentco.apps.marketing.models import MarketingDay, MarketingPost, MarketingRival, MarketingSync, MarketingThread
from agentco.apps.marketing.sync import brands, competitors, marketing_tick
from agentco.apps.marketing.topics import topics_of
from agentco.apps.pages.services.marketing import back_count
from agentco.runtime import clock
from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in

ENV = {"META_BRANDS": json.dumps({"alfa": {"name": "Alfa", "ig_user_id": "1", "competitors": ["rival_one", "@rival_two"]},
                                  "beta": {"name": "Beta", "ig_user_id": "2"}, "gamma": {"name": "Gamma", "ig_user_id": "3"}})}


class FakeEngine:
    """What marketing_tick uses of the runtime's engine: its store and the social connector's tools."""

    def __init__(self, store, social):
        self.store, self.social = store, social

    def _impl(self, cap):
        return self.social if cap == "social" else {}


def stamp(**ago):
    return (clock.company_now() - timedelta(**ago)).strftime("%Y-%m-%d %H:%M")


def social(demo=False, failing=("Gamma",), asked=None):
    def account_stats(days=7, audience=False, network="", brand=""):
        if brand in failing:
            return {"error": f"Instagram ({brand}) is not connected yet: IG_TOKEN_GAMMA missing in .env"}
        out = {"account": f"@{brand.lower()}_official", "followers": 1000 if brand == "Alfa" else 300, "posts_total": 10,
               "days": days, "totals": {"reach": 700, "profile_views": 20, "total_interactions": 50},
               "audience": {"gender": [["F", 80], ["M", 20]], "unit": "% of followers"} if audience else None}
        return dict(out, demo=True) if demo else out

    def account_days(days=30, network="", brand=""):
        today = clock.company_date()
        rows = [{"day": (today - timedelta(days=n)).isoformat(), "reach": 100 * n, "new_followers": n} for n in (3, 2, 1)]
        return {"account": f"@{brand.lower()}_official", "followers": 1000, "days": rows,
                "totals": {"reach": 450, "views": 2400, "new_followers": 6}}

    def post_stats(days=30, limit=25, network="", brand=""):
        return {"posts": [{"id": f"{brand}-m1", "date": stamp(days=2), "type": "reel", "caption": "Kipriklar sirlari: tush",
                           "link": "https://instagram.com/p/x", "reach": 500, "views": 900, "likes": 20, "comments": 2,
                           "shares": 9, "saves": 4, "watch_s": 7.5, "score": 6.1}]}

    def competitor_posts(username, limit=12, network="", brand="", days=0):
        if asked is not None:
            asked.append(username)
        if username == "rival_two":
            return {"error": "the company's Meta token cannot read other accounts: business discovery needs instagram_basic"}
        return {"account": f"@{username}", "followers": 2500, "posts_total": 90,
                "recent": [{"date": stamp(days=28)[:10], "type": "reel", "caption": "Atirni qayerga sepish kerak",
                            "likes": 340, "comments": 9, "link": "https://instagram.com/p/r1"},
                           {"date": stamp(days=29)[:10], "type": "photo", "caption": "Tush va kipriklar", "likes": 120,
                            "comments": 3, "link": "https://instagram.com/p/r2"}]}

    def direct_messages(days=7, waiting_only=False, limit=20, brand=""):
        at = stamp(hours=2)
        return {"days": days, "count": 1, "waiting": 1, "conversations": [
            {"customer": "#1", "ref": f"ref-{brand.lower()}", "last_at": at, "waiting": brand == "Alfa", "window_open": True,
             "messages": [{"from": "customer", "at": at, "text": "Narxi qancha?"}]}]}

    return {"account_stats": account_stats, "account_days": account_days, "post_stats": post_stats,
            "competitor_posts": competitor_posts, "direct_messages": direct_messages}


def counted(store, model):
    with store.using():
        return store.manager(model).count()


def test_the_brands_their_competitors_and_the_topics_of_a_post():
    assert brands(ENV) == ["Alfa", "Beta", "Gamma"]
    assert brands({}) == [""] and brands({"META_BRANDS": "not json"}) == [""]
    assert competitors(ENV) == {"Alfa": ["rival_one", "rival_two"], "Beta": [], "Gamma": []}
    assert competitors({"MARKETING_COMPETITORS": "@a, b"}) == {"": ["a", "b"]}
    assert topics_of("Tush surtsangiz kipriklar yopishib qoladimi? 4 ta sir") == ["Maslahat va usul", "Kiprik va tush"]
    assert topics_of("Qurilish materiallari") == ["Remont va obyekt"] and topics_of("Salom!") == ["Boshqa"]


def test_a_brand_added_since_the_last_reading_makes_it_due():
    from agentco.apps.marketing.sync import due
    now = clock.company_now()
    state = {"last_run_at": now, "ok": True, "counts": {"brands": 2, "names": ["Alfa", "Beta"]}}
    assert not due(state, now + timedelta(minutes=5), ["Alfa", "Beta"]) and not due(state, now, ["Alfa"])
    assert due(state, now + timedelta(minutes=5), ["Alfa", "Beta", "Delta"])
    old = {"last_run_at": now, "ok": True, "counts": {"brands": 6}}                 # kept before the names were
    assert due(old, now, [""]) and not due(old, now, ["a", "b", "c", "d", "e", "f"])
    assert not due({"last_run_at": now, "ok": False, "counts": None}, now, ["Alfa"])   # never a read every minute


def test_followers_are_counted_back_from_the_day_read():
    rows = [{"day": 1, "followers": None, "new_followers": 5}, {"day": 2, "followers": None, "new_followers": 10},
            {"day": 3, "followers": 1000, "new_followers": 3}]
    assert [(r["followers"], r["measured"]) for r in back_count(rows, 1000)] == [(987, False), (997, False), (1000, True)]


def test_the_thread_keeps_every_brand_that_answers_and_names_the_one_that_did_not(site):  # noqa: F811
    _, engine, _ = site
    now = clock.company_now()
    asked = []
    line = marketing_tick(FakeEngine(engine.store, social(asked=asked)), now, ENV)
    assert line.startswith("marketing: 2/3 brand(s) read, 2 posts, 2 Direct conversations") and "not read: Gamma" in line
    assert counted(engine.store, MarketingDay) == 2 * 4                 # today read, and the three days before it
    assert (counted(engine.store, MarketingPost), counted(engine.store, MarketingThread)) == (2, 2)
    assert counted(engine.store, MarketingRival) == 2 and asked == ["rival_one", "rival_two"]
    with engine.store.using():
        state = engine.store.manager(MarketingSync).state()
    assert state["ok"] is True and state["counts"]["failed"] == ["Gamma"]
    assert marketing_tick(FakeEngine(engine.store, social()), now + timedelta(minutes=30), ENV) is None     # not due yet
    asked.clear()
    assert marketing_tick(FakeEngine(engine.store, social(asked=asked)), now + timedelta(minutes=61), ENV)  # an hour on
    assert counted(engine.store, MarketingDay) == 8 and asked == ["rival_two"]   # one read well today is not asked again


def test_competitors_are_read_60_days_back_once_then_daily_from_their_newest_post(site):  # noqa: F811
    """The owner, 2026-11-16: «Birinchi boshida 60 kun ichidagisini qilsin, keyin harkuni vaqtiga qarab chiqargani yoki
    yo'qligi qarab ko'rib solib ketsin»: a competitor is read RIVAL_DAYS back the first time, then each day from its
    newest kept post, the new posts added to the kept ones (one a link, the newest numbers), nothing older than
    RIVAL_DAYS kept; our own posts are read RIVAL_DAYS back once too, then as before."""
    from agentco.apps.marketing.sync import RIVAL_DAYS, STUDY_DAYS, STUDY_POSTS, rival_days, rival_row
    _, engine, _ = site
    now = clock.company_now()
    fns, asked, read = social(), [], []
    fresh = {"posts": [{"date": stamp(days=3)[:10], "caption": "Tush va kipriklar", "likes": 10, "link": "https://p/1"},
                       {"date": stamp(days=30)[:10], "caption": "Atir sepish", "likes": 5, "link": "https://p/2"},
                       {"date": stamp(days=59)[:10], "caption": "Aksiya", "likes": 7, "link": "https://p/3"}]}

    def competitor_posts(username, limit=12, network="", brand="", days=0):
        asked.append((username, days))
        return {"account": f"@{username}", "followers": 2500, "posts_total": 90, "recent": list(fresh["posts"])}
    own = fns["post_stats"]

    def post_stats(days=30, limit=25, network="", brand=""):
        read.append((brand, days, limit))
        return own(days=days, limit=limit, brand=brand)
    fns.update(competitor_posts=competitor_posts, post_stats=post_stats)
    assert marketing_tick(FakeEngine(engine.store, fns), now, ENV)
    assert asked == [("rival_one", RIVAL_DAYS), ("rival_two", RIVAL_DAYS)]           # the first time: 60 days back
    assert ("Alfa", STUDY_DAYS, STUDY_POSTS) in read                                # ours: its history, once
    with engine.store.using():
        state = engine.store.manager(MarketingSync).state()
        assert len(engine.store.manager(MarketingRival).of_brand("Alfa")[0]["posts"]) == 3
    assert state["counts"]["rivals_back"] == ["Alfa|rival_one", "Alfa|rival_two"] and "Alfa" in state["counts"]["study_back"]
    asked.clear()
    read.clear()
    fresh["posts"] = [{"date": stamp(hours=1)[:10], "caption": "Yangi reels", "likes": 1, "link": "https://p/9"},
                      {"date": stamp(days=3)[:10], "caption": "Tush va kipriklar", "likes": 99, "link": "https://p/1"}]
    assert marketing_tick(FakeEngine(engine.store, fns), now + timedelta(hours=21), ENV)
    assert [u for u, _ in asked] == ["rival_one", "rival_two"] and all(1 < d < 7 for _, d in asked)   # since the newest
    assert ("Alfa", 30, 25) in read and not [r for r in read if r[0] == "Alfa" and r[1] == STUDY_DAYS]
    with engine.store.using():
        kept = {r["username"]: r["posts"] for r in engine.store.manager(MarketingRival).of_brand("Alfa")}
    assert [p["link"] for p in kept["rival_one"]] == ["https://p/9", "https://p/1", "https://p/2", "https://p/3"]
    assert kept["rival_one"][1]["likes"] == 99                                       # the newest numbers, kept once
    old = [{"date": stamp(days=RIVAL_DAYS + 2)[:10], "link": "https://p/old"},
           {"date": stamp(days=2)[:10], "link": "https://p/x"}]
    assert [p["link"] for p in rival_row("Alfa", "r", {"recent": []}, now, old)["posts"]] == ["https://p/x"]   # 60 days
    failed = rival_row("Alfa", "r", {"error": "limit"}, now, old)
    assert failed["error"] == "limit" and [p["link"] for p in failed["posts"]] == ["https://p/x"]    # a failure keeps them
    assert rival_days([], now) == RIVAL_DAYS and rival_days([{"date": stamp(days=200)[:10]}], now) == RIVAL_DAYS
    assert rival_days([{"date": stamp(hours=1)[:10]}], now) == 2


def test_a_competitor_read_today_before_the_60_days_were_is_read_back_at_once(site):  # noqa: F811
    """A competitor kept from before (its last 25 posts, read today) is read RIVAL_DAYS back at the next beat, not a
    day later; then, read back and fresh, it waits for tomorrow as before."""
    from agentco.apps.marketing.sync import RIVAL_DAYS
    _, engine, _ = site
    now = clock.company_now()
    with engine.store.using():
        engine.store.manager(MarketingRival).put([{"brand": "Alfa", "username": "rival_one", "followers": 10,
                                                   "posts_total": 5, "posts": [], "error": None, "read_at": now}])
    fns, asked = social(), []

    def competitor_posts(username, limit=12, network="", brand="", days=0):
        asked.append((username, days))
        return {"account": f"@{username}", "followers": 2500, "posts_total": 90, "recent": []}
    fns["competitor_posts"] = competitor_posts
    assert marketing_tick(FakeEngine(engine.store, fns), now, ENV)
    assert ("rival_one", RIVAL_DAYS) in asked                                       # fresh, but never read back: now
    asked.clear()
    assert marketing_tick(FakeEngine(engine.store, fns), now + timedelta(minutes=61), ENV)
    assert asked == []                                                              # read back and fresh: tomorrow


def test_the_topics_compare_ours_and_theirs_over_the_same_60_days():
    from agentco.apps.pages.services.marketing import Marketing
    today = clock.company_date()
    last = {"account": "@alfa", "followers": 10}
    ours = [{"caption": "Tush va kipriklar"}]
    theirs = [{"username": "rival", "followers": 50, "error": None, "posts": [
        {"date": (today - timedelta(days=10)).isoformat(), "caption": "Tush va kipriklar"},
        {"date": (today - timedelta(days=70)).isoformat(), "caption": "Atir sepish"}]}]
    c = Marketing._competition("Alfa", last, ours, theirs, today - timedelta(days=59))
    assert c["topics"] == [{"topic": "Kiprik va tush", "ours": 1, "theirs": 1}] and c["missing"] == [] and c["days"] == 60


def test_a_demo_connector_is_never_kept(site):  # noqa: F811
    _, engine, _ = site
    assert marketing_tick(FakeEngine(engine.store, social(demo=True)), clock.company_now(), ENV) is None
    assert counted(engine.store, MarketingDay) == 0
    assert marketing_tick(FakeEngine(engine.store, {}), clock.company_now(), ENV) is None        # no social system


def brands_now(tmp_path, env=None):
    """The company's .env as Marketing → Connections → Brands writes it: the brands the pages show."""
    from agentco.envfile import write_env
    write_env(tmp_path / "client-demo" / ".env", {"META_SYSTEM_USER_TOKEN": "t" * 30, **(env or ENV)})


def test_the_analytics_show_one_brand_as_the_instagram_page_does(site, tmp_path):  # noqa: F811
    server, engine, _ = site
    marketing_tick(FakeEngine(engine.store, social()), clock.company_now(), ENV)
    brands_now(tmp_path)
    owner = signed_in(server, engine, "egasi", "owner")
    status, page, _ = owner.call("GET", "/api/marketing/analytics")
    assert status == 200, page
    assert page["brands"] == ["Alfa", "Beta", "Gamma"] and page["brand"] == "Alfa"  # most followers first; Gamma not read
    t = page["tiles"]
    assert (t["followers"], t["new_followers"], t["reach"], t["views"], t["avg_likes"], t["reels_watch"]) == (1000, 6, 450, 2400, 20, 7.5)
    assert [p["value"] for p in page["followers_days"]] == [997, 999, 1000, 1000]   # each day's end, back from today
    assert [p["value"] for p in page["reach_days"]] == [300, 200, 100, 700]
    assert page["posts"][0]["value"] == 20 and page["reels"][0]["value"] == 8 and page["months"][0]["followers"] == 1000
    c = page["competition"]
    assert [(a["username"], a["ours"]) for a in c["accounts"]] == [("rival_one", False), ("alfa_official", True)]
    assert c["failed"][0]["username"] == "rival_two" and "Atir va hid" in c["missing"]
    assert c["gaps"][0]["username"] == "rival_one" and c["gaps"][0]["topic"] == "Atir va hid"
    assert {"topic": "Kiprik va tush", "ours": 1, "theirs": 1} in c["topics"]
    beta = owner.call("GET", "/api/marketing/analytics?brand=Beta")[1]
    assert beta["brand"] == "Beta" and beta["tiles"]["account"] == "@beta_official"
    assert beta["competition"] == {"listed": False, "accounts": [], "topics": [], "missing": [], "gaps": [], "failed": []}
    assert owner.call("GET", "/api/marketing/nothing")[0] == 404


def test_the_messages_show_one_brand_waiting_first_without_a_name(site, tmp_path):  # noqa: F811
    server, engine, _ = site
    marketing_tick(FakeEngine(engine.store, social()), clock.company_now(), ENV)
    brands_now(tmp_path)
    owner = signed_in(server, engine, "egasi", "owner")
    status, msgs, _ = owner.call("GET", "/api/marketing/messages")
    assert status == 200, msgs
    assert msgs["brand"] == "Alfa" and msgs["totals"] == {"threads": 1, "waiting": 1, "window_open": 1}
    assert msgs["threads"][0]["customer"] == "#ref-al" and msgs["threads"][0]["messages"][0]["text"] == "Narxi qancha?"
    beta = owner.call("GET", "/api/marketing/messages?brand=Beta")[1]
    assert [t["waiting"] for t in beta["threads"]] == [False]
    assert owner.call("GET", "/api/marketing/messages?brand=Beta&waiting=1")[1]["threads"] == []


def test_a_brand_added_is_read_at_once_and_a_brand_removed_is_no_longer_shown(site):  # noqa: F811
    _, engine, _ = site
    now = clock.company_now()
    assert marketing_tick(FakeEngine(engine.store, social()), now, ENV)
    assert marketing_tick(FakeEngine(engine.store, social()), now + timedelta(minutes=5), ENV) is None   # not due
    more = json.loads(ENV["META_BRANDS"])
    more["delta"] = {"name": "Delta", "ig_user_id": "4"}
    more["omega"] = {"name": "Omega", "ad_account_id": "9"}                    # its ads alone: Instagram never asked
    added = {"META_BRANDS": json.dumps(more)}
    line = marketing_tick(FakeEngine(engine.store, social()), now + timedelta(minutes=6), added)
    assert line and line.startswith("marketing: 3/4 brand(s) read")             # Delta read at once, Gamma still failing
    with engine.store.using():
        assert engine.store.manager(MarketingDay).filter(brand="Delta").exists()
        assert not engine.store.manager(MarketingDay).filter(brand="Omega").exists()
    assert marketing_tick(FakeEngine(engine.store, social()), now + timedelta(minutes=7), added) is None
    assert marketing_tick(FakeEngine(engine.store, social()), now + timedelta(hours=2), {}) is None   # no brand: not read


def test_a_brand_saved_or_a_system_switched_to_real_is_read_within_a_minute(site):  # noqa: F811
    """Saving a brand (its IDs, its tokens) or switching Instagram from demo to its real data reads again at the next
    beat, not an hour later; a demo system is asked again every beat (it costs nothing) and nothing of it is kept."""
    from agentco.apps.marketing.sync import due, setup_of
    _, engine, _ = site
    now = clock.company_now()
    assert marketing_tick(FakeEngine(engine.store, social()), now, ENV)
    assert marketing_tick(FakeEngine(engine.store, social()), now + timedelta(minutes=5), ENV) is None   # not due yet
    saved = json.loads(ENV["META_BRANDS"])
    saved["alfa"]["page_id"] = "999"                                               # a brand saved on the page
    assert marketing_tick(FakeEngine(engine.store, social()), now + timedelta(minutes=6), {"META_BRANDS": json.dumps(saved)})
    later = now + timedelta(hours=2)
    assert marketing_tick(FakeEngine(engine.store, social(demo=True)), later, ENV) is None       # Instagram in demo
    with engine.store.using():
        assert engine.store.manager(MarketingSync).state()["counts"]["demo"] is True
    assert marketing_tick(FakeEngine(engine.store, social()), later + timedelta(minutes=1), ENV)  # real now: read at once
    token = {**ENV, "IG_TOKEN_X": "a"}
    assert setup_of(ENV) == setup_of(dict(ENV)) and setup_of({**ENV, "META_SYSTEM_USER_TOKEN": "new"}) != setup_of(ENV)
    assert setup_of(token) == setup_of(ENV)                                         # a token no brand uses changes nothing
    state = {"last_run_at": now, "ok": True, "counts": {"names": ["Alfa"], "setup": "aaa"}}
    assert due(state, now, ["Alfa"], "bbb") and not due(state, now, ["Alfa"], "aaa")


def test_the_analytics_show_the_brands_now_and_say_what_each_lacks(site, tmp_path):  # noqa: F811
    server, engine, _ = site
    marketing_tick(FakeEngine(engine.store, social()), clock.company_now(), ENV)      # Alfa and Beta read
    brands_now(tmp_path, {"META_BRANDS": json.dumps({
        "alfa": {"name": "Alfa", "ig_user_id": "1"},                                 # Beta removed on the page
        "delta": {"name": "Delta", "ig_user_id": "4", "ad_account_id": "8", "ads_token": "META_ADS_TOKEN"},
        "omega": {"name": "Omega", "ad_account_id": "9"}})})
    owner = signed_in(server, engine, "egasi", "owner")
    page = owner.call("GET", "/api/marketing/analytics")[1]
    assert page["brands"] == ["Alfa", "Delta", "Omega"] and page["brand"] == "Alfa"
    assert page["tiles"]["followers"] == 1000 and page["missing"] == {"instagram": [], "ads": ["ad_account_id"]}
    assert page["ads"] is None                                                    # no ad account: no ads part
    delta = owner.call("GET", "/api/marketing/analytics?brand=Delta")[1]          # given, not read yet
    assert delta["reading"] is True and "tiles" not in delta
    assert delta["missing"] == {"instagram": [], "ads": ["ads_token"]}             # its token's name has no value
    omega = owner.call("GET", "/api/marketing/analytics?brand=Omega")[1]
    assert omega["reading"] is False and omega["missing"] == {"instagram": ["ig_user_id"], "ads": []}
    assert omega["ads"]["brand"] is None                                          # its ads: nothing kept yet
    assert owner.call("GET", "/api/marketing/analytics?brand=Beta")[1]["brand"] == "Alfa"
    assert owner.call("GET", "/api/marketing/messages")[1]["brands"] == ["Alfa", "Delta", "Omega"]
    brands_now(tmp_path, {"META_BRANDS": "", "META_IG_USER_ID": "17841400000000001"})   # every brand removed
    alone = owner.call("GET", "/api/marketing/analytics")[1]
    assert alone["brands"] == [] and alone["brand"] is None and "tiles" not in alone   # nothing: not the old one account
    assert owner.call("GET", "/api/marketing/messages")[1]["brands"] == []


def test_the_pages_need_marketing_view(site):  # noqa: F811
    server, engine, _ = site
    viewer = signed_in(server, engine, "kuzatuvchi", "viewer")
    assert viewer.call("GET", "/api/marketing/analytics")[0] == 403              # the viewer role is not given it
    admin = signed_in(server, engine, "admin1", "admin")
    assert admin.call("GET", "/api/marketing/messages")[0] == 200                # the admin is (marketing.0001)
    engine.store.execute("DELETE FROM web_role_permissions WHERE permission IN ('monitor.view', 'business.view', 'sales.view', "
                         "'taminot.view', 'ombor.view', 'bi.view') AND role_id IN (SELECT id FROM web_roles WHERE key = 'viewer')")
    assert viewer.call("GET", "/")[0] == 302
    engine.store.execute("INSERT INTO web_role_permissions (role_id, permission) "
                         "SELECT id, 'marketing.view' FROM web_roles WHERE key = 'viewer'")
    assert viewer.call("GET", "/")[0] == 200                                    # the Marketing pages alone open home
    assert viewer.call("GET", "/api/monitor/meta")[0] == 200
