"""Instagram (the company's business or creator account) through Meta's official Graph API:
https://developers.facebook.com/docs/instagram-platform

INSTAGRAM_MODE=mock   demo data for tests and demos: every answer says "demo": true; demo posts are kept in memory.
INSTAGRAM_MODE=real   the API with META_SYSTEM_USER_TOKEN (a system-user token from the company's own Meta Business
                      Manager) and META_IG_USER_ID (its Instagram business account). The token needs instagram_basic,
                      instagram_manage_insights, instagram_manage_comments, instagram_content_publish, pages_show_list
                      and pages_read_engagement. META_API_VERSION picks the Graph API version (default v25.0).

Nothing is stored: statistics and comments are read when asked. Comment authors are never passed on: what people want is
in the words, not in who wrote them. publish_post previews itself (dry_run) and the engine asks a person to approve the
exact post before it runs; its media are public links, or files of the company by name (one a person sent in a chat):
files.py. The calls follow the scripts Imir used live (marketing-agent/meta_agent).
`explore` (agentco/explore.py) reads the Graph API's other read endpoints (EXPLORE), on this account only.
"""

from __future__ import annotations

import json
import os
import random
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

MODE = os.environ.get("INSTAGRAM_MODE", "mock")
BASE = f"https://graph.facebook.com/{os.environ.get('META_API_VERSION', 'v25.0')}"
ACCOUNT_METRICS = ("reach", "profile_views", "accounts_engaged", "total_interactions", "likes", "comments", "shares", "saves",
                   "follows_and_unfollows", "website_clicks")
MEDIA_METRICS = {                        # by media_product_type; unsupported ones are found once and not asked again
    "REELS": ("reach", "views", "likes", "comments", "shares", "saved", "total_interactions", "ig_reels_avg_watch_time"),
    "FEED": ("reach", "views", "likes", "comments", "shares", "saved", "total_interactions", "profile_visits", "follows"),
    "STORY": ("reach", "views", "replies", "shares", "follows", "profile_visits", "link_clicks", "total_interactions"),
}
NAVIGATION = {"tap_forward": "taps_forward", "tap_back": "taps_back", "tap_exit": "exits", "swipe_forward": "next_account"}
STORY_NOTE = ("Instagram keeps a story and its numbers only for its 24 hours: these are the ones up now. The stories of "
              "the last 30 days, as the runtime kept them while they were up, are on brand_page. Meta gives other apps no "
              "likes of a story: what people did with it is its replies, shares, follows, profile visits and link taps "
              "(interactions is Meta's own count). exits_pct: of the views, how many left the stories there.")
KINDS = {"REELS": "reel", "CAROUSEL_ALBUM": "carousel", "IMAGE": "photo", "VIDEO": "video"}
RANKED = "ranked by what people do with a post: shares ×4, saves ×3, comments ×2, likes ×1, per 100 people reached"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WHEN_NOTE = ("best_hours and best_days: when these posts went up (the company's clock), by average reach; an hour or a "
             "day with one post says little. brand_page's best_times reads every kept post and story; planner:best_times "
             "says when the followers are online.")
_unsupported: Dict[str, set] = {}


WORDS = {                                # what a person reads (the approval preview, the result), in the company's language
    "photo": {"en": "a photo", "uz": "rasm", "ru": "фото"},
    "reel": {"en": "a reel", "uz": "reels", "ru": "рилс"},
    "story": {"en": "a story", "uz": "storis", "ru": "сторис"},
    "carousel": {"en": "a carousel of {n} slides", "uz": "{n} slaydli karusel", "ru": "карусель из {n} слайдов"},
    "said": {"en": "«{caption}» ({n} characters, {tags} hashtags)", "uz": "«{caption}» ({n} belgi, {tags} xeshteg)",
             "ru": "«{caption}» ({n} символов, {tags} хештегов)"},
    "no_caption": {"en": "no caption", "uz": "matnsiz", "ru": "без подписи"},
    "preview": {"en": "Publish {what} on Instagram {account}: {said}. Media: {url}",
                "uz": "Instagram {account} ga {what} joylash: {said}. Media: {url}",
                "ru": "Опубликовать {what} в Instagram {account}: {said}. Медиа: {url}"},
    "published": {"en": "Published {what} on {account}: {link}", "uz": "{account} ga {what} joylandi: {link}",
                  "ru": "{what} опубликовано в {account}: {link}"},
    "fitted": {"en": " Pictures of another shape keep all of it: the edges are filled, nothing is cut off.",
               "uz": " Boshqa o'lchamdagi rasm to'liq qoladi: chetlari to'ldiriladi, hech narsa kesilmaydi.",
               "ru": " Картинка другого формата остаётся целиком: края заполняются, ничего не обрезается."},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
}


def _t(key: str, **kw: Any) -> str:
    lang = os.environ.get("COMPANY_LANGUAGE", "en")
    return WORDS[key][lang if lang in ("uz", "ru", "en") else "en"].format(**kw)


class MetaError(Exception):
    pass


# ------------------------------------------------------------------ several brands (META_BRANDS)

# A company with several brands has one Instagram account per brand. META_BRANDS (JSON, in .env; the company's own
# data, never in a repository) names them:
#   {"brand1": {"name": "Brand 1", "instagram": "brand1_official", "ig_user_id": "1784…",
#               "ig_token": "IG_TOKEN_BRAND1", "page_id": "…", "ad_account_id": "…"}, …}
# "ig_token" is the NAME of the .env key holding that account's token: an Instagram-login token (IGAA…) is read through
# graph.instagram.com, a Facebook/Business one through graph.facebook.com; without it META_SYSTEM_USER_TOKEN is used.
# Every tool then takes `brand` (its key, name or Instagram username); account_stats without it answers for every brand.
# Without META_BRANDS the connector is the one account of META_IG_USER_ID, exactly as before.
_here = threading.local()


def _env(name: str) -> str:
    """A setting of the account being read: the brand's while a tool runs for one, else .env's."""
    over = getattr(_here, "over", None)
    if over is not None and name in over:
        return over[name]
    return os.environ.get(name, "")


def _base() -> str:
    host = "graph.instagram.com" if _env("META_SYSTEM_USER_TOKEN").startswith("IG") else "graph.facebook.com"
    return f"https://{host}/{os.environ.get('META_API_VERSION', 'v25.0')}"


def _brands() -> Dict[str, Dict[str, str]]:
    raw = os.environ.get("META_BRANDS", "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k).strip().lower(): {str(kk): str(vv) for kk, vv in v.items() if vv not in (None, "")}
            for k, v in data.items() if isinstance(v, dict)}


def _plain(text: Any) -> str:
    return re.sub(r"[\s@_.\-]", "", str(text or "").lower())


def _brand(name: Any) -> Optional[Tuple[str, Dict[str, str]]]:
    want = _plain(name)
    for key, b in _brands().items():
        if want and want in {_plain(key), _plain(b.get("name")), _plain(b.get("instagram"))}:
            return key, b
    return None


def _brand_names() -> List[str]:
    return [b.get("name") or k for k, b in _brands().items()]


def _which_brand() -> Dict[str, Any]:
    names = _brand_names()
    return {"error": f"this company has {len(names)} Instagram accounts: say which brand (brand=…): {', '.join(names)}",
            "brands": names}


def _no_brand(brand: Any) -> Dict[str, Any]:
    return {"error": f"no brand «{brand}» here: the brands are {', '.join(_brand_names())}", "brands": _brand_names()}


def _account_of(key: str, b: Dict[str, str]) -> Dict[str, str]:
    token_key = b.get("ig_token") or "META_SYSTEM_USER_TOKEN"
    return {"META_IG_USER_ID": b.get("ig_user_id", ""), "META_SYSTEM_USER_TOKEN": os.environ.get(token_key, ""),
            "_token_key": token_key, "_brand": b.get("name") or key}


@contextmanager
def _as(account: Dict[str, str]):
    before = getattr(_here, "over", None)
    _here.over = account
    try:
        yield
    finally:
        _here.over = before


@contextmanager
def _discovery():
    """Business discovery (competitors) exists only on graph.facebook.com: an Instagram-login brand borrows the
    company's Facebook token for it, with the same Instagram account."""
    if not _env("META_SYSTEM_USER_TOKEN").startswith("IG"):
        yield
        return
    fb = os.environ.get("META_SYSTEM_USER_TOKEN", "")
    if not fb or fb.startswith("IG"):
        raise MetaError("competitors are read through Instagram business discovery, which needs a Facebook (Meta "
                        "Business) token with instagram_basic: this brand has an Instagram-login token only")
    with _as(dict(getattr(_here, "over", None) or {}, META_SYSTEM_USER_TOKEN=fb)):
        yield


def _branded(fn: Callable[..., Any], every: Optional[Callable[..., Any]] = None) -> Callable[..., Any]:
    """The tool for one brand: `brand` picks it, one brand is always that one; with several and none named, `every`
    answers (account_stats: all of them) or the agent is told which brands there are."""
    def tool(*args: Any, brand: str = "", **kw: Any) -> Any:
        brands = _brands()
        if not brands:
            return fn(*args, **kw)
        named = str(brand or "").strip()
        if not named and len(brands) > 1:
            return every(fn, args, kw) if every else _which_brand()
        found = _brand(named) if named else next(iter(brands.items()))
        if not found:
            return _no_brand(named)
        key, b = found
        with _as(_account_of(key, b)):
            out = fn(*args, **kw)
        return dict(out, brand=b.get("name") or key) if isinstance(out, dict) else out
    tool.__name__, tool.__doc__ = fn.__name__, fn.__doc__
    return tool


def _first_brand(fn: Callable[..., Any], args: Any, kw: Dict[str, Any]) -> Any:
    key, b = next(iter(_brands().items()))
    with _as(_account_of(key, b)):
        return fn(*args, **kw)


def _every_account(fn: Callable[..., Any], args: Any, kw: Dict[str, Any]) -> Dict[str, Any]:
    """account_stats for every brand, one by one, with their sums."""
    rows, errors = [], []
    for key, b in _brands().items():
        name = b.get("name") or key
        with _as(_account_of(key, b)):
            out = fn(*args, **kw)
        if not isinstance(out, dict) or out.get("error"):
            errors.append({"brand": name, "error": out.get("error") if isinstance(out, dict) else str(out)})
        else:
            rows.append(dict(out, brand=name))
    totals: Dict[str, int] = {}
    for r in rows:
        for k, v in (r.get("totals") or {}).items():
            if isinstance(v, (int, float)):
                totals[k] = totals.get(k, 0) + v
    out: Dict[str, Any] = {"account": ", ".join(str(r.get("account")) for r in rows) or "-",
                           "followers": sum(_num(r.get("followers")) for r in rows),
                           "days": rows[0]["days"] if rows else max(1, min(int(kw.get("days") or 7), 30)),
                           "totals": totals, "brands": rows, "note": "each brand's account, and their sums"}
    if errors:
        out["errors"] = errors
    if rows:
        out["source"] = rows[0].get("source")
        if all(r.get("demo") for r in rows):
            out["demo"] = True
    return out

# ------------------------------------------------------------------ helpers

def _num(v: Any) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _clip(text: Any, n: int = 120) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def _tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(os.environ.get("COMPANY_TIMEZONE") or "Asia/Tashkent")
    except Exception:  # noqa: BLE001 — no time zone database: UTC+5 is Uzbekistan's
        return timezone(timedelta(hours=5))


def _other_network(network: Any) -> Optional[Dict[str, Any]]:
    """This connector is one Instagram account: another network is refused, not answered with Instagram's numbers."""
    name = str(network or "").strip().lower()
    if name in ("", "instagram", "ig"):
        return None
    return {"error": f"this company's social media system is its Instagram account only: {name} is not connected here "
                     "(a planner such as Metricool reads Facebook, TikTok, YouTube and the others)"}


def _missing() -> Optional[Dict[str, Any]]:
    token_key = _env("_token_key") or "META_SYSTEM_USER_TOKEN"
    need = [k for k, v in ((token_key, _env("META_SYSTEM_USER_TOKEN")), ("META_IG_USER_ID", _env("META_IG_USER_ID"))) if not v]
    who = f" ({_env('_brand')})" if _env("_brand") else ""
    return {"error": f"Instagram{who} is not connected yet: {', '.join(need)} missing in .env", "needs": need} if need else None


def _call(method: str, path: str, **params: Any) -> Dict[str, Any]:
    """One Graph API call. Errors carry Meta's message only, never the token or the address."""
    import httpx
    token = _env("META_SYSTEM_USER_TOKEN")
    params = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items() if v is not None}
    params["access_token"] = token
    base = _base()
    try:
        r = (httpx.get(f"{base}/{path}", params=params, timeout=60) if method == "GET"
             else httpx.post(f"{base}/{path}", data=params, timeout=60))
    except httpx.HTTPError as exc:
        raise MetaError(f"Meta API did not answer ({type(exc).__name__})") from None
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or (isinstance(body, dict) and body.get("error")):
        err = body.get("error") if isinstance(body, dict) else None
        msg = (err or {}).get("error_user_msg") or (err or {}).get("message") or f"HTTP {r.status_code}"
        raise MetaError(msg.replace(token, "***") if token else msg)
    return body


def _values(res: Dict[str, Any]) -> Dict[str, int]:
    """{metric: value} from an insights answer (both the series and the total_value shapes)."""
    out = {}
    for item in res.get("data", []):
        if item.get("total_value") is not None:
            out[item.get("name")] = _num(item["total_value"].get("value"))
        else:
            out[item.get("name")] = sum(_num(v.get("value")) for v in item.get("values") or [])
    return out


def _media_insights(media_id: str, product: str) -> Dict[str, int]:
    kind = product if product in ("REELS", "STORY") else "FEED"
    metrics = [m for m in MEDIA_METRICS[kind] if m not in _unsupported.get(kind, set())]
    try:
        return _values(_call("GET", f"{media_id}/insights", metric=",".join(metrics)))
    except MetaError:
        out, bad = {}, _unsupported.setdefault(kind, set())
        for m in metrics:                               # one by one: remember what this account's posts do not have
            try:
                out.update(_values(_call("GET", f"{media_id}/insights", metric=m)))
            except MetaError:
                bad.add(m)
        return out


def _row(m: Dict[str, Any], ins: Dict[str, int]) -> Dict[str, Any]:
    when = datetime.strptime(m["timestamp"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).astimezone(_tz())
    kind = "reel" if m.get("media_product_type") == "REELS" else KINDS.get(m.get("media_type"), "photo")
    reach = ins.get("reach", 0)
    likes, comments = ins.get("likes", m.get("like_count", 0)) or 0, ins.get("comments", m.get("comments_count", 0)) or 0
    shares, saves = ins.get("shares", 0), ins.get("saved", 0)
    return {"id": m["id"], "date": when.strftime("%Y-%m-%d %H:%M"), "hour": when.hour, "type": kind,
            "caption": _clip(m.get("caption")), "link": m.get("permalink"), "reach": reach, "views": ins.get("views", 0),
            "likes": likes, "comments": comments, "shares": shares, "saves": saves,
            "watch_s": round(ins.get("ig_reels_avg_watch_time", 0) / 1000, 1) if ins.get("ig_reels_avg_watch_time") else None,
            "follows": ins.get("follows", 0), "profile_visits": ins.get("profile_visits", 0)}


def _summary(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Engagement, the 'love' score, averages by format, best hours, top and bottom posts."""
    for r in rows:
        reach = max(r["reach"], 1)
        r["engagement_pct"] = round((r["likes"] + r["comments"] + r["shares"] + r["saves"]) / reach * 100, 2)
        r["score"] = round((r["shares"] * 4 + r["saves"] * 3 + r["comments"] * 2 + r["likes"]) / reach * 100, 1)
    by_format: Dict[str, Dict[str, Any]] = {}
    for kind in sorted({r["type"] for r in rows}):
        mine = [r for r in rows if r["type"] == kind]
        by_format[kind] = {"posts": len(mine), "avg_reach": round(sum(r["reach"] for r in mine) / len(mine)),
                           "avg_engagement_pct": round(sum(r["engagement_pct"] for r in mine) / len(mine), 2),
                           "avg_shares": round(sum(r["shares"] for r in mine) / len(mine), 1),
                           "avg_saves": round(sum(r["saves"] for r in mine) / len(mine), 1)}
    def when(key: Any, label: Callable[[Any], str]) -> List[Dict[str, Any]]:
        groups: Dict[Any, List[Dict[str, Any]]] = {}
        for r in rows:
            groups.setdefault(key(r), []).append(r)
        return sorted(({"posts": len(v), "avg_reach": round(sum(r["reach"] for r in v) / len(v)),
                        "avg_engagement_pct": round(sum(r["engagement_pct"] for r in v) / len(v), 2), **label(k)}
                       for k, v in groups.items()), key=lambda x: -x["avg_reach"])[:3]
    best_hours = when(lambda r: r["hour"], lambda h: {"hour": f"{h:02d}:00"})
    best_days = when(lambda r: datetime.strptime(r["date"][:10], "%Y-%m-%d").weekday(), lambda d: {"day": WEEKDAYS[d]})
    ranked = sorted(rows, key=lambda r: (-r["score"], -r["reach"]))
    brief = lambda r: {k: r[k] for k in ("id", "date", "type", "caption", "link", "reach", "shares", "saves", "score")}  # noqa: E731
    return {"by_format": by_format, "best_hours": best_hours, "best_days": best_days, "when_note": WHEN_NOTE,
            "top": [brief(r) for r in ranked[:5]],
            "bottom": [brief(r) for r in ranked[-3:][::-1]] if len(ranked) > 5 else [], "how_ranked": RANKED}


def _hashtags(caption: str) -> int:
    return len(re.findall(r"#\w+", caption or ""))


# ------------------------------------------------------------------ demo data

DEMO_ACCOUNT = "@demo_brand"
DEMO_CAPTIONS = [
    "Yangi ta'm keldi! Sinab ko'rdingizmi? 🔥", "Ertalabki kayfiyat ☀️ Siz kuningizni nima bilan boshlaysiz?",
    "3 ta sabab: nega mijozlarimiz qaytib kelishadi 👇", "Oshxonamiz ichidan: hammasi qanday tayyorlanadi 👀",
    "Aksiya: 2 ta xaridga 1 ta sovg'a 🎁 Faqat hafta oxirigacha", "Mijozimiz fikri ❤️ Rahmat, sizlar uchun ishlaymiz",
    "Dam olish kunlari rejangiz qanday?", "Jamoamiz bilan tanishing 👋", "Narxlar yangilandi — batafsil profilda",
    "Qaysi birini tanlaysiz: A yoki B? Izohda yozing 👇", "Yetkazib berish endi Chilonzor va Yunusobodda ham 🚚",
    "Kechki taklif: 19:00 dan keyin chegirma", "Qanday saqlash kerak: 4 ta foydali maslahat", "Bayramingiz muborak! 🎉",
    "Yangi filial ochildi! Manzil profilda 📍", "Birinchi buyurtmangizga 10% chegirma — promo kod DEMO10"]
DEMO_KINDS = ["reel", "photo", "carousel", "reel", "photo", "reel", "photo", "reel", "photo", "carousel", "reel", "photo",
              "carousel", "photo", "reel", "photo"]
DEMO_COMMENTS = [(0, "Narxi qancha?"), (0, "Сколько стоит?"), (4, "Aksiya qachongacha?"), (4, "Promo kod ishlamadi 😕"),
                 (10, "Sergeli tumaniga yetkazib berasizlarmi?"), (10, "Доставка есть в Юнусабад?"),
                 (14, "Samarqandda ham ochinglar iltimos!"), (14, "Qayerdan sotib olsa bo'ladi?"),
                 (0, "Oldingi ta'mi yaxshiroq edi 😕"), (3, "Juda mazali ekan, rahmat!"), (3, "Zo'r video 🔥"),
                 (3, "Порция стала меньше"), (1, "Kichik o'lchamini ham chiqaringlar"), (9, "Vegetarian variant bormi?"),
                 (11, "Buyurtma 1 soat kechikdi"), (5, "Sifat a'lo 👍"), (9, "B variant albatta!"), (0, "Narxini yozib qo'yinglar"),
                 (15, "Chegirma yetkazib berishga ham amal qiladimi?"), (7, "Dam olish kunlari soat nechagacha ishlaysizlar?")]
_demo_posts: List[Dict[str, Any]] = []


def _demo() -> List[Dict[str, Any]]:
    """16 posts over the last month, the same every run: one viral reel, one weak post, carousels that get saved."""
    if _demo_posts:
        return _demo_posts
    rnd = random.Random(7)
    now = datetime.now(_tz()).replace(minute=0, second=0, microsecond=0)
    for i, (kind, caption) in enumerate(zip(DEMO_KINDS, DEMO_CAPTIONS)):
        when = (now - timedelta(days=i * 2 + 1)).replace(hour=rnd.choice([9, 12, 13, 18, 19, 20, 21]))
        base = {"reel": (2500, 9000), "carousel": (1200, 3200), "photo": (700, 2200)}[kind]
        reach = rnd.randint(*base)
        likes = int(reach * rnd.uniform(0.03, 0.07))
        post = {"id": f"demo-post-{i + 1}", "type": kind, "when": when, "caption": caption,
                "link": f"https://www.instagram.com/p/DEMO{i + 1:03d}/", "reach": reach,
                "views": int(reach * rnd.uniform(1.3, 2.2)) if kind == "reel" else int(reach * rnd.uniform(1.1, 1.4)),
                "likes": likes, "comments": int(likes * rnd.uniform(0.03, 0.1)),
                "shares": int(reach * rnd.uniform(0.004, 0.02 if kind == "reel" else 0.01)),
                "saves": int(reach * (rnd.uniform(0.012, 0.03) if kind == "carousel" else rnd.uniform(0.003, 0.012))),
                "watch_s": round(rnd.uniform(4.5, 11.0), 1) if kind == "reel" else None,
                "follows": int(reach * rnd.uniform(0.001, 0.004)), "profile_visits": int(reach * rnd.uniform(0.01, 0.03))}
        _demo_posts.append(post)
    _demo_posts[3].update(reach=38400, views=71200, likes=2650, comments=188, shares=910, saves=420, watch_s=12.4,
                          follows=310, profile_visits=1480)                       # behind the scenes: the viral one
    _demo_posts[8].update(reach=540, views=610, likes=12, comments=1, shares=0, saves=1, follows=0, profile_visits=4)
    return _demo_posts


def _demo_row(p: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": p["id"], "date": p["when"].strftime("%Y-%m-%d %H:%M"), "hour": p["when"].hour, "type": p["type"],
            "caption": _clip(p["caption"]), "link": p["link"], "reach": p["reach"], "views": p["views"], "likes": p["likes"],
            "comments": p["comments"], "shares": p["shares"], "saves": p["saves"], "watch_s": p["watch_s"],
            "follows": p["follows"], "profile_visits": p["profile_visits"]}


# ------------------------------------------------------------------ tools

def account_stats(days: int = 7, audience: bool = False, network: str = "") -> Dict[str, Any]:
    if _other_network(network):
        return _other_network(network)  # type: ignore[return-value]
    days = max(1, min(int(days or 7), 30))
    if MODE == "mock":
        since = datetime.now(_tz()) - timedelta(days=days)
        recent = [p for p in _demo() if p["when"] >= since]
        reach = int(sum(p["reach"] for p in recent) * 1.35) + 900 * days
        out: Dict[str, Any] = {
            "account": DEMO_ACCOUNT, "followers": 12480, "posts_total": 214, "days": days,
            "totals": {"reach": reach, "profile_views": int(reach * 0.031), "accounts_engaged": int(reach * 0.052),
                       "total_interactions": sum(p["likes"] + p["comments"] + p["shares"] + p["saves"] for p in recent),
                       "likes": sum(p["likes"] for p in recent), "comments": sum(p["comments"] for p in recent),
                       "shares": sum(p["shares"] for p in recent), "saves": sum(p["saves"] for p in recent),
                       "follows_and_unfollows": sum(p["follows"] for p in recent) - 9 * days,
                       "website_clicks": int(reach * 0.004)},
            "demo": True, "source": "Instagram (demo data)"}
        if audience:
            out["audience"] = {"age": [["25-34", 41], ["18-24", 27], ["35-44", 19], ["45-54", 8], ["55+", 5]],
                               "gender": [["F", 58], ["M", 42]],
                               "city": [["Tashkent", 58], ["Samarkand", 9], ["Fergana", 6], ["Andijan", 5], ["Namangan", 4]],
                               "unit": "% of followers"}
        return out
    if _missing():
        return _missing()  # type: ignore[return-value]
    ig = _env("META_IG_USER_ID")
    try:
        prof = _call("GET", ig, fields="username,followers_count,follows_count,media_count")
        until = int(time.time())
        since = until - days * 86400
        totals: Dict[str, int] = {}
        for m in ACCOUNT_METRICS:
            try:
                totals.update(_values(_call("GET", f"{ig}/insights", metric=m, period="day", since=since, until=until)))
            except MetaError:
                try:
                    totals.update(_values(_call("GET", f"{ig}/insights", metric=m, period="day", metric_type="total_value",
                                                since=since, until=until)))
                except MetaError:
                    pass
        out = {"account": "@" + str(prof.get("username")), "followers": prof.get("followers_count"),
               "posts_total": prof.get("media_count"), "days": days, "totals": totals, "source": "Instagram (Meta Graph API)"}
        if audience:
            groups: Dict[str, Any] = {}
            for b in ("age", "gender", "city"):
                try:
                    res = _call("GET", f"{ig}/insights", metric="follower_demographics", period="lifetime",
                                metric_type="total_value", breakdown=b)
                except MetaError:
                    continue
                for item in res.get("data", []):
                    rows = ((item.get("total_value") or {}).get("breakdowns") or [{}])[0].get("results") or []
                    total = sum(_num(x.get("value")) for x in rows) or 1
                    groups[b] = sorted(([x["dimension_values"][0], round(_num(x.get("value")) * 100 / total)] for x in rows
                                        if x.get("dimension_values")), key=lambda p: -p[1])[:6]
            out["audience"] = dict(groups, unit="% of followers")
        return out
    except MetaError as exc:
        return {"error": str(exc)}


def _day_of(end_time: Any) -> str:
    """Meta dates a day's value by the moment that day ended (in its own time zone): the day is the one before."""
    try:
        when = datetime.strptime(str(end_time)[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return ""
    return (when - timedelta(days=1)).strftime("%Y-%m-%d")


def account_days(days: int = 30, network: str = "") -> Dict[str, Any]:
    """The account day by day: each day's reach and new followers (Instagram keeps these 30 days), and over the period
    the people reached (each once) and the views of its posts and stories."""
    if _other_network(network):
        return _other_network(network)  # type: ignore[return-value]
    days = max(1, min(int(days or 30), 30))
    if MODE == "mock":
        rnd = random.Random(5)
        today = datetime.now(_tz()).date()
        rows = [{"day": (today - timedelta(days=days - i)).isoformat(), "reach": rnd.randint(900, 4200),
                 "new_followers": rnd.randint(5, 60)} for i in range(days)]
        reach = sum(r["reach"] for r in rows)
        return {"account": DEMO_ACCOUNT, "followers": 12480, "days": rows,
                "totals": {"reach": int(reach * 0.55), "views": int(reach * 2.4),
                           "new_followers": sum(r["new_followers"] for r in rows)},
                "demo": True, "source": "Instagram (demo data)"}
    if _missing():
        return _missing()  # type: ignore[return-value]
    ig = _env("META_IG_USER_ID")
    until = int(time.time())
    since = until - days * 86400
    try:
        prof = _call("GET", ig, fields="username,followers_count")
    except MetaError as exc:
        return {"error": str(exc)}
    series: Dict[str, Dict[str, Any]] = {}
    for metric, key in (("reach", "reach"), ("follower_count", "new_followers")):
        try:                                            # follower_count: only accounts with 100 followers or more
            res = _call("GET", f"{ig}/insights", metric=metric, period="day", since=since, until=until)
        except MetaError:
            continue
        for item in res.get("data", []):
            for v in item.get("values") or []:
                day = _day_of(v.get("end_time"))
                if day:
                    series.setdefault(day, {"day": day, "reach": None, "new_followers": None})[key] = _num(v.get("value"))
    totals: Dict[str, Any] = {}
    for metric in ("reach", "views"):
        try:
            totals.update(_values(_call("GET", f"{ig}/insights", metric=metric, period="day", metric_type="total_value",
                                        since=since, until=until)))
        except MetaError:
            pass
    rows = sorted(series.values(), key=lambda r: r["day"])
    gained = [r["new_followers"] for r in rows if r["new_followers"] is not None]
    totals["new_followers"] = sum(gained) if gained else None
    return {"account": "@" + str(prof.get("username")), "followers": prof.get("followers_count"), "days": rows,
            "totals": totals, "source": "Instagram (Meta Graph API)"}


POST_PAGE = 50                      # posts asked of Meta in one page


def post_stats(days: int = 30, limit: int = 25, network: str = "") -> Dict[str, Any]:
    """Our own posts of the last `days` (at most 365) with their numbers, at most `limit` (at most 200): above one page,
    read page by page (the account's history studied once, the owner, 2026-11-16: «iloji boricha boshida to'liq
    analiz»); each post's insights are one call, so a long read is a long one."""
    if _other_network(network):
        return _other_network(network)  # type: ignore[return-value]
    days, limit = max(1, min(int(days or 30), 365)), max(1, min(int(limit or 25), 200))
    since = datetime.now(_tz()) - timedelta(days=days)
    if MODE == "mock":
        rows = [_demo_row(p) for p in _demo() if p["when"] >= since][:limit]
        return dict({"account": DEMO_ACCOUNT, "days": days, "posts": rows}, **_summary(rows),
                    demo=True, source="Instagram (demo data)")
    if _missing():
        return _missing()  # type: ignore[return-value]
    ig = _env("META_IG_USER_ID")
    try:
        rows: List[Dict[str, Any]] = []
        after, done, more = "", False, False
        while not done:
            res = _call("GET", f"{ig}/media", limit=min(limit, POST_PAGE), **({"after": after} if after else {}),
                        fields="id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count")
            page = res.get("data") or []
            for m in page:
                if m.get("media_product_type") == "STORY":
                    continue
                when = datetime.strptime(str(m.get("timestamp") or "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                if when < since:                         # the newest come first: an older one ends the read
                    done = True
                    break
                if len(rows) >= limit:                   # one more of the period, beyond the limit
                    more = done = True
                    break
                rows.append(_row(m, _media_insights(m["id"], m.get("media_product_type") or "FEED")))
            after = ((res.get("paging") or {}).get("cursors") or {}).get("after") or ""
            more = more or (not done and bool(page) and bool(after) and len(rows) >= limit)   # the limit met at a page's end
            done = done or not page or not after or len(rows) >= limit
        out = dict({"account": ig, "days": days, "posts": rows}, **_summary(rows), source="Instagram (Meta Graph API)")
        if more:                                         # never a "best of the period" from its newest posts alone
            out["more_in_period"] = True                 # (2026-11-25: SMM ranked 50 of 138, the month's best not among them)
            out["note"] = (f"only the newest {len(rows)} posts of the last {days} days were read: there are more. For the "
                           f"whole period ask again with limit={min(200, max(limit * 3, 100))} (at most 200), or say the "
                           f"answer covers the newest {len(rows)} only")
        return out
    except MetaError as exc:
        return {"error": str(exc)}


def _navigation(media_id: str) -> Dict[str, int]:
    """How people moved through one story: taps forward and back, exits, swipes to the next account."""
    try:
        res = _call("GET", f"{media_id}/insights", metric="navigation", breakdown="story_navigation_action_type")
    except MetaError:
        return {}
    out: Dict[str, int] = {}
    for item in res.get("data", []):
        for b in (item.get("total_value") or {}).get("breakdowns") or []:
            for r in b.get("results") or []:
                name = NAVIGATION.get(str((r.get("dimension_values") or [""])[0]).lower())
                if name:
                    out[name] = out.get(name, 0) + _num(r.get("value"))
    return out


def _story_row(sid: str, when: datetime, kind: str, link: Any, ins: Dict[str, int], nav: Dict[str, int]) -> Dict[str, Any]:
    views = ins.get("views", 0)
    row: Dict[str, Any] = {"id": sid, "date": when.strftime("%Y-%m-%d %H:%M"), "type": kind, "link": link,
                           "reach": ins.get("reach", 0), "views": views, "replies": ins.get("replies", 0),
                           "shares": ins.get("shares", 0), "follows": ins.get("follows", 0),
                           "profile_visits": ins.get("profile_visits", 0), "link_clicks": ins.get("link_clicks", 0),
                           "interactions": ins.get("total_interactions", 0)}
    row.update({k: nav.get(k, 0) for k in NAVIGATION.values()})
    row["exits_pct"] = round(nav.get("exits", 0) / views * 100, 1) if views and nav else None
    return row


def _story_totals(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {"stories": 0}
    out: Dict[str, Any] = {"stories": len(rows), "avg_reach": round(sum(r["reach"] for r in rows) / len(rows)),
                           "avg_views": round(sum(r["views"] for r in rows) / len(rows))}
    for k in ("replies", "shares", "follows", "profile_visits", "link_clicks", "exits"):
        out[k] = sum(r.get(k) or 0 for r in rows)
    return out


def stories(network: str = "") -> Dict[str, Any]:
    """The stories up now (the last 24 hours) with each one's numbers and how people moved through it."""
    if _other_network(network):
        return _other_network(network)  # type: ignore[return-value]
    if MODE == "mock":
        rnd = random.Random(13)
        now = datetime.now(_tz()).replace(second=0, microsecond=0)
        rows = []
        for i, hours in enumerate((2, 5, 9, 20)):
            views = rnd.randint(900, 2600)
            nav = {"taps_forward": int(views * rnd.uniform(0.4, 0.7)), "taps_back": int(views * rnd.uniform(0.01, 0.05)),
                   "exits": int(views * rnd.uniform(0.05, 0.2)), "next_account": int(views * rnd.uniform(0.05, 0.15))}
            ins = {"reach": int(views * rnd.uniform(0.8, 0.95)), "views": views, "replies": rnd.randint(0, 9),
                   "shares": rnd.randint(0, 12), "follows": rnd.randint(0, 4), "profile_visits": rnd.randint(5, 60),
                   "link_clicks": rnd.randint(0, 30) if i == 1 else 0}
            ins["total_interactions"] = ins["replies"] + ins["shares"]
            rows.append(_story_row(f"demo-story-{i + 1}", now - timedelta(hours=hours), "video" if i % 2 == 0 else "photo",
                                   None, ins, nav))
        return {"account": DEMO_ACCOUNT, "count": len(rows), "stories": rows, "totals": _story_totals(rows),
                "note": STORY_NOTE, "demo": True, "source": "Instagram (demo data)"}
    if _missing():
        return _missing()  # type: ignore[return-value]
    ig = _env("META_IG_USER_ID")
    try:
        prof = _call("GET", ig, fields="username")
        res = _call("GET", f"{ig}/stories", fields="id,media_type,media_product_type,timestamp,permalink", limit=50)
        rows = []
        for m in res.get("data", []):
            when = datetime.strptime(m["timestamp"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).astimezone(_tz())
            rows.append(_story_row(m["id"], when, "video" if m.get("media_type") == "VIDEO" else "photo", m.get("permalink"),
                                   _media_insights(m["id"], "STORY"), _navigation(m["id"])))
    except MetaError as exc:
        return {"error": str(exc)}
    rows.sort(key=lambda r: r["date"], reverse=True)
    return {"account": "@" + str(prof.get("username")), "count": len(rows), "stories": rows, "totals": _story_totals(rows),
            "note": STORY_NOTE, "source": "Instagram (Meta Graph API)"}


def comments(days: int = 7, limit: int = 100, network: str = "") -> Dict[str, Any]:
    """Comments on the company's own recent posts, without who wrote them."""
    if _other_network(network):
        return _other_network(network)  # type: ignore[return-value]
    days, limit = max(1, min(int(days or 7), 30)), max(1, min(int(limit or 100), 300))
    note = "Authors are left out on purpose. Group the comments by theme, count them, quote short examples."
    if MODE == "mock":
        posts = _demo()
        rnd = random.Random(11)
        out = []
        for idx, text in DEMO_COMMENTS:
            p = posts[idx]
            when = p["when"] + timedelta(hours=rnd.randint(1, 30))
            if when >= datetime.now(_tz()) - timedelta(days=days):
                out.append({"post": p["link"], "post_caption": _clip(p["caption"], 60), "text": text,
                            "date": when.strftime("%Y-%m-%d %H:%M"), "likes": rnd.randint(0, 14), "answered": rnd.random() < 0.35})
        out = out[:limit]
        return {"days": days, "count": len(out), "unanswered": sum(1 for c in out if not c["answered"]), "comments": out,
                "note": note, "demo": True, "source": "Instagram (demo data)"}
    if _missing():
        return _missing()  # type: ignore[return-value]
    ig = _env("META_IG_USER_ID")
    cutoff = time.time() - days * 86400
    try:
        me = str(_call("GET", ig, fields="username").get("username") or "")
        media = _call("GET", f"{ig}/media", fields="id,caption,permalink,timestamp", limit=15).get("data", [])
        out = []
        for m in media:
            got = _call("GET", f"{m['id']}/comments", fields="text,timestamp,like_count,username,replies.limit(1){id}", limit=50)
            for c in got.get("data", []):
                stamp = datetime.strptime(c["timestamp"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                if stamp.timestamp() < cutoff or (me and c.get("username") == me):
                    continue                                    # too old, or the company's own reply
                out.append({"post": m.get("permalink"), "post_caption": _clip(m.get("caption"), 60), "text": c.get("text"),
                            "date": stamp.astimezone(_tz()).strftime("%Y-%m-%d %H:%M"), "likes": c.get("like_count", 0),
                            "answered": bool((c.get("replies") or {}).get("data"))})
                if len(out) >= limit:
                    break
            if len(out) >= limit:
                break
        return {"days": days, "count": len(out), "unanswered": sum(1 for c in out if not c["answered"]), "comments": out,
                "note": note, "source": "Instagram (Meta Graph API)"}
    except MetaError as exc:
        return {"error": str(exc)}


RIVAL_PAGES = 8                     # a read back `days`: at most this many pages of posts (25 a page)


def competitor_posts(username: str, limit: int = 12, network: str = "", days: int = 0) -> Dict[str, Any]:
    """A competitor's public business account through Instagram business discovery (official; no scraping). `days`:
    every post of the last N days (at most 90), read page by page (RIVAL_PAGES of 25 at most), for the Analytics page
    that compares 60 days of theirs with ours (the owner, 2026-11-16: «boshida 60 kun ichidagisini, keyin harkuni»);
    without it the latest `limit` posts, as before."""
    if _other_network(network):
        return _other_network(network)  # type: ignore[return-value]
    username = str(username or "").strip().lstrip("@")
    limit = max(1, min(int(limit or 12), 30))
    try:
        days = max(0, min(int(days or 0), 90))
    except (TypeError, ValueError):
        days = 0
    if days:
        limit = 25
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", username):
        return {"error": "give the competitor's Instagram username, e.g. @brand"}
    since = (datetime.now(_tz()) - timedelta(days=days)).astimezone(timezone.utc).strftime("%Y-%m-%d") if days else ""
    if MODE == "mock":
        rnd = random.Random(sum(map(ord, username)))
        followers = rnd.randint(5000, 80000)
        now = datetime.now(_tz())
        media = []
        for i in range(max(limit, days)):
            kind = rnd.choice(["reel", "reel", "photo", "carousel"])
            likes = int(followers * rnd.uniform(0.004, 0.03) * (2.2 if kind == "reel" else 1))
            media.append({"caption": rnd.choice(["Yangi mahsulot 🔥", "Aksiya faqat bugun!", "Mijozlarimiz fikri",
                                                  "Qanday tayyorlanadi 👀", "Savolingiz bormi? Izohda yozing"]),
                          "media_type": {"reel": "VIDEO", "photo": "IMAGE", "carousel": "CAROUSEL_ALBUM"}[kind],
                          "media_product_type": "REELS" if kind == "reel" else "FEED", "like_count": likes,
                          "comments_count": int(likes * rnd.uniform(0.02, 0.08)),
                          "timestamp": (now - timedelta(days=i * rnd.uniform(1.2, 2.6))).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                          "permalink": f"https://www.instagram.com/p/{username[:4].upper()}{i:03d}/"})
        media = [m for m in media if not since or m["timestamp"][:10] >= since][:None if days else limit]
        data = {"username": username, "name": username.replace("_", " ").title(), "followers_count": followers,
                "media_count": rnd.randint(120, 900), "media": {"data": media}}
        return dict(_competitor(data), demo=True, source="Instagram business discovery (demo data)")
    if _missing():
        return _missing()  # type: ignore[return-value]

    def fields(after: str) -> str:
        page = f".after({after})" if after else ""
        return ("business_discovery.username(%s){username,name,followers_count,media_count,media%s.limit(%d)"
                "{caption,media_type,media_product_type,like_count,comments_count,timestamp,permalink}}"
                % (username, page, limit))

    def read(after: str = "") -> Tuple[Dict[str, Any], str]:
        try:
            with _discovery():
                return _call("GET", _env("META_IG_USER_ID"), fields=fields(after)).get("business_discovery") or {}, ""
        except MetaError as exc:
            if not _no_permission(exc):
                raise
            found = _discover_elsewhere(fields(after))           # this brand's account is not one the token reaches
            if found is None:
                raise PermissionError(str(exc)) from None
            return found
    try:
        data, via = read()
        media = list((data.get("media") or {}).get("data") or [])
        cursor = (((data.get("media") or {}).get("paging") or {}).get("cursors") or {}).get("after") or ""
        pages = 1
        while days and media and cursor and pages < RIVAL_PAGES \
                and min(str(m.get("timestamp") or "")[:10] for m in media) >= since:
            more, _ = read(cursor)
            got = list((more.get("media") or {}).get("data") or [])
            if not got:
                break
            media += got
            cursor = (((more.get("media") or {}).get("paging") or {}).get("cursors") or {}).get("after") or ""
            pages += 1
    except PermissionError as exc:
        return {"error": "the company's Meta token cannot read other accounts: business discovery needs a "
                         "Facebook (Meta Business) token with instagram_basic and instagram_manage_insights, "
                         f"linked to this Instagram account ({exc})"}
    except MetaError as exc:
        return {"error": f"@{username} was not found, or it is a personal/private account (only business and creator "
                         f"accounts can be read): {exc}"}
    if days:
        media = [m for m in media if str(m.get("timestamp") or "")[:10] >= since]
    out = dict(_competitor(dict(data, media={"data": media})), source="Instagram business discovery (Meta Graph API)")
    if days:
        out["days"] = days
    if via:
        out["read_through"] = f"@{via}: this brand's own Instagram account is not linked to the company's Meta token yet"
    return out


def _no_permission(exc: Exception) -> bool:
    e = str(exc).lower()
    return "permission" in e or "unsupported get request" in e


def _discover_elsewhere(fields: str) -> Optional[Tuple[Dict[str, Any], str]]:
    """Business discovery reads public numbers, so any Instagram account the company's token reaches can do the lookup:
    when the brand's own account is not one of them yet (its Facebook page not linked), another brand's account does
    it. (the answer, that account's username), or None when no account can."""
    mine = _env("META_IG_USER_ID")
    for key, b in _brands().items():
        account = _account_of(key, b)
        if not account["META_IG_USER_ID"] or account["META_IG_USER_ID"] == mine:
            continue
        try:
            with _as(account), _discovery():
                data = _call("GET", _env("META_IG_USER_ID"), fields=fields).get("business_discovery") or {}
        except MetaError as exc:
            if _no_permission(exc):
                continue
            raise
        return data, (b.get("instagram") or b.get("name") or key).lstrip("@")
    return None


def _competitor(data: Dict[str, Any]) -> Dict[str, Any]:
    followers = max(_num(data.get("followers_count")), 1)
    posts = []
    for m in (data.get("media") or {}).get("data", []):
        kind = "reel" if m.get("media_product_type") == "REELS" else KINDS.get(m.get("media_type"), "photo")
        likes, comm = _num(m.get("like_count")), _num(m.get("comments_count"))
        posts.append({"date": m.get("timestamp", "")[:10], "type": kind, "caption": _clip(m.get("caption"), 80),
                      "link": m.get("permalink"), "likes": likes, "comments": comm,
                      "engagement_pct": round((likes + comm) / followers * 100, 2)})
    dates = sorted(datetime.strptime(p["date"], "%Y-%m-%d") for p in posts if p["date"])
    weeks = max((dates[-1] - dates[0]).days / 7, 1) if len(dates) > 1 else 1
    by_format = {}
    for kind in sorted({p["type"] for p in posts}):
        mine = [p for p in posts if p["type"] == kind]
        by_format[kind] = {"posts": len(mine), "avg_engagement_pct": round(sum(p["engagement_pct"] for p in mine) / len(mine), 2)}
    return {"account": "@" + str(data.get("username")), "name": data.get("name"), "followers": data.get("followers_count"),
            "posts_total": data.get("media_count"), "posts_per_week": round(len(posts) / weeks, 1),
            "avg_engagement_pct": round(sum(p["engagement_pct"] for p in posts) / len(posts), 2) if posts else 0,
            "by_format": by_format, "top": sorted(posts, key=lambda p: -p["engagement_pct"])[:3], "recent": posts}


DM_NOTE = ("Customers are numbered, never named: what they want is in their words. Group the questions, count them, "
           "quote short examples; a conversation that is waiting needs a person's answer (within Instagram's 24 hours).")
DEMO_DMS = [(2, [("customer", "Assalomu alaykum, narxi qancha?")]),
            (5, [("customer", "Toshkentga yetkazib berasizlarmi?"), ("company", "Ha, 1 kun ichida, bepul 300 000 so'mdan")]),
            (20, [("customer", "Сколько стоит доставка в Самарканд?")]),
            (30, [("customer", "Qaysi do'konda bor?"), ("company", "Chilonzor va Yunusobod filiallarida"),
                  ("customer", "Rahmat, bugun boraman")]),
            (50, [("customer", "Aksiya hali bormi?"), ("company", "Ha, yakshanbagacha")])]


def direct_messages(days: int = 7, waiting_only: bool = False, limit: int = 20) -> Dict[str, Any]:
    """The account's Instagram Direct conversations: who wrote last, who is waiting for an answer, and whether
    Instagram's 24-hour reply window is still open. Customers are numbered, never named."""
    days, limit = max(1, min(int(days or 7), 30)), max(1, min(int(limit or 20), 50))
    now = datetime.now(_tz())
    cutoff = now - timedelta(days=days)
    convs: List[Dict[str, Any]] = []
    if MODE == "mock":
        for n, (hours, msgs) in enumerate(DEMO_DMS, 1):
            at = now - timedelta(hours=hours)
            items = [{"from": who, "at": (at - timedelta(minutes=5 * (len(msgs) - i))).strftime("%Y-%m-%d %H:%M"),
                      "text": text} for i, (who, text) in enumerate(msgs, 1)]
            convs.append(_conversation(n, items, at, now, f"demo{n}"))
        source, demo = "Instagram Direct (demo data)", True
    else:
        if _missing():
            return _missing()  # type: ignore[return-value]
        ig = _env("META_IG_USER_ID")
        try:
            me = str(_call("GET", ig, fields="username").get("username") or "")
            got = _call("GET", f"{ig}/conversations", platform="instagram", limit=limit,
                        fields="updated_time,messages.limit(6){message,created_time,from}")
        except MetaError as exc:
            return {"error": f"Instagram Direct cannot be read: {exc}. It needs the instagram_business_manage_messages "
                             "permission on the token and the Meta app in Live mode with Advanced Access."}
        for n, c in enumerate(got.get("data", []), 1):
            items = []
            for m in reversed((c.get("messages") or {}).get("data", [])):          # Meta gives the newest first
                sender = m.get("from") or {}
                mine = str(sender.get("id") or "") == ig or (me and sender.get("username") == me)
                stamp = datetime.strptime(m["created_time"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                items.append({"from": "company" if mine else "customer",
                              "at": stamp.astimezone(_tz()).strftime("%Y-%m-%d %H:%M"), "text": _clip(m.get("message"), 300)})
            if not items:
                continue
            last = datetime.strptime(items[-1]["at"], "%Y-%m-%d %H:%M").replace(tzinfo=_tz())
            if last >= cutoff:
                convs.append(_conversation(n, items, last, now, _ref(c.get("id"))))
        source, demo = "Instagram Direct (Meta Graph API)", False
    if waiting_only:
        convs = [c for c in convs if c["waiting"]]
    out: Dict[str, Any] = {"days": days, "count": len(convs), "waiting": sum(1 for c in convs if c["waiting"]),
                           "conversations": convs[:limit], "note": DM_NOTE, "source": source}
    if not demo and not convs:
        out["note"] += (" No conversation came back: if customers do write in Direct, the token lacks "
                        "instagram_business_manage_messages or the Meta app is still in Development mode.")
    return dict(out, demo=True) if demo else out


def _ref(conversation_id: Any) -> str:
    """A conversation's stable reference that names nobody: a hash of Meta's conversation id."""
    import hashlib
    return hashlib.sha256(str(conversation_id or "").encode("utf-8")).hexdigest()[:16] if conversation_id else ""


def _conversation(n: int, items: List[Dict[str, Any]], last: datetime, now: datetime, ref: str = "") -> Dict[str, Any]:
    last_customer = next((i for i in reversed(items) if i["from"] == "customer"), None)
    window = False
    if last_customer:
        seen = datetime.strptime(last_customer["at"], "%Y-%m-%d %H:%M").replace(tzinfo=_tz())
        window = now - seen < timedelta(hours=24)
    return {"customer": f"#{n}", "ref": ref, "last_at": last.strftime("%Y-%m-%d %H:%M"), "waiting": items[-1]["from"] == "customer",
            "window_open": window, "messages": items}


CAROUSEL_SLIDES = (2, 10)                      # Instagram's own limits for one carousel
VIDEO_LINK = re.compile(r"\.(mp4|mov|m4v)(\?|$)", re.I)


def _ready_or_why(container: str, video: bool) -> Optional[str]:
    """Instagram fetches and processes a container's media: None once it is ready, else why it is not (nothing is
    published then)."""
    for _ in range(120 if video else 12):              # up to 10 minutes for a video
        code = _call("GET", container, fields="status_code").get("status_code")
        if code == "FINISHED":
            return None
        if code in ("ERROR", "EXPIRED"):
            return f"Instagram could not process the media ({code}); check the link and the format"
        time.sleep(5)
    return "Instagram did not finish processing the media in time; nothing was published"


def _sibling(name: str) -> Any:
    """One of this connector's modules (connectors are loaded by path, not as packages)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(f"{__name__}_{name}", Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


files = _sibling("files")


def _as_list(value: Any) -> List[str]:
    """Media as a list, one value, or a list that arrived as its JSON text (a tool call through the subscription)."""
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    return [str(v or "").strip() for v in (value if isinstance(value, (list, tuple)) else [value]) if str(v or "").strip()]


def _straight() -> bool:
    """May this account's videos be uploaded from the file? Only with a Facebook token: Instagram's own login has no
    rupload address, so its videos go through a public link like its pictures."""
    return not _env("META_SYSTEM_USER_TOKEN").startswith("IG")


def _media_params(item: str, kind: str, first: Optional[float], slide: bool) -> Tuple[Dict[str, Any], Optional[Path]]:
    """(the container's parameters, the file whose bytes are sent after it is made): a link as it is, a picture's file
    as a public JPEG, a video's file through the resumable upload (or a public link: _straight)."""
    import tempfile
    video = files.is_video(item)
    params: Dict[str, Any] = {"is_carousel_item": "true", **({"media_type": "VIDEO"} if video else {})} if slide else \
        {"reel": {"media_type": "REELS", "share_to_feed": "true"}, "story": {"media_type": "STORIES"}}.get(kind, {})
    if files.is_link(item):
        return {**params, "video_url" if video or kind == "reel" else "image_url": item}, None
    path = files.find(item)
    if video and _straight():
        return {**params, "upload_type": "resumable"}, path
    with tempfile.TemporaryDirectory(prefix="agentco-ig-") as folder:
        if video:
            return {**params, "video_url": files.public_link(path, "video/mp4")}, None
        ready, _ = files.jpeg(path, "carousel" if slide else kind, Path(folder) / f"{path.stem}.jpg", first)
        return {**params, "image_url": files.public_link(ready, "image/jpeg")}, None


def _container(ig: str, item: str, kind: str, caption: str = "", first: Optional[float] = None, slide: bool = False) -> str:
    """One media container of this item, ready to publish. Raises MetaError or files.FileError."""
    params, path = _media_params(item, kind, first, slide)
    if caption:
        params["caption"] = caption
    made = _call("POST", f"{ig}/media", **params)
    container = str(made["id"])
    if path is not None:
        version = os.environ.get("META_API_VERSION", "v25.0")
        files.send_video(str(made.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{version}/{container}"),
                         _env("META_SYSTEM_USER_TOKEN"), path)
    why = _ready_or_why(container, "upload_type" in params or "video_url" in params)
    if why:
        raise files.FileError(why)
    return container


def _first_frame(item: str) -> Optional[float]:
    """The frame of a carousel's first slide (Instagram cuts the others to it), when it is a file of the company."""
    if files.is_link(item):
        return None
    path = files.find(item)
    if files.is_video(item):
        seen = files._probe(path)
        return seen["width"] / seen["height"] if seen.get("width") and seen.get("height") else None
    with files._open(path) as im:
        return files.ratio_for("carousel", im.width, im.height) or im.width / im.height


def _checked(items: List[str], kind: str) -> Tuple[List[Tuple[str, str]], bool]:
    """Every file of this post looked at before anyone is asked: ([(name, what it is)], a picture will be put into
    another frame). Raises files.FileError."""
    out: List[Tuple[str, str]] = []
    fitted, first = False, None
    for n, item in enumerate(items):
        if files.is_link(item):
            out.append((item, ""))
            continue
        path = files.find(item)
        video = path.suffix.lower() in files.VIDEOS
        if kind == "reel" and not video:
            raise files.FileError(f"{path.name} is a picture: a reel is a video. Post it as a photo or a story")
        out.append((path.name, files.check(path, kind if kind in files.LIMITS else "reel")))
        if not video or not _straight():
            if not files.can_link() and MODE != "mock":
                raise files.FileError(files.NO_LINK)
        if not video:
            with files._open(path) as im:
                fitted = fitted or files.ratio_for(kind, im.width, im.height, first) is not None
        if kind == "carousel" and n == 0:
            first = _first_frame(item)
    return out, fitted


def publish_post(kind: str, media_url: str = "", caption: str = "", network: str = "",
                 media_urls: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Publish a photo, reel, story or carousel (2–10 pictures and videos in one post, media_urls in their order), from
    public https links or the company's own files by name (a photo or video a person sent in a chat: files.py).
    With dry_run it only checks the post and says what would be published."""
    if _other_network(network):
        return _other_network(network)  # type: ignore[return-value]
    kind = str(kind or "").lower()
    caption = str(caption or "").strip()
    if kind not in ("photo", "reel", "story", "carousel"):
        return {"error": "kind must be photo, reel, story or carousel"}
    urls = _as_list(media_urls) or _as_list(media_url)
    if kind == "carousel":
        lo, hi = CAROUSEL_SLIDES
        if not lo <= len(urls) <= hi:
            return {"error": f"a carousel needs {lo}–{hi} pictures or videos in media_urls, in their order (got {len(urls)})"}
    else:
        if len(urls) != 1:
            return {"error": f"a {kind} is one picture or video (got {len(urls)}): several in one post are a carousel"}
        if kind == "photo" and files.is_video(urls[0]):
            kind = "reel"                                 # a single video on the profile is a reel: Instagram has no other
    if any(files.is_link(u) and not u.lower().startswith("https://") for u in urls):
        return {"error": "a link must be a public https:// one to the image or video (Instagram fetches it from there); a file "
                         "sent in a chat is given by its name"}
    try:
        shown, fitted = _checked(urls, kind)
    except files.FileError as exc:
        return {"error": str(exc)}
    if len(caption) > 2200:
        return {"error": f"the caption is {len(caption)} characters; Instagram allows 2200"}
    if _hashtags(caption) > 30:
        return {"error": f"{_hashtags(caption)} hashtags; Instagram allows 30 (3–6 work best)"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    account = DEMO_ACCOUNT
    if MODE != "mock":
        try:
            account = "@" + str(_call("GET", _env("META_IG_USER_ID"), fields="username").get("username"))
        except MetaError as exc:
            return {"error": str(exc)}
    words = _t(kind, n=len(urls)) if kind == "carousel" else _t(kind)
    said = (_t("said", caption=_clip(caption, 400), n=len(caption), tags=_hashtags(caption)) if caption and kind != "story"
            else _t("no_caption"))
    preview = _t("preview", what=words, account=account, said=said, url=files.described(shown)) + (_t("fitted") if fitted else "")
    if dry_run:
        return {"ok": True, "preview": preview}
    if MODE == "mock":
        n = len(_demo()) + 1
        _demo_posts.insert(0, {"id": f"demo-post-{n}", "type": {"reel": "reel", "carousel": "carousel"}.get(kind, "photo"),
                               "when": datetime.now(_tz()), "caption": caption, "link": f"https://www.instagram.com/p/DEMO{n:03d}/",
                               "reach": 0, "views": 0, "likes": 0, "comments": 0, "shares": 0, "saves": 0, "watch_s": None,
                               "follows": 0, "profile_visits": 0})
        link = f"https://www.instagram.com/p/DEMO{n:03d}/"
        return {"ok": True, "id": f"demo-post-{n}", "link": link, "demo": True,
                "message": _t("published", what=words, account=account, link=link) + _t("demo")}
    ig = _env("META_IG_USER_ID")
    try:
        if kind == "carousel":                            # each slide its own container, then the carousel of them
            first = _first_frame(urls[0])
            slides = [_container(ig, url, kind, first=first if n else None, slide=True) for n, url in enumerate(urls)]
            container = _call("POST", f"{ig}/media", media_type="CAROUSEL", children=",".join(slides),
                              **({"caption": caption} if caption else {}))["id"]
            why = _ready_or_why(container, False)
            if why:
                return {"error": why}
        else:
            container = _container(ig, urls[0], kind, caption if kind != "story" else "")
        media_id = _call("POST", f"{ig}/media_publish", creation_id=container)["id"]
        link = _call("GET", media_id, fields="permalink").get("permalink", "")
    except (MetaError, files.FileError) as exc:
        return {"error": str(exc)}
    return {"ok": True, "id": media_id, "link": link, "message": _t("published", what=words, account=account, link=link)}


# ------------------------------------------------------------------ explore

# What an agent may read when the questions above do not reach it (agentco/explore.py): the Instagram Graph API's read
# endpoints (developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference), GET only, and only the
# company's own account: {ig_user_id} is META_IG_USER_ID, filled here and never by the agent; a {media_id} must be one
# of the account's own posts or stories (its owner is checked first). Comment and tag authors are left out of every
# answer, as in `comments`. Hashtag search is not here: it needs Meta's Instagram Public Content Access feature.
MEDIA_FIELDS = "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count"
EXPLORE = [
    {"id": "account", "method": "GET", "path": "{ig_user_id}", "about": "the account itself: name, bio, website, followers, posts",
     "fields": "username,name,biography,website,followers_count,follows_count,media_count",
     "params": {"fields": "username,name,biography,website,followers_count,follows_count,media_count"}},
    {"id": "account_insights", "method": "GET", "path": "{ig_user_id}/insights",
     "about": "the account's numbers over a period (since/until at most 30 days apart), or its audience",
     "params": {"metric": "reach, views, accounts_engaged, total_interactions, likes, comments, shares, saves, replies, reposts, "
                          "follows_and_unfollows, profile_links_taps; audience: follower_demographics, engaged_audience_demographics",
                "period": "day | lifetime (audience)", "metric_type": "total_value | time_series",
                "breakdown": "media_product_type, follow_type, follower_type, contact_button_type; audience: age, city, country, gender",
                "timeframe": "this_week | this_month (audience only)", "since": "unix time or YYYY-MM-DD",
                "until": "unix time or YYYY-MM-DD"}},
    {"id": "media", "method": "GET", "path": "{ig_user_id}/media", "about": "the account's posts and reels, newest first (not stories)",
     "fields": MEDIA_FIELDS,
     "params": {"fields": MEDIA_FIELDS + ",media_url,thumbnail_url,is_shared_to_feed", "since": "unix time or YYYY-MM-DD",
                "until": "unix time or YYYY-MM-DD", "limit": "≤ 100", "after": "the cursor from the last answer's paging"}},
    {"id": "post", "method": "GET", "path": "{media_id}", "about": "one post, reel or story of the account: its fields",
     "fields": MEDIA_FIELDS, "params": {"media_id": "its id (from media or stories)", "fields": MEDIA_FIELDS + ",media_url,alt_text"}},
    {"id": "post_insights", "method": "GET", "path": "{media_id}/insights", "about": "one post's, reel's or story's numbers",
     "params": {"media_id": "its id (from media or stories)",
                "metric": "posts: reach, views, likes, comments, shares, saved, total_interactions, profile_visits, follows, "
                          "profile_activity; reels: reach, views, likes, comments, shares, saved, total_interactions, "
                          "ig_reels_avg_watch_time, ig_reels_video_view_total_time, reels_skip_rate; stories: reach, views, "
                          "replies, shares, navigation, link_clicks, follows, profile_visits",
                "breakdown": "action_type (with profile_activity) | story_navigation_action_type (with navigation)"}},
    {"id": "post_comments", "method": "GET", "path": "{media_id}/comments",
     "about": "comments on one post, newest first, up to 50 a page, with their replies (who wrote them is left out)",
     "fields": "id,text,timestamp,like_count,replies{id,text,timestamp,like_count}",
     "params": {"media_id": "the post's id (from media)", "fields": "id,text,timestamp,like_count,hidden,replies{text,timestamp}",
                "after": "the cursor from the last answer's paging"}},
    {"id": "album", "method": "GET", "path": "{media_id}/children", "about": "the photos and videos inside one carousel post",
     "fields": "id,media_type,media_url,timestamp", "params": {"media_id": "the carousel's id"}},
    {"id": "stories", "method": "GET", "path": "{ig_user_id}/stories", "about": "the account's stories of the last 24 hours",
     "fields": "id,caption,media_type,media_product_type,timestamp,permalink", "params": {"fields": "id,media_type,timestamp,permalink"}},
    {"id": "tagged", "method": "GET", "path": "{ig_user_id}/tags",
     "about": "posts by others in which the account is tagged (who posted them is left out)",
     "fields": "id,caption,media_type,timestamp,permalink,like_count,comments_count", "params": {"limit": "≤ 100"}},
    {"id": "publishing_limit", "method": "GET", "path": "{ig_user_id}/content_publishing_limit",
     "about": "how many posts the account published through the API in the last 24 hours, and its limit",
     "fields": "config,quota_usage"},
]
AUTHORS = ("username", "from", "user")      # a comment's or a tagged post's author: never passed on
REFUSED_PARAMS = {"method", "path", "batch", "access_token", "appsecret_proof", "callback", "suppress_http_code", "debug",
                  "transport", "include_headers"}
SECRET_WORDS = re.compile(r"token|secret|password|permission|\.as\(|\baccounts\b", re.I)
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
COMMA_LISTS = ("fields", "metric", "breakdown")
MAX_LIMIT = 100
_names: Dict[str, str] = {}


def _explore_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """The agent's parameters, checked: plain names; no method override or batch (a GET stays a read); nothing that
    reaches a token, a permission or the Pages behind the account; no renamed fields (.as()), so authors stay out."""
    out = {}
    for name, value in params.items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        if not PARAM_NAME.match(str(name)) or name in REFUSED_PARAMS or SECRET_WORDS.search(str(name)) or SECRET_WORDS.search(text):
            raise MetaError(f"'{name}' cannot be used here: explore reads only the account's own data, never keys or permissions")
        if name in COMMA_LISTS and isinstance(value, list):
            value = ",".join(map(str, value))
        if name == "limit":
            try:
                value = max(1, min(int(value), MAX_LIMIT))
            except (TypeError, ValueError):
                raise MetaError("limit must be a number") from None
        out[name] = value
    return out


def _own_media(media_id: str, ig: str) -> None:
    """Raises unless media_id is one of the account's own posts or stories: Meta returns `owner` when the media was made
    through the API, its creator's `username` otherwise (developers.facebook.com: IG Media)."""
    if not re.fullmatch(r"\d{1,30}", media_id):
        raise MetaError("media_id must be the number of one of the account's own posts (from media or stories)")
    try:
        m = _call("GET", media_id, fields="owner,username")
    except MetaError as exc:
        raise MetaError(f"{media_id} is not a post of the company's Instagram account ({exc})") from None
    owner = str((m.get("owner") or {}).get("id") or "")
    if owner:
        mine = owner == ig
    else:
        if ig not in _names:
            _names[ig] = str(_call("GET", ig, fields="username").get("username") or "")
        mine = bool(m.get("username")) and m.get("username") == _names[ig]
    if not mine:
        raise MetaError(f"{media_id} is not a post of the company's Instagram account: only its own posts can be explored")


def _clean(data: Any, token: str, keep_name: bool, depth: int = 0) -> Any:
    """An answer without what must not reach an agent: authors (the account's own name at the top stays), paging links
    (they carry the token; the cursors stay), anything named or holding a token."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if (k in AUTHORS and not (keep_name and depth == 0 and k == "username")) or "token" in str(k).lower():
                continue
            if k == "paging" and isinstance(v, dict):
                v = {pk: pv for pk, pv in v.items() if pk not in ("next", "previous")}
            out[k] = _clean(v, token, keep_name, depth + 1)
        return out
    if isinstance(data, list):
        return [_clean(v, token, keep_name, depth + 1) for v in data]
    if isinstance(data, str) and token and token in data:
        return data.replace(token, "***")
    return data


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    ig = _env("META_IG_USER_ID")
    query = _explore_params(params)
    head = path.split("/", 1)[0]
    if head != ig:
        _own_media(head, ig)
    return _clean(_call(method, path, **query), _env("META_SYSTEM_USER_TOKEN"), keep_name=path == ig)


def _explore_one(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py), on the company's own account."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    ig = _env("META_IG_USER_ID")
    if MODE != "mock" and not re.fullmatch(r"\d{1,30}", ig):
        return {"error": "META_IG_USER_ID must be the Instagram account's number (Meta Business settings → Instagram accounts)"}
    if isinstance(params, dict):
        params = dict(params)
        if str(params.pop("ig_user_id", ig)) != ig:
            return {"error": "explore reads only the company's own Instagram account"}
        entry = next((e for e in EXPLORE if e["id"] == endpoint), None)
        if entry and entry.get("fields") and "fields" not in params:
            params["fields"] = entry["fields"]
    endpoints = [dict(e, path=e["path"].replace("{ig_user_id}", ig)) for e in EXPLORE]
    try:
        return ex.run("Instagram", endpoints, _explore_fetch, endpoint, params, MODE)
    except MetaError as exc:
        return {"error": str(exc)}


def explore(endpoint=None, params=None):
    """explore on one brand's account: params may carry `brand` (META_BRANDS); without brands, the one account."""
    brand = ""
    if isinstance(params, dict) and "brand" in params:
        params = dict(params)
        brand = str(params.pop("brand") or "")
    brands = _brands()
    if not brands:
        return _explore_one(endpoint, params)
    if not brand and len(brands) > 1 and endpoint:
        return _which_brand()
    found = _brand(brand) if brand else next(iter(brands.items()))
    if not found:
        return _no_brand(brand)
    with _as(_account_of(*found)):
        return _explore_one(endpoint, params)


# ------------------------------------------------------------------ readiness: can each brand's account be posted to

PUBLISH_KINDS = {"can": ["photo", "reel", "story", "carousel"], "cannot": []}    # what publish_post makes
PUBLISH_BLOCKING = ("connector_real", "ig_user_id", "token", "account", "publish_permission", "page_role", "quota")
FORMATS = ("photo", "carousel", "reel", "story")         # each one, said apart (Meta publishes a Story for a business
                                                         # account only, not a creator's)
PAGE_CAN_POST = ("CREATE_CONTENT", "MANAGE")             # the page's tasks that post to its Instagram: Content, or Admin
PAGE_CAN_MESSAGE = ("MESSAGING", "MANAGE")               # … that answer its Instagram's Direct: Messages, or Admin


def _page_tasks(page: str, ig: str) -> Tuple[Optional[List[str]], Dict[str, Any]]:
    """The token's own tasks on the brand's Facebook page (the one named, else the one its Instagram is linked to): a
    permission granted to the token is not enough, its user (a person, or the business's system user) must also be
    given a role on the page, as on the ad account (meta-ads `_role`; the owner: «yetarli role berilmagan»ni ham
    tekshirsin, 2026-12-03). Meta's own list of the pages the user has a role on (me/accounts) first, then the page's
    assigned users within its business. ([] , …): no role on it; (None, …): Meta did not say."""
    listed = False                                        # Meta answered its list of the user's pages
    try:
        after: Optional[str] = None
        for _ in range(5):                                # 100 a page: a token has a handful of pages
            got = _call("GET", "me/accounts", fields="id,name,tasks,instagram_business_account{id}", limit=100,
                        **({"after": after} if after else {}))
            for p in got.get("data") or []:
                linked = str((p.get("instagram_business_account") or {}).get("id") or "")
                if (page and str(p.get("id") or "") == page) or (not page and ig and linked == ig):
                    return [str(t) for t in p.get("tasks") or []], {"page": str(p.get("name") or p.get("id") or "")}
            paging = got.get("paging") or {}
            after = (paging.get("cursors") or {}).get("after") if paging.get("next") else None
            if not after:
                break
        listed = True
    except MetaError:
        pass                                              # pages_show_list not given: ask the page itself
    if page:
        try:
            me = str(_call("GET", "me", fields="id").get("id") or "")
            business = str((_call("GET", page, fields="business{id}").get("business") or {}).get("id") or "")
            if me and business:
                users = _call("GET", f"{page}/assigned_users", business=business, fields="tasks", limit=100).get("data") or []
                tasks = next((list(u.get("tasks") or []) for u in users if str(u.get("id") or "") == me), None)
                return [str(t) for t in tasks or []], {}
        except MetaError:
            pass
    return ([] if listed else None), {}


def _page_role(page: str, ig: str, can: Tuple[str, ...]) -> Dict[str, Any]:
    """The page role check: the tasks the token's user has there, and whether one of `can` is among them."""
    try:
        tasks, detail = _page_tasks(page, ig)
    except MetaError as exc:
        return _failed("page_role", exc) if LIMITED.search(str(exc)) else _check("page_role", None, error=str(exc)[:200])
    if tasks is None:
        return _check("page_role", None, needs="pages_show_list")
    return _check("page_role", any(t in can for t in tasks), tasks=tasks or ["—"], need=" / ".join(can), **detail)


def _publish_ready_one(name: str, b: Dict[str, str]) -> Dict[str, Any]:
    token_var = b.get("ig_token") or "META_SYSTEM_USER_TOKEN"
    acc = {"META_IG_USER_ID": b.get("ig_user_id", ""), "META_SYSTEM_USER_TOKEN": os.environ.get(token_var, ""),
           "_token_key": token_var, "_brand": name}
    checks: List[Dict[str, Any]] = []

    def add(cid: str, ok: Optional[bool], **detail: Any) -> None:
        checks.append({"id": cid, "ok": ok, **{k: v for k, v in detail.items() if v not in (None, "", [])}})
    token = acc["META_SYSTEM_USER_TOKEN"]
    add("connector_real", MODE == "real")
    add("ig_user_id", bool(acc["META_IG_USER_ID"]))
    add("token", bool(token), var=token_var, kind=("instagram" if token.startswith("IG") else "facebook") if token else None)
    out: Dict[str, Any] = {"brand": name, "instagram": b.get("instagram", "").lstrip("@")}
    live = MODE == "real" and bool(token) and bool(acc["META_IG_USER_ID"])
    if live:
        with _as(acc):
            try:
                me = _call("GET", acc["META_IG_USER_ID"], fields="username")
                out["instagram"] = me.get("username") or out["instagram"]
                add("account", True, username=me.get("username"))
            except MetaError as exc:
                add("account", False, error=str(exc)[:200])
            if token.startswith("IG"):                       # an Instagram-login token: Meta says it only on posting
                add("publish_permission", None, kind="instagram")
            else:
                try:
                    granted = {p.get("permission") for p in _call("GET", "me/permissions").get("data") or []
                               if p.get("status") == "granted"}
                    add("publish_permission", "instagram_content_publish" in granted,
                        missing=[] if "instagram_content_publish" in granted else ["instagram_content_publish"])
                except MetaError as exc:
                    add("publish_permission", None, error=str(exc)[:200])
                # a Facebook token posts as its user through the page: the user's role there (Content), not only the
                # permission granted to the token
                checks.append(_page_role(b.get("page_id", ""), acc["META_IG_USER_ID"], PAGE_CAN_POST))
            try:
                got = (_call("GET", f"{acc['META_IG_USER_ID']}/content_publishing_limit",
                             fields="config,quota_usage").get("data") or [{}])[0]
                used, total = int(got.get("quota_usage") or 0), int((got.get("config") or {}).get("quota_total") or 0)
                add("quota", used < total if total else None, used=used, total=total or None)
            except MetaError as exc:
                add("quota", None, error=str(exc)[:200], limited=bool(LIMITED.search(str(exc))) or None)
            if token.startswith("IG"):                       # what kind of account: a creator's cannot get a Story
                try:
                    kind_of = str(_call("GET", "me", fields="account_type").get("account_type") or "")
                    add("account_type", kind_of != "MEDIA_CREATOR" if kind_of else None, type=kind_of)
                except MetaError as exc:
                    add("account_type", None, error=str(exc)[:200], limited=bool(LIMITED.search(str(exc))) or None)
    made_here = bool(os.environ.get("HIGGSFIELD_KEY_ID") and os.environ.get("HIGGSFIELD_KEY_SECRET"))
    add("media_link", True if made_here else None, via="higgsfield" if made_here else None)   # never blocking
    blocking = [c for c in checks if c["id"] in PUBLISH_BLOCKING]
    ready = live and all(c["ok"] is not False for c in blocking) and all(c["ok"] for c in blocking
                                                                          if c["id"] in ("connector_real", "account"))
    missing = [c["id"] for c in blocking if c["ok"] is False]
    creator = any(c["id"] == "account_type" and c["ok"] is False for c in checks)
    formats: Dict[str, Dict[str, Any]] = {}
    for kind in FORMATS:
        why = list(missing) + (["account_type"] if kind == "story" and creator else [])
        formats[kind] = {"ok": False, "why": why} if why else {"ok": True if ready else None, "why": []}
    out.update(checks=checks, ready=ready, missing=missing, goals=formats)
    return out


def publish_readiness(brand: str = "") -> Dict[str, Any]:
    """Whether each brand's Instagram account can be posted to: its settings (the account id, the token), then, with
    the real system, what Meta says — the account read with that token, the publishing permission, today's publishing
    quota — and what publish_post makes (photos, reels, stories, carousels of 2–10) from public https links. Reads only."""
    brands = _brands()
    if brands:
        want = _plain(brand)
        pairs = [(b.get("name") or key, b) for key, b in brands.items()
                 if not want or want in {_plain(key), _plain(b.get("name")), _plain(b.get("instagram"))}]
    else:
        pairs = [("", {"ig_user_id": os.environ.get("META_IG_USER_ID", "")})]
    out: Dict[str, Any] = {"mode": MODE, "brands": [_publish_ready_one(name, b) for name, b in pairs],
                           "kinds": PUBLISH_KINDS, "media": "a public https:// link (Instagram fetches it from there)",
                           "as_of": datetime.now(_tz()).strftime("%Y-%m-%d %H:%M")}
    if MODE == "mock":
        out["demo"] = True
        out["note"] = "the Instagram system is in demo mode: only the settings were checked; Meta itself was not asked"
    return out


# ------------------------------------------------------------------ Instagram Direct: can the brand be written to

DIRECT_FB_PERMISSIONS = ("instagram_manage_messages", "pages_manage_metadata")
COMPANY_DIRECT = ("app_secret", "verify_token", "webhook_url")      # the company's, the same for every brand


def _direct_way(name: str, ig: str, page: str, token: str) -> Dict[str, Any]:
    """One way the brand's Direct can work, with one token, only reading: an Instagram-login token ("Generate access
    token", the brand card's own) reads and answers as the account itself and subscribes the account; a Facebook token
    (the company's Meta app, the main token) through the brand's page and its page token, and subscribes the page."""
    checks: List[Dict[str, Any]] = []
    instagram = token.startswith("IG")
    if not instagram and not page:
        return {"checks": [_check("dm_page", False)], "ready": False, "count": None}
    with _as({"META_SYSTEM_USER_TOKEN": token, "META_IG_USER_ID": ig}):
        count: Optional[int] = None
        try:
            got = _call("GET", f"{ig}/conversations", platform="instagram", limit=25, fields="updated_time")
            count = len(got.get("data") or [])
            checks.append(_check("dm_read", True, conversations=str(count)))
        except MetaError as exc:
            checks.append(_failed("dm_read", exc))
        if instagram:                                      # the same permission reads and answers
            checks.append(_check("dm_send", True if count is not None else None))
        else:
            try:
                granted = {p.get("permission") for p in _call("GET", "me/permissions").get("data") or []
                           if p.get("status") == "granted"}
                lack = [p for p in DIRECT_FB_PERMISSIONS if p not in granted]
                checks.append(_check("dm_send", not lack, missing=", ".join(lack)))
            except MetaError as exc:
                checks.append(_failed("dm_send", exc))
            checks.append(_page_role(page, ig, PAGE_CAN_MESSAGE))   # the user's role on the page: Messages
        try:                                               # the account's (or its page's) messages sent to the app
            if instagram:
                data = _call("GET", f"{ig}/subscribed_apps", fields="subscribed_fields")
            else:
                page_token = str(_call("GET", page, fields="access_token").get("access_token") or "")
                if not page_token:
                    raise MetaError("the token does not manage the brand's Facebook page (no page token)")
                with _as({"META_SYSTEM_USER_TOKEN": page_token}):
                    data = _call("GET", f"{page}/subscribed_apps")
            fields = sorted({str(f) for a in data.get("data") or [] for f in a.get("subscribed_fields") or []})
            checks.append(_check("dm_webhook", "messages" in fields, fields=", ".join(fields)))
        except MetaError as exc:
            checks.append(_failed("dm_webhook", exc))
    known = [c for c in checks if not (c["id"] == "page_role" and c["ok"] is None)]   # Meta not saying the role: no "no"
    return {"checks": checks, "ready": all(c["ok"] is True for c in known), "count": count}


def _company_direct() -> List[Dict[str, Any]]:
    """What every brand's Direct needs of the company: the app secret Meta signs the webhooks with (checked against the
    Meta app of the main token: matching it proves the secret; another value may be the Instagram app's secret, which
    signs the webhooks of accounts connected with Instagram login and which no API can confirm), the verify token,
    and the seller's webhook reachable from the internet (a wrong verify token must get its 403)."""
    import httpx
    out: List[Dict[str, Any]] = []
    secret = os.environ.get("META_APP_SECRET", "").strip()
    main = os.environ.get("META_SYSTEM_USER_TOKEN", "")
    if not secret:
        out.append(_check("app_secret", False, error="not set"))
    elif MODE != "real" or not main or main.startswith("IG"):
        out.append(_check("app_secret", None, set="yes"))
    else:
        try:
            with _as({"META_SYSTEM_USER_TOKEN": main}):
                info = _call("GET", "debug_token", input_token=main).get("data") or {}
            app_id, app = str(info.get("app_id") or ""), str(info.get("application") or "")
            r = httpx.get(f"https://graph.facebook.com/{os.environ.get('META_API_VERSION', 'v25.0')}/oauth/access_token",
                          params={"client_id": app_id, "client_secret": secret, "grant_type": "client_credentials"},
                          timeout=20)
            body = r.json() if r.content else {}
            matches = r.status_code == 200 and bool(body.get("access_token"))   # the app token itself: never kept
            out.append(_check("app_secret", True if matches else None, app=app, matches="meta_app" if matches else "other",
                              error=None if matches else "not the Meta app's secret: right only if the messages come "
                                                         "through Instagram login (the Instagram app's secret)"))
        except (MetaError, httpx.HTTPError, ValueError) as exc:
            out.append(_failed("app_secret", exc) if LIMITED.search(str(exc)) else _check("app_secret", None, set="yes"))
    out.append(_check("verify_token", bool(os.environ.get("SELLER_IG_VERIFY_TOKEN", "").strip())))
    url = _seller_url()
    if not url:
        out.append(_check("webhook_url", None, error="no public address"))
    elif MODE != "real":
        out.append(_check("webhook_url", None, url=url))
    else:
        probe = url + "/webhook/instagram"
        try:
            r = httpx.get(probe, params={"hub.mode": "subscribe", "hub.verify_token": "agentco-check", "hub.challenge": "1"},
                          timeout=10)
            out.append(_check("webhook_url", r.status_code == 403, url=probe, status=str(r.status_code)))
        except httpx.HTTPError as exc:
            out.append(_check("webhook_url", False, url=probe, error=type(exc).__name__))
    return out


def _seller_url() -> str:
    """The seller front's public address (company.yaml fronts: <SELLER_FRONT, default seller>: public_url), or ""."""
    folder = os.environ.get("COMPANY_DIR", "")
    if not folder:
        return ""
    try:
        from pathlib import Path
        from agentco.switch import read_company
        fronts = read_company(Path(folder) / "company.yaml")[1].get("fronts") or {}
    except Exception:  # noqa: BLE001 — no company.yaml here: no address
        return ""
    front = fronts.get(os.environ.get("SELLER_FRONT", "seller").strip() or "seller") or {}
    return str(front.get("public_url") or "").rstrip("/") if isinstance(front, dict) else ""


def _direct_ready_one(name: str, b: Dict[str, str], company: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One brand's Direct, both ways the AI seller can use (agentco/apps/seller/channels.py): the brand card's own token
    (Instagram login, "Generate access token") and the company's Meta app (the main token, through the brand's page).
    Only reads: no message is ever sent. Ready when one way reads, answers and is subscribed, and the company's app
    secret, verify token and webhook hold for that way."""
    card_var = b.get("ig_token") or "META_SYSTEM_USER_TOKEN"
    card, main = os.environ.get(card_var, ""), os.environ.get("META_SYSTEM_USER_TOKEN", "")
    ig, page = b.get("ig_user_id", ""), b.get("page_id", "")
    checks = [_check("connector_real", MODE == "real"), _check("ig_user_id", bool(ig)),
              _check("token", bool(card), var=card_var, kind=("instagram" if card.startswith("IG") else "facebook") if card else None)]
    ways: Dict[str, Dict[str, Any]] = {}
    if MODE == "real" and ig:
        if card.startswith("IG"):
            ways["card"] = _direct_way(name, ig, page, card)
        if main and not main.startswith("IG"):
            ways["meta"] = _direct_way(name, ig, page, main)
        elif card and not card.startswith("IG"):
            ways["meta"] = _direct_way(name, ig, page, card)
    for way, got in ways.items():
        for c in got["checks"]:
            checks.append({**c, "id": f"{way}_{c['id']}"})
    for c in company:                                     # the app secret is right for the way that works
        line = dict(c)
        if c["id"] == "app_secret" and c.get("matches") == "other":
            line["ok"] = False if ways.get("meta", {}).get("ready") and not ways.get("card", {}).get("ready") else None
        checks.append(line)
    working = [w for w, got in ways.items() if got["ready"]]
    company_ok = all(c["ok"] is not False for c in checks if c["id"] in COMPANY_DIRECT)
    blocking = [c for c in checks if c["id"] in ("connector_real", "ig_user_id", "token") or c["id"] in COMPANY_DIRECT]
    missing = [c["id"] for c in blocking if c["ok"] is False]
    if not working:                                       # neither way works: what each lacks
        missing += [c["id"] for c in checks if c["id"].startswith(("card_", "meta_")) and c["ok"] is False]
    return {"brand": name, "instagram": b.get("instagram", "").lstrip("@"), "ready": bool(working) and company_ok and not missing,
            "missing": missing, "ways": working, "checks": checks}


def direct_readiness(brand: str = "") -> Dict[str, Any]:
    """Whether each brand's Instagram Direct can be read and answered (the AI seller and the agents): its settings (the
    account id, the token, the page for a Facebook token), then, with the real system, Meta letting it read the
    conversations, the permission to answer, and the account's messages sent to the company's app (the webhook). Reads
    only: no message is sent. Answers go out within 24 hours of the customer's last message (Instagram's rule)."""
    brands = _brands()
    if brands:
        want = _plain(brand)
        pairs = [(b.get("name") or key, b) for key, b in brands.items()
                 if not want or want in {_plain(key), _plain(b.get("name")), _plain(b.get("instagram"))}]
    else:
        pairs = [("", {"ig_user_id": os.environ.get("META_IG_USER_ID", ""), "page_id": os.environ.get("META_PAGE_ID", "")})]
    company = _company_direct()
    out: Dict[str, Any] = {"mode": MODE, "brands": [_direct_ready_one(name, b, company) for name, b in pairs],
                           "as_of": datetime.now(_tz()).strftime("%Y-%m-%d %H:%M")}
    if MODE == "mock":
        out["demo"] = True
        out["note"] = "the Instagram system is in demo mode: only the settings were checked; Meta itself was not asked"
    return out


# ------------------------------------------------------------------ the Brands page: each brand's ids and tokens

AD_STATUS = {1: "ACTIVE", 2: "DISABLED", 3: "UNSETTLED", 7: "PENDING_RISK_REVIEW", 8: "PENDING_SETTLEMENT",
             9: "IN_GRACE_PERIOD", 100: "PENDING_CLOSURE", 101: "CLOSED", 201: "ANY_ACTIVE", 202: "ANY_CLOSED"}


def _check(cid: str, ok: Optional[bool], **detail: Any) -> Dict[str, Any]:
    return {"id": cid, "ok": ok, **{k: v for k, v in detail.items() if v not in (None, "", [])}}


LIMITED = re.compile(r"\(#(4|17|32|613|80001|80002|80004)\)|request limit|rate limit|too many calls", re.I)


def _failed(cid: str, exc: Exception, **detail: Any) -> Dict[str, Any]:
    """A check Meta answered with an error: failed — unless Meta only refused for its call limit (an app, a user or an
    account over its calls of the hour), which says nothing of the brand: then not known (ok null, `limited`)."""
    text = str(exc)[:200]
    if LIMITED.search(text):
        return _check(cid, None, limited=True, error=text, **detail)
    return _check(cid, False, error=text, **detail)


def _raw_brand(key: str) -> Dict[str, Any]:
    """A brand as META_BRANDS has it, lists kept (the competitors)."""
    try:
        data = json.loads(os.environ.get("META_BRANDS", "") or "{}")
    except ValueError:
        return {}
    entry = next((v for k, v in data.items() if str(k).strip().lower() == key), None) if isinstance(data, dict) else None
    return entry if isinstance(entry, dict) else {}


def _listed(value: Any) -> List[str]:
    items = value if isinstance(value, list) else re.split(r"[,\s]+", str(value or ""))
    return [str(x).strip().lstrip("@") for x in items if str(x).strip().lstrip("@")]


def _token_check(cid: str, var: str) -> Dict[str, Any]:
    """Does the token in `var` open Meta's API at all, and until when (when Meta says)."""
    token = os.environ.get(var, "")
    if not token:
        return _check(cid, False, var=var, error="not saved")
    with _as({"META_SYSTEM_USER_TOKEN": token}):
        try:
            me = _call("GET", "me", fields="id,username" if token.startswith("IG") else "id,name")
        except MetaError as exc:
            return _failed(cid, exc, var=var)
        expires, kind, scopes = "", "", []
        if not token.startswith("IG"):
            try:
                info = (_call("GET", "debug_token", input_token=token).get("data") or {})
                at = int(info.get("expires_at") or 0)
                expires = "never" if not at else datetime.fromtimestamp(at, _tz()).strftime("%Y-%m-%d")
                kind = str(info.get("type") or "")
                scopes = [str(s) for s in info.get("scopes") or []]
            except (MetaError, TypeError, ValueError, OSError):
                expires = ""                              # Meta did not say: the token still works
    return _check(cid, True, var=var, who=str(me.get("username") or me.get("name") or ""), expires=expires, kind=kind,
                  scopes=scopes)


def _account_check_one(key: str, b: Dict[str, str], shared: List[str], same_act: Optional[List[str]] = None) -> Dict[str, Any]:
    name = b.get("name") or key
    handle = str(b.get("instagram") or "").lstrip("@")
    ig, page, act = b.get("ig_user_id", ""), b.get("page_id", ""), str(b.get("ad_account_id", "")).replace("act_", "")
    ig_var = b.get("ig_token") or "META_SYSTEM_USER_TOKEN"
    ads_var = b.get("ads_token") or "META_SYSTEM_USER_TOKEN"
    rivals = _listed(_raw_brand(key).get("competitors")) if key else []
    checks: List[Dict[str, Any]] = [_check("ig_user_id", bool(ig), value=ig), _check("page_id", bool(page), value=page),
                                    _check("ad_account_id", bool(act), value=act)]   # no page or ad account: no ads
    if act:                                               # another brand's ad account: its spend would be counted twice
        checks.append(_check("ad_account_own", not same_act, also=", ".join(same_act or [])))
    if MODE != "real":
        checks.insert(0, _check("connector_real", False))
        checks.append(_check("ig_token", bool(os.environ.get(ig_var)), var=ig_var))
    else:
        checks.append(_token_check("ig_token", ig_var))
        ig_token = os.environ.get(ig_var, "")
        fb_token = ig_token if not ig_token.startswith("IG") else os.environ.get("META_SYSTEM_USER_TOKEN", "")
        if ig and ig_token:                               # the account, read with the brand's own token: its username
            with _as({"META_SYSTEM_USER_TOKEN": ig_token, "META_IG_USER_ID": ig}):
                try:
                    got = _call("GET", ig if not ig_token.startswith("IG") else "me", fields="id,username")
                    user = str(got.get("username") or "")
                    same = not handle or _plain(user) == _plain(handle)
                    checks.append(_check("ig_account", same, username=user, want=handle if not same else ""))
                except MetaError as exc:
                    checks.append(_failed("ig_account", exc))
        if page and fb_token:                             # the page and the Instagram account linked to it
            with _as({"META_SYSTEM_USER_TOKEN": fb_token}):
                try:
                    got = _call("GET", page, fields="id,name,instagram_business_account{id,username}")
                    linked = got.get("instagram_business_account") or {}
                    own = bool(ig) and str(linked.get("id") or "") == ig
                    checks.append(_check("page_ig", own, page=str(got.get("name") or ""),
                                         linked=str(linked.get("username") or ""), shared=shared))
                except MetaError as exc:
                    checks.append(_failed("page_ig", exc, shared=shared))
        elif page:
            checks.append(_check("page_ig", None, needs="META_SYSTEM_USER_TOKEN"))
        if ads_var != ig_var:
            checks.append(_token_check("ads_token", ads_var))
        ads_token = os.environ.get(ads_var, "")
        if act and ads_token:                             # the ad account: open with its token, its state, the brand's Instagram in it
            with _as({"META_SYSTEM_USER_TOKEN": ads_token}):
                try:
                    got = _call("GET", f"act_{act}", fields="name,account_status,currency")
                    status = AD_STATUS.get(_num(got.get("account_status")), str(got.get("account_status") or ""))
                    checks.append(_check("ad_account", status == "ACTIVE", name=str(got.get("name") or ""), status=status,
                                         currency=str(got.get("currency") or ""), var=ads_var))
                except MetaError as exc:
                    checks.append(_failed("ad_account", exc, var=ads_var))
                if ig:
                    try:
                        rows = _call("GET", f"act_{act}/instagram_accounts", fields="id,username", limit=50).get("data") or []
                        added = any(str(r.get("id")) == ig for r in rows)
                        by_page = any(c["id"] == "page_ig" and c["ok"] is True for c in checks)
                        # Meta runs the brand's ads on its Instagram when the account is added to the ad account, or
                        # when the ads' page is linked to it (as a brand's usually is): either one is enough
                        checks.append(_check("ad_account_ig", added or by_page,
                                             via="ad_account" if added else ("page" if by_page else ""),
                                             accounts=[str(r.get("username") or r.get("id")) for r in rows][:10]))
                    except MetaError as exc:
                        checks.append(_check("ad_account_ig", None, error=str(exc)[:200]))
        if rivals and ig and ig_token:                    # each competitor, as competitor_posts finds it
            found, lost, via, limited = [], [], "", ""
            with _as({"META_SYSTEM_USER_TOKEN": ig_token, "META_IG_USER_ID": ig}):
                for user in rivals[:10]:
                    fields = f"business_discovery.username({user}){{username}}"
                    try:
                        try:
                            with _discovery():
                                got = _call("GET", ig, fields=fields).get("business_discovery") or {}
                        except MetaError as exc:          # this account is not one the company's token reaches:
                            if not _no_permission(exc):   # another brand's account looks it up (public numbers)
                                raise
                            elsewhere = _discover_elsewhere(fields)
                            if elsewhere is None:
                                raise
                            got, via = elsewhere
                        (found if got.get("username") else lost).append(user)
                    except MetaError as exc:
                        if LIMITED.search(str(exc)):      # Meta's call limit: the rest are not known, not lost
                            limited = str(exc)[:200]
                            break
                        lost.append(user)
            if limited:
                checks.append(_check("competitors", None, limited=True, error=limited, found=found, via=via))
            else:
                checks.append(_check("competitors", not lost, found=found, missing=lost, via=via))
    missing = [c["id"] for c in checks if c["ok"] is False and c["id"] != "competitors"]   # competitors: a job of
    return {"brand": name, "key": key, "instagram": handle, "ready": not missing, "missing": missing, "checks": checks}  # their own


TOKEN_NAME = re.compile(r"META_SYSTEM_USER_TOKEN|IG_TOKEN_[A-Z0-9_]{1,40}|META_ADS_TOKEN(_[A-Z0-9_]{1,40})?")


def account_check(brand: str = "", main_only: bool = False, token: str = "") -> Dict[str, Any]:
    """Every brand's ids and tokens: each works and is the brand's own (Brands page). Reads only. `main_only`: the
    company's main token alone (META_SYSTEM_USER_TOKEN: works, whose, kind, until when, permissions); `token`: one token
    the brands use, by its .env name (a Meta token's name only: no other key is ever read here)."""
    if token and not TOKEN_NAME.fullmatch(str(token)):
        return {"error": "token names a Meta token's .env name: META_SYSTEM_USER_TOKEN, IG_TOKEN_… or META_ADS_TOKEN…"}
    if main_only or token:
        var, cid = (str(token), "token") if token else ("META_SYSTEM_USER_TOKEN", "main_token")
        main = (_token_check(cid, var) if MODE == "real" else _check(cid, bool(os.environ.get(var)), var=var))
        out = {"mode": MODE, "brands": [{"brand": "", "key": "", "ready": main["ok"] is not False,
                                         "missing": [] if main["ok"] is not False else [cid], "checks": [main]}],
               "as_of": datetime.now(_tz()).strftime("%Y-%m-%d %H:%M")}
        return dict(out, demo=True) if MODE != "real" else out
    brands = _brands()
    if brands:
        want = _plain(brand)
        pairs = [(k, b) for k, b in brands.items() if not want or want in {_plain(k), _plain(b.get("name")), _plain(b.get("instagram"))}]
        if want and not pairs:
            return _no_brand(brand)
    else:
        pairs = [("", {"ig_user_id": os.environ.get("META_IG_USER_ID", ""), "page_id": os.environ.get("META_PAGE_ID", ""),
                       "ad_account_id": os.environ.get("META_AD_ACCOUNT_ID", "")})]
    pages: Dict[str, List[str]] = {}
    acts: Dict[str, List[str]] = {}
    for k, b in brands.items():
        if b.get("page_id"):
            pages.setdefault(b["page_id"], []).append(b.get("name") or k)
        if b.get("ad_account_id"):
            acts.setdefault(str(b["ad_account_id"]).replace("act_", "").strip(), []).append(b.get("name") or k)

    def others(table: Dict[str, List[str]], value: str, name: str) -> List[str]:
        return [n for n in table.get(value, []) if n != name]
    out: Dict[str, Any] = {"mode": MODE, "brands": [_account_check_one(
        k, b, others(pages, b.get("page_id", ""), b.get("name") or k),
        others(acts, str(b.get("ad_account_id", "")).replace("act_", "").strip(), b.get("name") or k)) for k, b in pairs],
                           "as_of": datetime.now(_tz()).strftime("%Y-%m-%d %H:%M")}
    if MODE != "real":
        out["demo"] = True
        out["note"] = "the Instagram system is in demo mode: only the settings were checked; Meta itself was not asked"
    return out

TOOLS = {"account_stats": _branded(account_stats, every=_every_account), "account_days": _branded(account_days),
         "post_stats": _branded(post_stats), "stories": _branded(stories),
         "comments": _branded(comments), "competitor_posts": _branded(competitor_posts, every=_first_brand),
         "direct_messages": _branded(direct_messages), "publish_post": _branded(publish_post),
         "publish_readiness": publish_readiness, "direct_readiness": direct_readiness, "account_check": account_check,
         "explore": explore}


CHECK_SIZES = {"account_stats": {"days": 1}, "account_days": {"days": 7}, "post_stats": {"days": 7, "limit": 3},
               "comments": {"days": 7, "limit": 10}, "direct_messages": {"days": 7, "limit": 5},
               "account_check": {"main_only": True}}


def check_sample(tool: str, args: Dict[str, Any]) -> Any:
    """`agentco check instagram --real` (the Connections page's Check, every brand at once): small pieces, so a company
    with many brands is checked in time and within Meta's hourly call limits; the brands' own ids and tokens are checked
    one brand at a time on Marketing → Connections → Brands, so here account_check reads the main token. The
    contract's competitor is a made-up account, so a competitor the company follows is read instead (a brand's first
    in META_BRANDS); a brand that follows none reads its own account through the same business discovery."""
    if tool != "competitor_posts":
        return {**args, **CHECK_SIZES.get(tool, {})}
    brands = _brands()
    if not brands:
        return args
    want = _plain(args.get("brand"))
    pairs = [(k, b) for k, b in brands.items()
             if not want or want in {_plain(k), _plain(b.get("name")), _plain(b.get("instagram"))}] or list(brands.items())
    for key, b in pairs:
        rivals = _listed(_raw_brand(key).get("competitors"))
        if rivals:
            return {**args, "username": rivals[0], "brand": b.get("name") or key}
    key, b = pairs[0]
    own = str(b.get("instagram") or "").lstrip("@")
    return {**args, "username": own, "brand": b.get("name") or key} if own else args
