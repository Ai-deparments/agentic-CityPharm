"""What works on one brand's Instagram account, as its own history shows it (the owner, 2026-11-16: «Instagram content
planner … instagram alogirtmini o'rganib borsin o'sha account uchun qanday ishlayotganini, iloji bo'richa boshida to'liq
analiz qilib olsin»).

Instagram does not say how it ranks; what it gives to each account shows in that account's own numbers. So the study
compares the brand's kept posts (marketing_posts: its history read once STUDY_DAYS back, then every hour) with each
other: which formats, weekdays, hours, topics and kinds of caption reached more people than the account's usual post,
which signals its best-reaching posts had more of than its weakest (shares, saves, comments, watch time: what the
algorithm rewards here), how reach moved month by month and with how many posts, and how the posts we promoted with
ads and the ones the planner published did. A group is compared only with at least MIN posts and named as a finding
only when it differs by LIFT or more; with few posts the study says so instead of guessing. Pure: rows in, numbers and
plain sentences out, so it learns again with every post kept.
"""

from __future__ import annotations

import re
from datetime import datetime
from statistics import median
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from agentco.apps.marketing.topics import OTHER, topics_of

MIN = 3                     # posts a group needs before it is compared
LIFT = 1.2                  # a group differs (better or worse) when its median reach is ±20 % of the usual post's
FEW = 10                    # fewer posts in all: every finding is a guess, said so
TOP = 5
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
HASHTAG = re.compile(r"#\w+")
ASK = re.compile(r"\?|izoh|yozing|direct|директ|пишите|комментар", re.I)


def _med(values: Iterable[Optional[float]]) -> Optional[float]:
    found = [float(v) for v in values if v is not None]
    return round(median(found), 1) if found else None


def _per100(part: float, reach: float) -> Optional[float]:
    return part / reach * 100 if reach else None


def _engagement(p: Mapping[str, Any]) -> Optional[float]:
    return _per100(p["likes"] + p["comments"] + p["shares"] + p["saves"], p["reach"])


def _group(posts: Sequence[Mapping[str, Any]], key: Callable[[Mapping[str, Any]], Any], usual: Optional[float],
           order: Optional[Sequence[Any]] = None) -> List[Dict[str, Any]]:
    """Posts grouped by `key`: each group's posts, median reach, engagement, saves+shares per 100 reached, watch time,
    and its reach against the usual post's (lift: 1.0 = as usual)."""
    groups: Dict[Any, List[Mapping[str, Any]]] = {}
    for p in posts:
        for k in (key(p) if isinstance(key(p), list) else [key(p)]):
            groups.setdefault(k, []).append(p)
    keys = [k for k in order if k in groups] if order else sorted(groups, key=lambda k: -len(groups[k]))
    out = []
    for k in keys:
        rows = groups[k]
        reach = _med(p["reach"] for p in rows)
        out.append({"group": k, "posts": len(rows), "median_reach": reach,
                    "median_engagement_pct": _med(_engagement(p) for p in rows),
                    "median_save_share_per_100": _med(_per100(p["saves"] + p["shares"], p["reach"]) for p in rows),
                    "median_watch_s": _med(p.get("watch_s") for p in rows),
                    "lift": round(reach / usual, 2) if reach is not None and usual else None})
    return out


def _caption_length(p: Mapping[str, Any]) -> str:
    n = len(str(p.get("caption") or ""))
    return "short (under 80 characters)" if n < 80 else "medium (80–200)" if n <= 200 else "long (over 200)"


def _hashtags(p: Mapping[str, Any]) -> str:
    n = len(HASHTAG.findall(str(p.get("caption") or "")))
    return "no hashtags" if n == 0 else "1–5 hashtags" if n <= 5 else "6 or more hashtags"


def _asks(p: Mapping[str, Any]) -> str:
    return "a question to the reader" if ASK.search(str(p.get("caption") or "")) else "no question to the reader"


def _signals(posts: Sequence[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    """The best-reaching third against the weakest third: each signal per 100 people reached (watch time for reels),
    and how many times more the best had — the signals Instagram answered with reach on this account."""
    ranked = sorted([p for p in posts if p["reach"]], key=lambda p: -p["reach"])
    third = len(ranked) // 3
    if third < MIN:
        return None
    best, weak = ranked[:third], ranked[-third:]
    rows = []
    for name, value in (("shares per 100 reached", lambda p: _per100(p["shares"], p["reach"])),
                        ("saves per 100 reached", lambda p: _per100(p["saves"], p["reach"])),
                        ("comments per 100 reached", lambda p: _per100(p["comments"], p["reach"])),
                        ("likes per 100 reached", lambda p: _per100(p["likes"], p["reach"])),
                        ("reel watch time, seconds", lambda p: p.get("watch_s"))):
        b, w = _med(value(p) for p in best), _med(value(p) for p in weak)
        if b is None or w is None:
            continue
        rows.append({"signal": name, "best_third": b, "weakest_third": w,
                     "times": round(b / w, 1) if w else None})
    rows.sort(key=lambda r: -(r["times"] or 0))
    return {"posts_each": third, "signals": rows}


def _months(posts: Sequence[Mapping[str, Any]], days: Sequence[Mapping[str, Any]],
            local: Callable[[datetime], datetime]) -> List[Dict[str, Any]]:
    """Each month: posts, posts a week, their median reach, and the followers it gained (the kept days)."""
    gained: Dict[str, int] = {}
    for d in days:
        if d.get("new_followers") is not None:
            key = str(d["day"])[:7]
            gained[key] = gained.get(key, 0) + int(d["new_followers"])
    out: Dict[str, List[Mapping[str, Any]]] = {}
    for p in posts:
        out.setdefault(local(p["posted_at"]).strftime("%Y-%m"), []).append(p)
    return [{"month": m, "posts": len(rows), "posts_a_week": round(len(rows) / 4.35, 1),
             "median_reach": _med(p["reach"] for p in rows), "followers_gained": gained.get(m)}
            for m, rows in sorted(out.items())]


def _brief(p: Mapping[str, Any], local: Callable[[datetime], datetime]) -> Dict[str, Any]:
    return {"date": local(p["posted_at"]).strftime("%Y-%m-%d %H:%M"), "kind": p["kind"],
            "caption": str(p.get("caption") or "")[:90], "link": p.get("link"), "reach": p["reach"],
            "views": p.get("views"), "shares": p["shares"], "saves": p["saves"], "comments": p["comments"],
            "watch_s": p.get("watch_s")}


def _findings(n: int, usual: Optional[float], tables: Mapping[str, List[Dict[str, Any]]],
              signals: Optional[Dict[str, Any]], months: List[Dict[str, Any]],
              promoted: List[Dict[str, Any]], planned: Optional[Dict[str, Any]]) -> List[str]:
    """The plain sentences an agent plans by: only groups of MIN posts or more that differ by LIFT, each with its
    numbers, so a claim always shows what it rests on."""
    out: List[str] = []
    if not n or not usual:
        return out
    labels = {"formats": "{g}s", "weekdays": "posts on {g}", "hours": "posts at {g}", "topics": "posts about «{g}»",
              "caption_length": "{g} captions", "hashtags": "posts with {g}", "asks": "captions with {g}"}
    for name, rows in tables.items():
        solid = [r for r in rows if r["posts"] >= MIN and r["lift"] is not None and r["group"] != OTHER]
        if len(solid) < 2:
            continue
        best, worst = max(solid, key=lambda r: r["lift"]), min(solid, key=lambda r: r["lift"])
        if best["lift"] >= LIFT:
            out.append(f"{labels[name].format(g=best['group']).capitalize()} reach {best['lift']}× the usual post "
                       f"(median {best['median_reach']:.0f} vs {usual:.0f}, {best['posts']} posts).")
        if worst["lift"] <= 1 / LIFT and worst is not best:
            out.append(f"{labels[name].format(g=worst['group']).capitalize()} reach less: {worst['lift']}× the usual "
                       f"post (median {worst['median_reach']:.0f}, {worst['posts']} posts).")
    if signals and signals["signals"]:
        top = signals["signals"][0]
        if top["times"] and top["times"] >= 1.5:
            out.append(f"What Instagram answers with reach here: {top['signal']} — the best-reaching third of posts had "
                       f"{top['times']}× the weakest third's ({top['best_third']} vs {top['weakest_third']}).")
    solid_months = [m for m in months if m["posts"] >= MIN and m["median_reach"] is not None]
    if len(solid_months) >= 3:
        first, last = solid_months[0], solid_months[-1]
        if first["median_reach"] and last["median_reach"] / first["median_reach"] >= LIFT:
            out.append(f"Reach is growing: a usual post reached {last['median_reach']:.0f} in {last['month']} against "
                       f"{first['median_reach']:.0f} in {first['month']}.")
        elif last["median_reach"] and first["median_reach"] / last["median_reach"] >= LIFT:
            out.append(f"Reach is falling: a usual post reached {last['median_reach']:.0f} in {last['month']} against "
                       f"{first['median_reach']:.0f} in {first['month']}.")
    if promoted:
        reach = _med(p["reach"] for p in promoted)
        out.append(f"Posts we promoted with ads ({len(promoted)}) reached {reach:.0f} people organically at the median "
                   f"against {usual:.0f} for the usual post: pick the next post to promote by this study, not by habit.")
    if planned and planned.get("published"):
        out.append(f"The planner published {planned['published']} post(s); those found among the kept posts reached "
                   f"{planned['median_reach']:.0f} at the median." if planned.get("median_reach") is not None else
                   f"The planner published {planned['published']} post(s); none is among the kept posts yet.")
    if n < FEW:
        out.append(f"Only {n} posts are kept: every difference above is a guess until there are more." if out else
                   f"Only {n} posts are kept: too few to say what works on this account yet (a guess at best).")
    return out


def study(brand: str, posts: Sequence[Mapping[str, Any]], local: Callable[[datetime], datetime],
          days: Sequence[Mapping[str, Any]] = (), followers: Optional[int] = None,
          promoted_ids: Sequence[str] = (), planned: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
    """The account's study from its kept posts (marketing_posts rows), its kept days (followers gained), the ids or
    links of the posts promoted with ads, and the planner's posts (status, link). `local` puts a time on the company's
    clock."""
    posts = sorted(posts, key=lambda p: p["posted_at"])
    n = len(posts)
    if not n:
        return {"brand": brand, "posts": 0, "findings": [],
                "notes": ["no post of this account is kept yet: the runtime reads its history once, then every hour"]}
    usual = _med(p["reach"] for p in posts)
    first, last = local(posts[0]["posted_at"]), local(posts[-1]["posted_at"])
    weeks = max((last - first).days / 7, 1)
    tables = {
        "formats": _group(posts, lambda p: p["kind"], usual),
        "weekdays": _group(posts, lambda p: WEEKDAYS[local(p["posted_at"]).weekday()], usual, WEEKDAYS),
        "hours": _group(posts, lambda p: f"{local(p['posted_at']).hour:02d}:00", usual,
                        [f"{h:02d}:00" for h in range(24)]),
        "topics": _group(posts, lambda p: topics_of(p.get("caption")), usual),
        "caption_length": _group(posts, _caption_length, usual,
                                 ["short (under 80 characters)", "medium (80–200)", "long (over 200)"]),
        "hashtags": _group(posts, _hashtags, usual, ["no hashtags", "1–5 hashtags", "6 or more hashtags"]),
        "asks": _group(posts, _asks, usual, ["a question to the reader", "no question to the reader"]),
    }
    signals = _signals(posts)
    months = _months(posts, days, local)
    ids = {str(i) for i in promoted_ids if i}
    promoted = [p for p in posts if str(p.get("media_id")) in ids
                or any(code and code in str(p.get("link") or "") for code in ids if not str(code).isdigit())]
    published = [q for q in planned if q.get("status") == "published"]
    links = {str(q.get("link")) for q in published if q.get("link")}
    planned_posts = [p for p in posts if str(p.get("link") or "") in links]
    planned_info = {"published": len(published), "found": len(planned_posts),
                    "median_reach": _med(p["reach"] for p in planned_posts)} if planned else None
    return {
        "brand": brand, "posts": n, "from": first.strftime("%Y-%m-%d"), "to": last.strftime("%Y-%m-%d"),
        "posts_a_week": round(n / weeks, 1), "followers": followers,
        "usual_post": {"median_reach": usual, "median_views": _med(p.get("views") for p in posts),
                       "median_engagement_pct": _med(_engagement(p) for p in posts),
                       "median_save_share_per_100": _med(_per100(p["saves"] + p["shares"], p["reach"]) for p in posts),
                       "median_reel_watch_s": _med(p.get("watch_s") for p in posts if p["kind"] == "reel"),
                       "reach_per_follower": round(usual / followers, 2) if usual and followers else None},
        **tables,
        "signals": signals, "months": months,
        "top_by_reach": [_brief(p, local) for p in sorted(posts, key=lambda p: -p["reach"])[:TOP]],
        "top_loved": [_brief(p, local) for p in sorted(posts, key=lambda p: -(p.get("score") or 0))[:TOP]],
        "weakest": [_brief(p, local) for p in sorted(posts, key=lambda p: p["reach"])[:3]] if n >= FEW else [],
        "promoted": [_brief(p, local) for p in promoted],
        "planned": planned_info,
        "findings": _findings(n, usual, tables, signals, months, [dict(p) for p in promoted], planned_info),
        "notes": [f"from this account's own {n} kept posts ({first:%Y-%m-%d} – {last:%Y-%m-%d}): medians, so one viral "
                  "post does not move them; a group is compared from 3 posts, a finding needs ±20 %; Instagram's own "
                  "rules are not published — this is what it did with THIS account's posts",
                  "lift = a group's median reach ÷ the usual post's; signals compare the best-reaching third with the "
                  "weakest third, per 100 people reached"],
    }
