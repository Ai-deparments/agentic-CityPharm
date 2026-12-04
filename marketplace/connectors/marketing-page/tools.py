"""The Marketing page's copy for the agents: answers the brand_page contract (marketplace/capabilities/brand_page.yaml)
from what the runtime keeps of each brand's Instagram and ad account (agentco/apps/marketing, read every hour by
marketing/sync.py) — the same numbers the owner sees on Marketing → Analytics (apps/pages/services/marketing.py),
dated, so an agent plans and judges on the real account even when the live Instagram tools are not connected.

MARKETING_PAGE_MODE=mock   the contract's demo answer, marked "demo": true.
MARKETING_PAGE_MODE=real   the company's own copy: the engine binds this connector to the company's database (bind).
                           Outside the running company (`agentco check marketing-page --real`) there is none.

It only reads, and never a customer's name or a Direct message: the page's counts of people are counts.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from agentco import contracts

MODE = os.environ.get("MARKETING_PAGE_MODE", "mock")
STORE: Any = None
COMPANY_DIR: Optional[Path] = None
POSTS = 40                      # the posts of the last 30 days in one answer
STORIES = 40                    # the stories of the last 30 days in one answer (kept while each was up)
TIMING_DAYS = 90                # best_times reads the kept posts of this many days (the stories: 30)
SOLID = 2                       # an hour or a weekday counts for "best" only with at least this many posts
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database and folder."""
    global STORE, COMPANY_DIR
    STORE = store
    folder = company_dir or os.environ.get("COMPANY_DIR")
    COMPANY_DIR = Path(folder) if folder else None


class _Monitor:
    """What the page's service needs: the store, and the company's timezone for its day."""

    def __init__(self, store: Any):
        self.store = store
        self.company_dir = COMPANY_DIR              # its brands now (META_BRANDS), as the page shows them

    def org(self) -> Dict[str, Any]:
        return {"company": {"timezone": os.environ.get("COMPANY_TIMEZONE") or None}}


def _plain(text: Any) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def _as_of(sync: Optional[Dict[str, Any]]) -> Optional[str]:
    when = (sync or {}).get("last_ok_at")
    if not when:
        return None
    from agentco.runtime.clock import local
    return local(when).strftime("%Y-%m-%d %H:%M")


def _headline(brand: str, page: Dict[str, Any]) -> Dict[str, Any]:
    t = page.get("tiles") or {}
    return {"brand": brand, "account": t.get("account"), "followers": t.get("followers"),
            "new_followers": t.get("new_followers"), "reach_30d": t.get("reach"), "views_30d": t.get("views"),
            "posts_30d": t.get("posts")}


def _page(page: Dict[str, Any]) -> Dict[str, Any]:
    """The page for one brand, compact: what an agent plans and judges with."""
    days = page.get("followers_days") or []
    ads = page.get("ads") or {}
    if ads.get("brand") is None:
        ads_out: Optional[Dict[str, Any]] = {"note": "no ad account is kept for this brand"} if ads else None
    else:
        ads_out = {k: ads.get(k) for k in ("own", "currency", "totals", "previous")}
        ads_out["campaigns"] = [{k: v for k, v in c.items() if k != "read_at"} for c in (ads.get("campaigns") or [])[:10]]
    competition = page.get("competition") or {}
    return {
        "brand": page.get("brand"), "account": (page.get("tiles") or {}).get("account"), "tiles": page.get("tiles"),
        "followers_30_days_ago": days[0]["value"] if days else None,
        "reach_by_day": [{"day": str(r["day"]), "value": r["value"]} for r in page.get("reach_days") or []],
        "audience": page.get("audience"), "months": page.get("months") or [],
        "competitors": {k: competition.get(k) for k in ("accounts", "topics", "missing", "gaps", "failed")}
        if competition.get("listed") else None,
        "ads": ads_out, "people": page.get("people")}


def _pct(part: float, whole: float, digits: int = 1) -> Optional[float]:
    return round(part / whole * 100, digits) if whole else None


def _posts(brand: str) -> List[Dict[str, Any]]:
    """The brand's posts of the last 30 days, newest first, with every number kept and the two rates people's interest
    reads by (read from the kept copy itself: the page no longer shows a table of them)."""
    from datetime import datetime, timedelta, timezone

    from agentco.apps.marketing.models import MarketingPost
    from agentco.runtime.clock import local
    since = datetime.now(timezone.utc) - timedelta(days=30)
    with STORE.using():
        rows = [p for p in STORE.manager(MarketingPost).of_brand(brand, limit=200) if p["posted_at"] >= since]
    out = []
    for p in reversed(rows[-POSTS:]):
        acted = p["likes"] + p["comments"] + p["shares"] + p["saves"]
        out.append({"date": local(p["posted_at"]).strftime("%Y-%m-%d"), "kind": p["kind"],
                    "caption": str(p.get("caption") or "")[:200], "link": p["link"],
                    **{k: p[k] for k in ("reach", "views", "likes", "comments", "shares", "saves")},
                    "watch_s": round(p["watch_s"], 1) if p.get("watch_s") else None,
                    "engagement_pct": _pct(acted, p["reach"]), "save_share_pct": _pct(p["saves"] + p["shares"], p["reach"], 2)})
    return out


def _timing(posts: List[Dict[str, Any]], stories: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """When our own posts and stories did best: each hour and weekday they went up (the company's clock) with how many,
    their average reach and engagement (the stories: views and the share who left), and the best of those with at
    least SOLID of them. Pure: rows as the managers give them."""
    from agentco.runtime.clock import local
    if not posts and not stories:
        return None

    def group(rows: List[Dict[str, Any]], key: Any) -> Dict[Any, List[Dict[str, Any]]]:
        out: Dict[Any, List[Dict[str, Any]]] = {}
        for r in rows:
            out.setdefault(key(local(r["posted_at"])), []).append(r)
        return dict(sorted(out.items()))

    def post_line(rows: List[Dict[str, Any]], **label: Any) -> Dict[str, Any]:
        acted = [_pct(p["likes"] + p["comments"] + p["shares"] + p["saves"], p["reach"]) for p in rows]
        acted = [a for a in acted if a is not None]
        return {**label, "posts": len(rows), "avg_reach": round(sum(p["reach"] for p in rows) / len(rows)),
                "avg_engagement_pct": round(sum(acted) / len(acted), 2) if acted else None}

    by_hour = [post_line(v, hour=f"{h:02d}:00") for h, v in group(posts, lambda t: t.hour).items()]
    by_day = [post_line(v, day=WEEKDAYS[d]) for d, v in group(posts, lambda t: t.weekday()).items()]
    story_hours = []
    for h, v in group(stories, lambda t: t.hour).items():
        left = [_pct((s.get("navigation") or {}).get("exits") or 0, s["views"]) for s in v
                if (s.get("navigation") or {}).get("exits") is not None]
        left = [x for x in left if x is not None]
        story_hours.append({"hour": f"{h:02d}:00", "stories": len(v), "avg_views": round(sum(s["views"] for s in v) / len(v)),
                            "avg_exits_pct": round(sum(left) / len(left), 1) if left else None})

    def best(rows: List[Dict[str, Any]], count: str, by: str, label: str) -> Optional[str]:
        solid = [r for r in rows if r[count] >= SOLID and r.get(by) is not None]
        return max(solid, key=lambda r: r[by])[label] if solid else None
    return {"posts": len(posts), "stories": len(stories), "days": TIMING_DAYS, "by_hour": by_hour, "by_weekday": by_day,
            "stories_by_hour": story_hours,
            "best": {"hour_by_reach": best(by_hour, "posts", "avg_reach", "hour"),
                     "hour_by_engagement": best(by_hour, "posts", "avg_engagement_pct", "hour"),
                     "weekday_by_reach": best(by_day, "posts", "avg_reach", "day"),
                     "story_hour_by_views": best(story_hours, "stories", "avg_views", "hour")},
            "note": f"when our own posts (the last {TIMING_DAYS} days kept) and stories (30 days) went up, on the company's "
                    f"clock; only an hour or a weekday with at least {SOLID} counts for best. planner:best_times says when "
                    "the followers are online."}


def _best_times(brand: str) -> Optional[Dict[str, Any]]:
    from datetime import datetime, timedelta, timezone

    from agentco.apps.marketing.models import MarketingPost, MarketingStory
    now = datetime.now(timezone.utc)
    with STORE.using():
        posts = [p for p in STORE.manager(MarketingPost).of_brand(brand, limit=400)
                 if p["posted_at"] >= now - timedelta(days=TIMING_DAYS)]
        stories = STORE.manager(MarketingStory).of_brand(brand, now - timedelta(days=30), limit=300)
    return _timing(posts, stories)


def _stories(brand: str) -> Optional[Dict[str, Any]]:
    """The brand's stories of the last 30 days, as the runtime kept them while each was up (Instagram forgets a story
    after its 24 hours): count, averages, totals, and each one newest first."""
    from datetime import datetime, timedelta, timezone

    from agentco.apps.marketing.models import MarketingStory
    from agentco.runtime.clock import local
    since = datetime.now(timezone.utc) - timedelta(days=30)
    with STORE.using():
        rows = STORE.manager(MarketingStory).of_brand(brand, since, limit=STORIES)
    if not rows:
        return None
    items = []
    for r in rows:
        nav = r.get("navigation") or {}
        items.append({"date": local(r["posted_at"]).strftime("%Y-%m-%d %H:%M"), "kind": r["kind"],
                      **{k: r[k] for k in ("reach", "views", "replies", "shares", "follows", "profile_visits", "link_clicks")},
                      "exits_pct": round(nav["exits"] / r["views"] * 100, 1) if r["views"] and nav.get("exits") is not None
                      else None})
    n = len(items)
    return {"count": n, "avg_reach": round(sum(i["reach"] for i in items) / n),
            "avg_views": round(sum(i["views"] for i in items) / n),
            "totals": {k: sum(i[k] for i in items) for k in ("replies", "shares", "follows", "profile_visits", "link_clicks")},
            "items": items}


def brand_page(brand: str = "") -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("brand_page", "brand_page")
    if STORE is None:
        return {"error": "the Marketing page's copy is read inside the running company: none here", "unavailable": True}
    from agentco.apps.pages.services.marketing import Marketing, MarketingError
    marketing = Marketing(_Monitor(STORE))
    try:
        first = marketing.analytics({})
    except MarketingError as exc:
        return {"error": str(exc), "unavailable": True}
    names: List[str] = first.get("brands") or []
    if not names:
        return {"error": "nothing is kept yet: the runtime reads each brand's Instagram every hour once the instagram "
                         "connector is real (with each brand's token)", "unavailable": True}
    as_of = _as_of(first.get("sync"))
    pages = {name: marketing.analytics({"brand": name}) for name in names}
    if not any(p.get("tiles") for p in pages.values()):
        return {"error": "nothing is kept yet: the runtime reads each brand's Instagram every hour once the instagram "
                         "connector is real (with each brand's token)", "unavailable": True}
    headlines = [_headline(name, pages[name]) for name in names]
    want = _plain(brand)
    if not want and len(names) > 1:
        return json.loads(json.dumps({"as_of": as_of, "brands": headlines,
                                      "note": "name a brand (brand=…) for its whole page"}, default=str))
    found = names[0] if not want else \
        next((n for n in names if want in (_plain(n), _plain((pages[n].get("tiles") or {}).get("account")))), None)
    if found is None:
        return {"error": f"no brand «{brand}» on the Marketing page: {', '.join(n or '-' for n in names)}",
                "brands": headlines}
    if not pages[found].get("tiles"):                    # a brand on the page whose Instagram is not read (or not given)
        lacks = ", ".join((pages[found].get("missing") or {}).get("instagram") or []) or "its first reading"
        return {"error": f"«{found or 'the account'}» has no Instagram numbers kept yet (missing: {lacks})",
                "brands": headlines, "unavailable": True}
    page = _page(pages[found])
    page["posts"], page["stories"], page["best_times"] = _posts(found), _stories(found), _best_times(found)
    return json.loads(json.dumps({"as_of": as_of, "brands": headlines, **page}, default=str))


STUDY_DAYS = 400                # the kept posts a study reads (the history is read 365 days back once)
POST_CODE = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:p|reels?|tv)/([A-Za-z0-9_-]{5,40})", re.I)


def _promoted(brand: str) -> List[str]:
    """The posts the targetologist promoted with ads through the platform (ads:create_campaign approvals that ran) for
    this brand: their Instagram ids and share codes, as its calls named them."""
    import time

    from agentco.apps.operations.models import Approval
    with STORE.using():
        rows = STORE.manager(Approval).done_calls("ads:create_campaign", time.time() - STUDY_DAYS * 86400)
    out: List[str] = []
    for r in rows:
        try:
            args = (json.loads(r.get("payload") or "{}") or {}).get("args") or {}
        except ValueError:
            continue
        if _plain(args.get("brand")) not in ("", _plain(brand)):
            continue
        raw = args.get("post_id") or ""
        try:
            items = json.loads(raw) if isinstance(raw, str) and raw.strip().startswith("[") else raw
        except ValueError:
            items = raw
        for item in (items if isinstance(items, list) else re.split(r"[,\s]+", str(items))):
            item = str(item or "").strip()
            found = POST_CODE.search(item)
            code = found.group(1) if found else item
            if code and code not in out and re.fullmatch(r"[A-Za-z0-9_-]{5,40}", code):
                out.append(code)
    return out


def _planned(brand: str) -> List[Dict[str, Any]]:
    """The planner's posts for this brand (instagram-planner's planner_posts, where the company has it): status, link."""
    from agentco.apps.core.db import fetch, has_table
    with STORE.using():
        if not has_table(STORE.alias, "planner_posts"):
            return []
        rows = fetch(STORE.alias, "SELECT brand, status, link FROM planner_posts ORDER BY id DESC LIMIT 500")
    return [r for r in rows if _plain(r["brand"]) == _plain(brand)]


def account_study(brand: str = "") -> Dict[str, Any]:
    """What works on one brand's Instagram account, as its own kept history shows it (agentco/apps/marketing/study.py):
    the formats, weekdays, hours, topics and captions that reach more people than its usual post, the signals its
    best-reaching posts had more of, reach month by month, how promoted and planned posts did, and plain findings."""
    if MODE == "mock":
        return contracts.demo("brand_page", "account_study")
    if STORE is None:
        return {"error": "the Marketing page's copy is read inside the running company: none here", "unavailable": True}
    from datetime import datetime, timedelta, timezone

    from agentco.apps.marketing.models import MarketingDay, MarketingPost
    from agentco.apps.marketing.study import study
    from agentco.runtime.clock import local
    with STORE.using():
        latest = STORE.manager(MarketingDay).latest()
    names = [r["brand"] for r in sorted(latest, key=lambda r: -(r["followers"] or 0))]
    if not names:
        return {"error": "nothing is kept yet: the runtime reads each brand's Instagram every hour once the instagram "
                         "connector is real (with each brand's token)", "unavailable": True}
    want = _plain(brand)
    if not want and len(names) > 1:
        return {"brands": [{"brand": r["brand"], "account": r["account"], "followers": r["followers"]} for r in latest],
                "note": "name a brand (brand=…): each account is studied on its own"}
    row = latest[0] if not want else next((r for r in latest if want in (_plain(r["brand"]), _plain(r["account"]))), None)
    if row is None:
        return {"error": f"no brand «{brand}» is kept: {', '.join(n or '-' for n in names)}"}
    since = datetime.now(timezone.utc) - timedelta(days=STUDY_DAYS)
    with STORE.using():
        posts = [p for p in STORE.manager(MarketingPost).of_brand(row["brand"], limit=1000) if p["posted_at"] >= since]
        days = STORE.manager(MarketingDay).history(row["brand"])
    out = study(row["brand"] or "-", posts, local, days=days, followers=row["followers"],
                promoted_ids=_promoted(row["brand"]), planned=_planned(row["brand"]))
    out["account"] = row["account"]
    out["as_of"] = local(row["read_at"]).strftime("%Y-%m-%d %H:%M") if row.get("read_at") else None
    return json.loads(json.dumps(out, default=str))


TOOLS = {"brand_page": brand_page, "account_study": account_study}


def check_sample(tool: str, args: Dict[str, Any]) -> Any:
    """`agentco check marketing-page --real`: the contract's brand is made up; asked with none, the page answers every
    brand's headline, so each brand's kept copy is read."""
    return {k: v for k, v in args.items() if k != "brand"} if tool in ("brand_page", "account_study") else args
