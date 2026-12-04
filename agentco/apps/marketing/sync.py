"""The Marketing pages' copy of Instagram (docs/marketing.md → Marketing pages), read by the runtime's own thread
(agentco/runtime/__main__.py `marketing_loop`): every hour, through the company's `social` connector (the instagram
connector, one call set per brand of META_BRANDS), each brand's account today (followers, the last 24 hours, the
audience), its posts of the last 30 days, its stories up now (Instagram forgets a story after its 24 hours: each one's
last reading is what stays) and its Direct conversations of the last 30 days; and, through the company's
`ads` connector (meta-ads), each brand's ad account: its campaigns over the last 30 days and its days (spend, clicks,
leads, Direct conversations started, video views). A demo connector is not read (nothing it says is kept, as on the
owner's business page); a brand that fails is named in the state, the others are kept. Nothing is written to Instagram
or to the ad account.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional

from agentco.runtime import clock

SOURCE = "instagram"
ADS_SOURCE = "meta_ads"
AD_DAYS = 30                                  # the window read: today and the 29 days before it
EVERY = timedelta(minutes=60)
FAILED_AGAIN = timedelta(minutes=15)
POST_DAYS = 30
RIVAL_DAYS = 60                               # the competitors compared over the last 60 days, ours too (the owner,
                                              # 2026-11-16: «boshida 60 kun ichidagisini, keyin harkuni … qo'shib»)
STUDY_DAYS, STUDY_POSTS = 365, 200            # a brand's own history read once, for its account study (the owner,
                                              # 2026-11-16: «iloji boricha boshida to'liq analiz qilib olsin»)
THREAD_DAYS = 30


def brands(env: Mapping[str, str]) -> List[str]:
    """The brands as META_BRANDS names them; [""] = the company's one account."""
    raw = str(env.get("META_BRANDS") or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return [""]
    if not isinstance(data, dict):
        return [""]
    names = [str((v or {}).get("name") or k)[:60] for k, v in data.items() if isinstance(v, dict)]
    return names or [""]


def competitors(env: Mapping[str, str]) -> Dict[str, List[str]]:
    """Each brand's competitors, as META_BRANDS lists them ("competitors": ["user", …] or "a, b"); for a company
    with one account MARKETING_COMPETITORS ("a, b")."""
    def listed(value: Any) -> List[str]:
        items = value if isinstance(value, list) else str(value or "").split(",")
        out = [str(u).strip().lstrip("@")[:40] for u in items]
        return [u for u in out if u][:10]
    raw = str(env.get("META_BRANDS") or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if isinstance(data, dict) and data:
        return {str((v or {}).get("name") or k)[:60]: listed((v or {}).get("competitors")) for k, v in data.items()
                if isinstance(v, dict)}
    return {"": listed(env.get("MARKETING_COMPETITORS"))}


def ig_brands(env: Mapping[str, str]) -> List[str]:
    """The brands of Marketing → Connections → Brands (META_BRANDS) with an Instagram account ("ig_user_id"): a brand
    given only its ad account is not asked for its Instagram, and with no brand nothing is read (the pages show only
    those brands, never the company's leftover one account)."""
    raw = str(env.get("META_BRANDS") or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    return [str((v or {}).get("name") or k)[:60] for k, v in data.items()
            if isinstance(v, dict) and str(v.get("ig_user_id") or "").strip()]


def ad_brands(env: Mapping[str, str]) -> List[str]:
    """The brands with an ad account in META_BRANDS ("ad_account_id"); none = nothing read, as for Instagram."""
    raw = str(env.get("META_BRANDS") or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    return [str((v or {}).get("name") or k)[:60] for k, v in data.items() if isinstance(v, dict) and v.get("ad_account_id")]


def _money(v: Any) -> Optional[float]:
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _day(text: Any):
    from datetime import date as _date
    try:
        return _date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def ad_day_rows(brand: str, answer: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    """Each day of the window read (today and the `days` before it): Meta leaves out a day nothing ran, kept as 0."""
    cur = str(answer.get("currency") or "")[:10] or "-"
    span = _int(answer.get("days")) or AD_DAYS - 1
    rows = {now.date() - timedelta(days=n): {"brand": brand, "day": now.date() - timedelta(days=n), "currency": cur,
                                             "spend": 0, "impressions": 0, "clicks": 0, "leads": 0, "conversations": 0,
                                             "video_views": 0, "read_at": now} for n in range(span + 1)}
    for d in answer.get("by_day") or []:
        day = _day(d.get("day"))
        if day not in rows or d.get("spend") is None:          # only the window read
            continue
        rows[day] = {"brand": brand, "day": day, "currency": cur, "spend": _money(d.get("spend")) or 0,
                     **{k: _int(d.get(k)) or 0 for k in ("impressions", "clicks", "leads", "conversations", "video_views")},
                     "read_at": now}
    return [rows[k] for k in sorted(rows)]


def campaign_rows(brand: str, answer: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    cur = str(answer.get("currency") or "")[:10] or "-"
    rows = []
    for c in answer.get("campaigns") or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        rows.append({"brand": brand, "campaign_id": str(c["id"])[:40], "name": str(c.get("name") or "")[:200],
                     "status": str(c.get("status") or "")[:40], "goal": str(c.get("goal") or "")[:40],
                     "result_type": str(c.get("result_type") or "")[:60], "currency": cur,
                     "daily_budget": _money(c.get("daily_budget")), "ends": _day(c.get("ends")) if c.get("ends") else None,
                     "days": _int(answer.get("days")) or AD_DAYS, "spend": _money(c.get("spend")) or 0,
                     **{k: _int(c.get(k)) or 0 for k in ("impressions", "reach", "clicks", "results", "leads",
                                                          "conversations", "video_views")},
                     "frequency": c.get("frequency") if isinstance(c.get("frequency"), (int, float)) else None,
                     "ctr_pct": c.get("ctr_pct") if isinstance(c.get("ctr_pct"), (int, float)) else None,
                     "warnings": [str(w)[:200] for w in c.get("warnings") or []][:6], "read_at": now})
    return rows


def rival_row(brand: str, username: str, answer: Dict[str, Any], now: datetime,
              kept: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """A competitor as kept: the posts just read added to the ones kept before (one a link, the newest numbers), only
    the last RIVAL_DAYS; a read that failed keeps what was kept, with why."""
    oldest = (now - timedelta(days=RIVAL_DAYS)).astimezone(timezone.utc).strftime("%Y-%m-%d")
    before = [p for p in kept or [] if isinstance(p, dict) and str(p.get("date") or "") >= oldest]
    if answer.get("error"):
        return {"brand": brand, "username": username, "posts": before, "error": str(answer["error"])[:300],
                "read_at": now}
    fresh = [{k: p.get(k) for k in ("date", "type", "caption", "likes", "comments", "link")}
             for p in answer.get("recent") or [] if isinstance(p, dict)]
    seen = {p.get("link") for p in fresh if p.get("link")}
    posts = sorted([p for p in fresh + [b for b in before if b.get("link") not in seen]
                    if str(p.get("date") or "") >= oldest], key=lambda p: str(p.get("date") or ""), reverse=True)
    return {"brand": brand, "username": username, "followers": _int(answer.get("followers")),
            "posts_total": _int(answer.get("posts_total")), "posts": posts[:400], "error": None, "read_at": now}


def rival_days(kept: Optional[List[Dict[str, Any]]], now: datetime) -> int:
    """How far back a competitor kept before is read today: from its newest kept post (a day over, for the hours), at
    least 2 days, at most RIVAL_DAYS."""
    newest = max((str(p.get("date") or "") for p in kept or [] if isinstance(p, dict)), default="")
    try:
        gap = (now.astimezone(timezone.utc).date() - datetime.strptime(newest, "%Y-%m-%d").date()).days + 1
    except ValueError:
        return RIVAL_DAYS
    return max(2, min(gap, RIVAL_DAYS))


def setup_of(env: Mapping[str, str]) -> str:
    """What the readings depend on, as a short fingerprint: the brands' settings (META_BRANDS) and every Meta token they
    use, each hashed (never kept). A brand saved, a token replaced, an ID changed: the next beat reads again."""
    import hashlib
    raw = str(env.get("META_BRANDS") or "")
    names = {"META_SYSTEM_USER_TOKEN", "META_ADS_TOKEN", "META_IG_USER_ID", "META_AD_ACCOUNT_ID"}
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    for v in (data.values() if isinstance(data, dict) else []):
        if isinstance(v, dict):
            names |= {str(v.get(f)) for f in ("ig_token", "ads_token") if v.get(f)}
    parts = [raw] + [f"{n}={hashlib.sha256(str(env.get(n) or '').encode()).hexdigest()[:12]}" for n in sorted(names)]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


_BEGUN_HERE: set = set()        # the sources this process began reading: an unfinished read of another one was cut off


def cut_off(state: Optional[Dict[str, Any]]) -> bool:
    """The last read began and never ended — no success since it began, nor a failure: the runtime stopped in the
    middle of it (a restart after a brand was saved, a deploy). The first read of a brand takes minutes."""
    if not state or not state.get("last_run_at") or state.get("ok") is False:
        return False
    done = state.get("last_ok_at")
    return done is None or done < state["last_run_at"]


def due(state: Optional[Dict[str, Any]], now: datetime, names: Optional[List[str]] = None,
        setup: Optional[str] = None, first: bool = False) -> bool:
    """Read again: never read, an hour since (15 minutes after a failure), a brand added since the last read (`names`:
    the brands now; the last read keeps its own in counts["names"]), the brands' settings or tokens changed (`setup`,
    counts["setup"]), or the last beat met a demo system (free to ask again: it may be real now). So a brand saved on
    Marketing → Connections, or a system switched to its real data, shows within a minute. `first`: this process has
    not read it yet, so a read left unfinished was cut off by a restart: read again now, not an hour after it began
    (a client, 2026-11-24: a brand saved during the first read left the Analytics page empty for an hour)."""
    if not state or not state.get("last_run_at"):
        return True
    if first and cut_off(state):
        return True
    counts = state.get("counts") if isinstance(state.get("counts"), dict) else {}
    if counts.get("demo"):
        return True
    if setup is not None and counts.get("setup") not in (None, setup):
        return True
    before = counts.get("names")
    if names is not None and isinstance(before, list) and set(names) - set(before):
        return True
    if names is not None and before is None and isinstance(counts.get("brands"), int) and counts["brands"] != len(names):
        return True                                     # a reading from before the names were kept: brands changed
    wait = FAILED_AGAIN if state.get("ok") is False else EVERY
    return now - state["last_run_at"] >= wait


def aware(now: datetime) -> datetime:
    """The runtime's clock is the company's local time without a zone (runtime/clock.py): the zone put on it."""
    if now.tzinfo is not None:
        return now
    zone = clock.company_tz()
    return now.replace(tzinfo=zone) if zone else now.astimezone()


def _int(v: Any) -> Optional[int]:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _local(text: Any, now: datetime) -> Optional[datetime]:
    """'YYYY-MM-DD HH:MM' on the company's clock, as the connector writes it."""
    try:
        return datetime.strptime(str(text)[:16], "%Y-%m-%d %H:%M").replace(tzinfo=now.tzinfo)
    except ValueError:
        return None


def day_row(brand: str, acc: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    totals = {k: v for k, v in (acc.get("totals") or {}).items() if isinstance(v, (int, float))}
    return {"brand": brand, "account": str(acc.get("account") or "")[:100], "day": now.date(),
            "followers": _int(acc.get("followers")), "posts_total": _int(acc.get("posts_total")),
            "reach": _int(totals.get("reach")), "totals": totals, "audience": acc.get("audience") or None, "read_at": now}


def series_rows(brand: str, answer: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    """Instagram's past days (account_days): each day's reach and new followers, today left to its own reading."""
    from datetime import date as _date
    rows = []
    for d in answer.get("days") or []:
        try:
            day = _date.fromisoformat(str(d.get("day")))
        except ValueError:
            continue
        if day >= now.date():
            continue
        rows.append({"brand": brand, "account": str(answer.get("account") or "")[:100], "day": day,
                     "reach": _int(d.get("reach")), "new_followers": _int(d.get("new_followers")), "read_at": now})
    return rows


def post_rows(brand: str, answer: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    rows = []
    for p in answer.get("posts") or []:
        when = _local(p.get("date"), now)
        if not when or not p.get("id"):
            continue
        rows.append({"brand": brand, "media_id": str(p["id"])[:40], "posted_at": when, "kind": str(p.get("type") or "photo")[:20],
                     "caption": str(p.get("caption") or "")[:300], "link": (str(p["link"])[:300] if p.get("link") else None),
                     "reach": _int(p.get("reach")) or 0, "views": _int(p.get("views")) or 0, "likes": _int(p.get("likes")) or 0,
                     "comments": _int(p.get("comments")) or 0, "shares": _int(p.get("shares")) or 0,
                     "saves": _int(p.get("saves")) or 0, "watch_s": p.get("watch_s"), "score": float(p.get("score") or 0),
                     "read_at": now})
    return rows


def story_rows(brand: str, answer: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    rows = []
    for s in answer.get("stories") or []:
        when = _local(s.get("date"), now)
        if not when or not s.get("id"):
            continue
        nav = {k: _int(s.get(k)) for k in ("taps_forward", "taps_back", "exits", "next_account") if s.get(k) is not None}
        rows.append({"brand": brand, "media_id": str(s["id"])[:40], "posted_at": when,
                     "kind": str(s.get("type") or "photo")[:20], "link": (str(s["link"])[:300] if s.get("link") else None),
                     **{k: _int(s.get(k)) or 0 for k in ("reach", "views", "replies", "shares", "follows", "profile_visits",
                                                         "link_clicks")},
                     "navigation": nav or None, "read_at": now})
    return rows


def thread_rows(brand: str, answer: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    rows = []
    for c in answer.get("conversations") or []:
        messages = [m for m in c.get("messages") or [] if isinstance(m, dict)]
        when = _local(c.get("last_at"), now)
        if not when or not messages:
            continue
        ref = str(c.get("ref") or "")[:40] or hashlib.sha256(
            f"{brand}|{messages[0].get('at')}|{messages[0].get('text')}".encode("utf-8")).hexdigest()[:16]
        rows.append({"brand": brand, "ref": ref, "last_at": when, "waiting": bool(c.get("waiting")),
                     "window_open": bool(c.get("window_open")),
                     "messages": [{"from": m.get("from"), "at": m.get("at"), "text": str(m.get("text") or "")[:300]}
                                  for m in messages], "read_at": now})
    return rows


def _call(fn: Any, **kwargs: Any) -> Dict[str, Any]:
    try:
        out = fn(**kwargs)
    except Exception as exc:  # noqa: BLE001 — one brand's failure is named, the others are kept
        return {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    return out if isinstance(out, dict) else {"error": "no answer"}


def marketing_tick(engine: Any, now: datetime, env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """One beat of the runtime's thread: the copy refreshed when it is due; a line for the log, or None."""
    now = aware(now)
    environ = dict(os.environ) if env is None else env
    from agentco.apps.seller.forms import form_tick                # lead forms' entries: the seller desk's Leads
    lines = [line for line in (_instagram(engine, now, environ), _ads(engine, now, environ),
                               form_tick(engine, now, environ)) if line]
    return "; ".join(lines) or None


def _ads(engine: Any, now: datetime, env: Mapping[str, str]) -> Optional[str]:
    """Each brand's ad account: its campaigns over the last 30 days and its days, kept beside its Instagram."""
    stats = engine._impl("ads").get("campaign_stats")
    if stats is None:
        return None
    from .models import MarketingAdDay, MarketingCampaign, MarketingSync
    store = engine.store
    names = ad_brands(env)
    if not names:
        return None                                     # no brand with an ad account
    setup = setup_of(env)
    with store.using():
        syncs = store.manager(MarketingSync)
        if not due(syncs.state(ADS_SOURCE), now, names, setup, first=ADS_SOURCE not in _BEGUN_HERE):
            return None
        syncs.started(ADS_SOURCE, now)
    _BEGUN_HERE.add(ADS_SOURCE)
    days: List[Dict[str, Any]] = []
    campaigns: Dict[str, List[Dict[str, Any]]] = {}
    failed: List[Dict[str, str]] = []
    for name in names:
        got = _call(stats, days=AD_DAYS - 1, by_day=True, **({"brand": name} if name else {}))
        if got.get("demo"):                             # demo data is never kept; asked again next beat (it is free)
            with store.using():
                store.manager(MarketingSync).failed(ADS_SOURCE, "demo", {"demo": True, "names": names, "setup": setup})
            return None
        if got.get("error"):
            failed.append({"brand": name, "error": str(got["error"])[:120]})
            continue
        days += ad_day_rows(name, got, now)
        campaigns[name] = campaign_rows(name, got, now)
        before = now.date() - timedelta(days=AD_DAYS)                # the 30 days before the window, read once
        with store.using():
            kept = store.manager(MarketingAdDay).kept(name, before - timedelta(days=AD_DAYS - 1), before)
        if kept < AD_DAYS:
            more = _call(stats, days=2 * AD_DAYS - 1, by_day=True, **({"brand": name} if name else {}))
            if not more.get("error") and not more.get("demo"):
                days += [r for r in ad_day_rows(name, more, now) if r["day"] <= before]
    counts = {"brands": len(names), "read": len(campaigns), "campaigns": sum(len(v) for v in campaigns.values()),
              "days": len(days), "failed": [f["brand"] or "-" for f in failed], "names": names, "setup": setup}
    with store.using():
        syncs = store.manager(MarketingSync)
        store.manager(MarketingAdDay).put(days)
        for name, rows in campaigns.items():
            store.manager(MarketingCampaign).replace(name, rows)
        if campaigns:
            syncs.succeeded(ADS_SOURCE, now, counts)
        else:
            syncs.failed(ADS_SOURCE, "; ".join(f"{f['brand'] or '-'}: {f['error']}" for f in failed) or "nothing read", counts)
    line = f"ads: {len(campaigns)}/{len(names)} ad account(s) read, {counts['campaigns']} campaigns"
    return line + (f"; not read: {', '.join(counts['failed'])}" if failed else "")


def _instagram(engine: Any, now: datetime, environ: Mapping[str, str]) -> Optional[str]:
    fns = engine._impl("social")
    account_stats = fns.get("account_stats")
    if account_stats is None:
        return None
    from .models import MarketingDay, MarketingPost, MarketingRival, MarketingStory, MarketingSync, MarketingThread
    store = engine.store
    names = ig_brands(environ)
    if not names:
        return None                                     # brands, none with an Instagram account yet
    setup = setup_of(environ)
    with store.using():
        syncs = store.manager(MarketingSync)
        state = syncs.state(SOURCE) or {}
        if not due(state, now, names, setup, first=SOURCE not in _BEGUN_HERE):
            return None
        syncs.started(SOURCE, now)
    _BEGUN_HERE.add(SOURCE)
    back = (state.get("counts") or {}) if isinstance(state.get("counts"), dict) else {}
    study_back = set(back.get("study_back") or [])            # brands whose own history was read STUDY_DAYS back
    rivals_back = set(back.get("rivals_back") or [])          # "brand|username" read RIVAL_DAYS back
    rivals_of = competitors(environ)
    rivals: List[Dict[str, Any]] = []
    days: List[Dict[str, Any]] = []
    series: List[Dict[str, Any]] = []
    posts: List[Dict[str, Any]] = []
    stories: List[Dict[str, Any]] = []
    threads: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []
    for name in names:
        kw = {"brand": name} if name else {}
        acc = _call(account_stats, days=1, audience=True, **kw)
        if acc.get("demo"):                             # demo data is never kept; asked again next beat (it is free)
            with store.using():
                store.manager(MarketingSync).failed(SOURCE, "demo", {"demo": True, "names": names, "setup": setup})
            return None
        if acc.get("error"):
            failed.append({"brand": name, "error": str(acc["error"])[:120]})
            continue
        today = day_row(name, acc, now)
        if fns.get("account_days"):
            got = _call(fns["account_days"], days=30, **kw)
            if not got.get("error") and not got.get("demo"):
                series += series_rows(name, got, now)
                t = got.get("totals") or {}
                today["totals"] = {**today["totals"], **{f"{k}_30d": t[k] for k in ("reach", "views", "new_followers")
                                                          if isinstance(t.get(k), (int, float))}}
        days.append(today)
        if fns.get("post_stats"):
            first = (name or "-") not in study_back             # once: its history, for the study and the 60 days
            got = _call(fns["post_stats"], **({"days": STUDY_DAYS, "limit": STUDY_POSTS} if first
                                               else {"days": POST_DAYS, "limit": 25}), **kw)
            if first and not got.get("error") and not got.get("demo"):
                study_back.add(name or "-")
            if not got.get("error") and not got.get("demo"):
                posts += post_rows(name, got, now)
        if fns.get("stories"):
            got = _call(fns["stories"], **kw)
            if not got.get("error") and not got.get("demo"):
                stories += story_rows(name, got, now)
        if fns.get("competitor_posts") and rivals_of.get(name):
            with store.using():                       # a competitor once a day: business discovery is rationed
                fresh = set(store.manager(MarketingRival).read_since(name, now - timedelta(hours=20)))
                kept = {r["username"]: r.get("posts") or [] for r in store.manager(MarketingRival).of_brand(name)}
            for username in rivals_of[name]:
                key = f"{name or '-'}|{username}"                # the first time RIVAL_DAYS back, then since the newest
                if username in fresh and key in rivals_back:     # read well today; the first read back never waits
                    continue
                days_back = rival_days(kept.get(username), now) if key in rivals_back else RIVAL_DAYS
                answer = _call(fns["competitor_posts"], username=username, limit=25, days=days_back, **kw)
                rivals.append(rival_row(name, username, answer, now, kept.get(username)))
                if not answer.get("error") and not answer.get("demo"):
                    rivals_back.add(key)
        if fns.get("direct_messages"):
            got = _call(fns["direct_messages"], days=THREAD_DAYS, limit=50, **kw)
            if not got.get("error") and not got.get("demo"):
                threads += thread_rows(name, got, now)
    counts = {"brands": len(names), "read": len(days), "posts": len(posts), "stories": len(stories),
              "threads": len(threads), "rivals": len(rivals),
              "failed": [f["brand"] or "-" for f in failed], "names": names, "setup": setup,
              "study_back": sorted(study_back), "rivals_back": sorted(rivals_back)}
    with store.using():
        syncs = store.manager(MarketingSync)
        store.manager(MarketingDay).put_series(series)
        store.manager(MarketingDay).put(days)
        store.manager(MarketingPost).put(posts)
        store.manager(MarketingStory).put(stories)
        store.manager(MarketingThread).put(threads)
        store.manager(MarketingRival).put(rivals)
        if days:
            syncs.succeeded(SOURCE, now, counts)
        else:
            syncs.failed(SOURCE, "; ".join(f"{f['brand'] or '-'}: {f['error']}" for f in failed) or "nothing read", counts)
    line = f"marketing: {len(days)}/{len(names)} brand(s) read, {len(posts)} posts, {len(threads)} Direct conversations"
    return line + (f"; not read: {', '.join(counts['failed'])}" if failed else "")
