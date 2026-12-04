"""The Marketing pages (docs/marketing.md → Marketing pages): what the runtime kept from each brand's Instagram (the
`marketing` app, refreshed by agentco/apps/marketing/sync.py), read for the page on the monitor's read-only store, one
brand at a time. Opening a page never calls Meta.

    analytics?brand=                     one brand: the numbers of the last 30 days, followers and reach by day, the latest
                                         posts' likes, the reels' watch time, its ad account (spend,
                                         leads, Direct conversations started, cost per lead, each day, each campaign),
                                         months, competitors and topics, the audience
    messages?brand=&period=7d|30d&waiting=1   one brand's Direct conversations, those waiting first

Followers by day: a day the runtime read keeps what it read; a day before that is counted back from today's followers
less the new followers of the days after it (Instagram gives new followers by day, not followers), as the Instagram
analytics page does.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from agentco.apps.marketing.sync import RIVAL_DAYS
from agentco.apps.marketing.topics import OTHER, names as topic_names, topics_of
from agentco.runtime import clock

MESSAGE_PERIODS = {"7d": 7, "30d": 30}
SHOWN = 14                                     # the latest posts and reels in the two lists
AD_DAYS = 30                                   # the ads' window: today and the 29 days before it
AD_SUMS = ("impressions", "clicks", "leads", "conversations", "video_views")


class MarketingError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _brand(params: Mapping[str, Any]) -> Optional[str]:
    if "brand" not in params:
        return None
    value = str(params.get("brand") or "").strip()
    if len(value) > 60:
        raise MarketingError("bad brand")
    return value


def back_count(rows: List[Dict[str, Any]], followers_now: Optional[int]) -> List[Dict[str, Any]]:
    """Each kept day with its followers: as read that day, else counted back from the next day read."""
    out = [dict(r, measured=r.get("followers") is not None) for r in rows]
    running = followers_now
    for r in reversed(out):
        if r["measured"]:
            running = r["followers"]
        else:
            r["followers"] = running
        if running is not None:
            running -= r.get("new_followers") or 0
    return out


def _mean(values: List[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _pct(part: float, whole: float, digits: int = 1) -> Optional[float]:
    return round(part / whole * 100, digits) if whole else None


def _per(money: float, n: int) -> Optional[float]:
    return round(money / n, 2) if n else None


def _ad_sums(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {k: sum(int(r[k] or 0) for r in rows) for k in AD_SUMS}
    out["spend"] = round(sum(float(r["spend"] or 0) for r in rows), 2)
    out["people"] = out["leads"] + out["conversations"]
    out.update(cost_per_lead=_per(out["spend"], out["leads"]), cost_per_conversation=_per(out["spend"], out["conversations"]),
               cost_per_person=_per(out["spend"], out["people"]), ctr_pct=_pct(out["clicks"], out["impressions"], 2))
    return out


class Marketing:
    def __init__(self, monitor: Any):
        self.monitor = monitor          # the company's plan (org) and its read-only store

    def _tz(self) -> Optional[str]:
        return (self.monitor.org().get("company") or {}).get("timezone") or None

    def _today(self) -> date:
        return clock.company_date(self._tz())

    def _start_of(self, day: date) -> datetime:
        """The first moment of a day on the company's clock, with its zone (the tables keep timestamptz)."""
        zone = clock.company_tz(self._tz())
        start = datetime.combine(day, time.min)
        return start.replace(tzinfo=zone) if zone else start.astimezone()

    def _read(self, call):
        from agentco.apps.core.db import has_table
        from agentco.apps.marketing.models import (MarketingDay, MarketingPost, MarketingRival, MarketingSync,
                                                   MarketingThread)
        store = self.monitor.store
        with store.using():
            if not has_table(store.alias, "marketing_rivals"):
                raise MarketingError("the marketing tables are not there yet: restart the company", 503)
            return call(store.manager(MarketingDay), store.manager(MarketingPost), store.manager(MarketingThread),
                        store.manager(MarketingSync), store.manager(MarketingRival))

    def _parts(self) -> Optional[Dict[str, Dict[str, List[str]]]]:
        """The company's brands now, as Marketing → Connections → Brands keeps them (META_BRANDS in its .env), each
        with what its Instagram and its ads still lack (field names: ig_user_id, ig_token, ad_account_id, ads_token; a
        token is missing when the .env name it uses has no value; never a value). No brand: nothing — the Marketing
        pages show only the brands of that list, never the company's leftover one account (META_IG_USER_ID, which the
        agents' own tools may still use). None only when META_BRANDS cannot be read (then every brand kept is shown)."""
        import json
        import os
        from agentco.envfile import read_env
        folder = getattr(self.monitor, "company_dir", None)
        path = Path(folder) / ".env" if folder else None
        env = {**os.environ, **(read_env(path) if path and path.is_file() else {})}    # as the runtime has them

        def lacks(ids: str, field: str, var: str, token: str) -> List[str]:
            var = var.strip() or "META_SYSTEM_USER_TOKEN"
            return ([] if ids.strip() else [field]) + ([] if str(env.get(var) or "").strip() else [token])
        raw = str(env.get("META_BRANDS") or "").strip()
        if not raw:
            return {}                                   # every brand removed (or none added): nothing to show
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        out = {str((v or {}).get("name") or k)[:60]: {
            "instagram": lacks(str(v.get("ig_user_id") or ""), "ig_user_id", str(v.get("ig_token") or ""), "ig_token"),
            "ads": lacks(str(v.get("ad_account_id") or ""), "ad_account_id", str(v.get("ads_token") or ""), "ads_token")}
            for k, v in data.items() if isinstance(v, dict)}
        return out

    def _current(self) -> Optional[List[str]]:
        parts = self._parts()
        return None if parts is None else list(parts)

    def _pick(self, latest: List[Dict[str, Any]], params: Mapping[str, Any]) -> tuple:
        """The brands (most followers first) and the one shown: the one asked for, else the first. Only the company's
        brands now: a brand removed on Marketing → Connections is no longer shown (what was read of it stays kept, and
        comes back with it), a brand just added is listed last until its Instagram is read (within a minute)."""
        current = self._current()
        if current is not None:
            latest = [r for r in latest if r["brand"] in current]
        brands = [r["brand"] for r in sorted(latest, key=lambda r: -(r["followers"] or 0))]
        brands += [n for n in current or [] if n not in brands]
        asked = _brand(params)
        return brands, (asked if asked in brands else (brands[0] if brands else None))

    def analytics(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        today = self._today()
        month_ago = self._start_of(today - timedelta(days=29))
        compared = today - timedelta(days=RIVAL_DAYS - 1)          # ours and theirs over the same last 60 days

        def call(days: Any, posts: Any, threads: Any, syncs: Any, rivals: Any) -> Dict[str, Any]:
            latest = days.latest()
            brands, brand = self._pick(latest, params)
            frame: Dict[str, Any] = {"sync": syncs.state(), "brands": brands, "brand": brand, "today": today}
            if brand is None:
                return frame
            parts = (self._parts() or {}).get(brand)             # what it still lacks
            frame["missing"] = parts
            ig_given = not parts or not parts["instagram"]
            ads = self._ads(brand, today) if not parts or not parts["ads"] else None
            last = next((r for r in latest if r["brand"] == brand), None) if ig_given else None
            if last is None:                  # its Instagram not given (the page says what lacks), or just given: read
                return {**frame, "reading": ig_given, "ads": ads}   # within a minute
            totals = last.get("totals") or {}
            rows = back_count(days.history(brand), last["followers"])
            last30 = rows[-30:]
            kept = posts.of_brand(brand)
            recent = [p for p in kept if p["posted_at"] >= month_ago]
            reels = [p for p in kept if p["kind"] == "reel" and p.get("watch_s")]
            watch = _mean([p["watch_s"] for p in reels])
            videos = [p for p in recent if p["kind"] in ("reel", "video")]
            acted = sum(p["likes"] + p["comments"] + p["shares"] + p["saves"] for p in recent)
            gained = [r["new_followers"] for r in last30 if r.get("new_followers") is not None]
            likes = _mean([p["likes"] for p in recent])
            tiles = {"followers": last["followers"], "account": last["account"],
                     "new_followers": totals.get("new_followers_30d", sum(gained) if gained else None),
                     "reach": totals.get("reach_30d"), "views": totals.get("views_30d"),
                     "avg_likes": round(likes) if likes is not None else None, "posts": len(recent),
                     "reels_watch": round(watch, 1) if watch else None, "reels": len(reels),
                     "video_views": sum(p["views"] for p in videos) if videos else None, "videos": len(videos),
                     "engagement_pct": _pct(acted, sum(p["reach"] for p in recent))}

            months: Dict[str, Dict[str, Any]] = {}
            for r in rows:
                m = months.setdefault(r["day"].strftime("%Y-%m"), {"month": r["day"].strftime("%Y-%m"), "days": 0,
                                                                    "followers": None, "reach": 0})
                m["days"] += 1
                m["followers"] = r["followers"]
                m["reach"] += r.get("reach") or 0

            return {**frame, "tiles": tiles,
                    "followers_days": [{"day": r["day"], "value": r["followers"], "measured": r["measured"]}
                                       for r in last30 if r["followers"] is not None],
                    "reach_days": [{"day": r["day"], "value": r["reach"]} for r in last30 if r.get("reach") is not None],
                    "posts": [{"date": p["posted_at"], "caption": p["caption"], "link": p["link"], "value": p["likes"]}
                              for p in kept[-SHOWN:]],
                    "reels": [{"date": p["posted_at"], "caption": p["caption"], "link": p["link"],
                               "value": round(p["watch_s"])} for p in reels[-SHOWN:]],
                    "months": sorted(months.values(), key=lambda m: m["month"], reverse=True),
                    "ads": ads,
                    "competition": self._competition(
                        brand, last, [p for p in kept if p["posted_at"] >= self._start_of(compared)],
                        rivals.of_brand(brand), compared),
                    "audience": last.get("audience")}
        return self._read(call)

    def _ads(self, brand: str, today: date) -> Dict[str, Any]:
        """The brand's ad account as kept (the company's one account when the brand has none of its own): the last 30
        days against the 30 before (only when every one of those days is kept), each day, and its campaigns."""
        from agentco.apps.core.db import has_table
        from agentco.apps.marketing.models import MarketingAdDay, MarketingCampaign, MarketingSync
        store = self.monitor.store
        state = store.manager(MarketingSync).state("meta_ads")
        if not has_table(store.alias, "marketing_ad_days"):
            return {"sync": state, "brand": None}
        start = today - timedelta(days=AD_DAYS - 1)
        found = None
        for name in dict.fromkeys([brand] + ([""] if self._parts() is None else [])):   # brands: only its own
            rows = store.manager(MarketingAdDay).of_brand(name, start - timedelta(days=AD_DAYS))
            camps = store.manager(MarketingCampaign).of_brand(name)
            if rows or camps:
                found = (name, rows, camps)
                break
        if found is None:
            return {"sync": state, "brand": None}
        name, rows, camps = found
        now = [r for r in rows if r["day"] >= start]
        before = [r for r in rows if r["day"] < start]
        totals = _ad_sums(now)
        totals["active"] = sum(1 for c in camps if c["status"] == "ACTIVE")
        shown = [c for c in camps if float(c["spend"] or 0) > 0 or c["status"] == "ACTIVE"][:20]
        currency = (now or camps)[0]["currency"] if (now or camps) else ""
        return {"sync": state, "brand": name, "own": name == brand, "currency": currency, "totals": totals,
                "previous": _ad_sums(before) if len(before) >= AD_DAYS else None,
                "days": [{"day": r["day"], "spend": float(r["spend"] or 0), "leads": r["leads"],
                          "conversations": r["conversations"], "clicks": r["clicks"]} for r in now],
                "campaigns": [self._campaign_row(c) for c in shown]}

    @staticmethod
    def _campaign_row(c: Dict[str, Any]) -> Dict[str, Any]:
        spend = float(c["spend"] or 0)
        return {"id": c["campaign_id"], "name": c["name"], "status": c["status"], "goal": c["goal"],
                "result_type": c["result_type"], "daily_budget": float(c["daily_budget"]) if c["daily_budget"] is not None else None,
                "ends": c["ends"], "spend": spend, "results": c["results"], "cost_per_result": _per(spend, c["results"]),
                "leads": c["leads"], "conversations": c["conversations"], "cost_per_lead": _per(spend, c["leads"]),
                "cost_per_conversation": _per(spend, c["conversations"]), "clicks": c["clicks"], "ctr_pct": c["ctr_pct"],
                "frequency": c["frequency"], "video_views": c["video_views"], "warnings": c["warnings"] or [],
                "read_at": c["read_at"]}

    @staticmethod
    def _competition(brand: str, last: Dict[str, Any], kept: List[Dict[str, Any]],
                     rows: List[Dict[str, Any]], since: Optional[date] = None) -> Dict[str, Any]:
        """The competitors next to the brand, the topics both sides post on, and their best posts on topics the brand
        has none of (business discovery: public numbers only), over the same days: `kept` (ours) and their posts from
        `since` (the last RIVAL_DAYS: the owner, 2026-11-16)."""
        start = since.isoformat() if since else ""
        ok = [r for r in rows if not r.get("error")]
        failed = [{"username": r["username"], "error": r["error"]} for r in rows if r.get("error")]
        if not ok:
            return {"listed": bool(rows), "accounts": [], "topics": [], "missing": [], "gaps": [], "failed": failed}
        accounts = sorted([{"username": r["username"], "followers": r["followers"], "ours": False} for r in ok]
                          + [{"username": (last["account"] or "").lstrip("@"), "followers": last["followers"], "ours": True}],
                          key=lambda a: -(a["followers"] or 0))
        ours: Dict[str, int] = {}
        theirs: Dict[str, int] = {}
        for p in kept:
            for t in topics_of(p.get("caption")):
                ours[t] = ours.get(t, 0) + 1
        their_posts = []
        for r in ok:
            for p in r.get("posts") or []:
                if start and str(p.get("date") or "") < start:
                    continue
                found = topics_of(p.get("caption"))
                for t in found:
                    theirs[t] = theirs.get(t, 0) + 1
                their_posts.append((r["username"], p, found))
        listed = [n for n in topic_names() if ours.get(n) or theirs.get(n)]
        topics = [{"topic": n, "ours": ours.get(n, 0), "theirs": theirs.get(n, 0)}
                  for n in sorted(listed, key=lambda n: -(ours.get(n, 0) + theirs.get(n, 0)))]
        missing = [n for n in topic_names() if theirs.get(n) and not ours.get(n) and n != OTHER]
        gaps = sorted([{"username": u, "topic": next(t for t in found if t in missing), "likes": p.get("likes"),
                        "caption": p.get("caption"), "link": p.get("link"), "date": p.get("date")}
                       for u, p, found in their_posts if set(found) & set(missing)],
                      key=lambda g: -(g["likes"] or 0))[:8]
        return {"listed": True, "accounts": accounts, "topics": topics, "missing": missing, "gaps": gaps, "failed": failed,
                "days": RIVAL_DAYS if since else None, "since": since}

    def messages(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        key = params.get("period") if params.get("period") in MESSAGE_PERIODS else "7d"
        today = self._today()
        since = self._start_of(today - timedelta(days=MESSAGE_PERIODS[key] - 1))
        waiting = str(params.get("waiting") or "") == "1"

        def call(days: Any, posts: Any, threads: Any, syncs: Any, rivals: Any) -> Dict[str, Any]:
            brands, brand = self._pick(days.latest(), params)
            frame = {"period": {"key": key, "from": today - timedelta(days=MESSAGE_PERIODS[key] - 1), "to": today},
                     "sync": syncs.state(), "brands": brands, "brand": brand, "waiting_only": waiting}
            if brand is None:
                return {**frame, "totals": {"threads": 0, "waiting": 0, "window_open": 0}, "threads": []}
            listing = threads.listing(since, brand, waiting)
            for t in listing:
                t["customer"] = f"#{t['ref'][:6]}"      # the same number every time; never a name
            counts = next((b for b in threads.by_brand(since) if b["brand"] == brand),
                          {"threads": 0, "waiting": 0, "window_open": 0})
            return {**frame, "totals": {k: counts[k] for k in ("threads", "waiting", "window_open")}, "threads": listing}
        return self._read(call)
