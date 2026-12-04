"""Metricool (metricool.com): the company's social media planner and analytics, through Metricool's official REST API
(https://app.metricool.com/api — the same calls Metricool's own MCP server makes: github.com/metricool/mcp-metricool).

METRICOOL_MODE=mock   demo data: a brand with Instagram, Facebook and TikTok. Every answer says "demo": true; posts
                      scheduled or removed in the demo are kept in memory until the company restarts.
METRICOOL_MODE=real   the API with METRICOOL_USER_TOKEN (Metricool → Account settings → API; Advanced plan or higher),
                      METRICOOL_USER_ID and METRICOOL_BLOG_ID (the brand: one company, one brand). METRICOOL_NETWORK is
                      the network read when an agent names none (default instagram, else the brand's first network).

Two capabilities. `social`: each network's numbers and posts, comments (Metricool's inbox, never who wrote them), the
competitors the company added in Metricool, and publishing now. `planner`: the networks connected, the best hours to
post, the posts scheduled ahead, scheduling one post on several networks at once, and removing one. Nothing is stored:
everything is read when asked. Every write previews itself (dry_run) and the engine asks a person to approve the exact
post, networks and time first; Metricool publishes it by itself then. Times are the company's (COMPANY_TIMEZONE): what
agents give and read, and what Metricool is sent. The token never appears in an answer or an error. `explore`
(agentco/explore.py) reads Metricool's other read endpoints (EXPLORE): ads campaigns, stories, audience breakdowns…

Paths and shapes follow Metricool's OpenAPI spec (app.metricool.com/api/swagger.json, read 2026-10-29) and the calls of
its own MCP server (mcp-metricool 1.1.9 on PyPI). Not yet run against a real account: `agentco check metricool --real`.
"""

from __future__ import annotations

import json
import os
import random
import re
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

MODE = os.environ.get("METRICOOL_MODE", "mock")
BASE = "https://app.metricool.com/api"
SOURCE = "Metricool"

# our network names (what agents say) → Metricool's
METRICOOL = {"instagram": "instagram", "facebook": "facebook", "tiktok": "tiktok", "youtube": "youtube",
             "linkedin": "linkedin", "x": "twitter", "threads": "threads", "bluesky": "bluesky", "pinterest": "pinterest",
             "google_business": "gmb", "twitch": "twitch"}
ALIASES = {"ig": "instagram", "insta": "instagram", "fb": "facebook", "twitter": "x", "yt": "youtube", "gmb": "google_business",
           "google": "google_business", "google business": "google_business", "google business profile": "google_business"}
NAMES = {"instagram": "Instagram", "facebook": "Facebook", "tiktok": "TikTok", "youtube": "YouTube", "linkedin": "LinkedIn",
         "x": "X", "threads": "Threads", "bluesky": "Bluesky", "pinterest": "Pinterest",
         "google_business": "Google Business Profile", "twitch": "Twitch"}
SCHEDULABLE = ("instagram", "facebook", "tiktok", "youtube", "linkedin", "x", "threads", "bluesky", "google_business")
BEST_TIMES = ("instagram", "facebook", "tiktok", "youtube", "linkedin", "x")      # /v2/scheduler/besttimes/{provider}
COMPETITORS = ("instagram", "facebook", "youtube", "x", "twitch", "bluesky")
NEEDS_MEDIA = ("instagram", "tiktok", "youtube")
STORIES = ("instagram", "facebook")
TEXT_LIMITS = {"instagram": 2200, "tiktok": 2200, "threads": 500, "bluesky": 300, "linkedin": 3000, "google_business": 1500,
               "facebook": 63000}
VIDEO = re.compile(r"\.(mp4|mov|m4v|webm)(\?|#|$)", re.I)
IMAGE = re.compile(r"\.(jpe?g|png|webp|gif|heic|avif)(\?|#|$)", re.I)
SOONEST_MIN = 10                # a post is scheduled at least this far ahead: someone has to approve it first
LATEST_DAYS = 365
RANKED = "ranked by what people do with a post: shares ×4, saves ×3, comments ×2, likes ×1, per 100 people reached"

WORDS = {                       # what a person reads (the approval preview, the result), in their language
    "post": {"en": "a post", "uz": "post", "ru": "пост"},
    "reel": {"en": "a reel", "uz": "reels", "ru": "рилс"},
    "story": {"en": "a story", "uz": "storis", "ru": "сторис"},
    "said": {"en": "«{text}» ({n} characters)", "uz": "«{text}» ({n} belgi)", "ru": "«{text}» ({n} символов)"},
    "no_text": {"en": "no text", "uz": "matnsiz", "ru": "без текста"},
    "media": {"en": "Media: {n} ({first}). ", "uz": "Media: {n} ta ({first}). ", "ru": "Медиа: {n} ({first}). "},
    "no_media": {"en": "No media. ", "uz": "Mediasiz. ", "ru": "Без медиа. "},
    "titled": {"en": "YouTube title «{title}». ", "uz": "YouTube sarlavhasi «{title}». ", "ru": "Название на YouTube «{title}». "},
    "comment": {"en": "First comment: «{text}». ", "uz": "Birinchi izoh: «{text}». ", "ru": "Первый комментарий: «{text}». "},
    "ai": {"en": "Labelled as made with AI. ", "uz": "AI bilan yasalgan deb belgilanadi. ", "ru": "С пометкой «создано ИИ». "},
    "schedule": {"en": "Schedule {what} — {networks}, {when} ({tz}): {said}. {extra}Metricool publishes it by itself then.",
                 "uz": "Rejalashtirish ({what}) — {networks}, {when} ({tz}): {said}. {extra}O'sha vaqtda Metricool o'zi joylaydi.",
                 "ru": "Запланировать ({what}) — {networks}, {when} ({tz}): {said}. {extra}Metricool опубликует сам в это время."},
    "draft": {"en": "Save {what} as a draft in Metricool — {networks}, {when} ({tz}): {said}. {extra}Nothing is published.",
              "uz": "Metricool'da qoralama ({what}) — {networks}, {when} ({tz}): {said}. {extra}Hech narsa joylanmaydi.",
              "ru": "Черновик в Metricool ({what}) — {networks}, {when} ({tz}): {said}. {extra}Ничего не публикуется."},
    "publish": {"en": "Publish {what} now through Metricool — {networks}: {said}. {extra}",
                "uz": "Hozir joylash ({what}), Metricool orqali — {networks}: {said}. {extra}",
                "ru": "Опубликовать сейчас ({what}) через Metricool — {networks}: {said}. {extra}"},
    "scheduled": {"en": "Scheduled: {networks}, {when}.", "uz": "Rejalashtirildi: {networks}, {when}.",
                  "ru": "Запланировано: {networks}, {when}."},
    "saved": {"en": "Saved as a draft: {networks}, {when}.", "uz": "Qoralama saqlandi: {networks}, {when}.",
              "ru": "Сохранено как черновик: {networks}, {when}."},
    "published": {"en": "Sent to {networks}: Metricool publishes it within minutes.",
                  "uz": "Yuborildi ({networks}): Metricool bir necha daqiqada joylaydi.",
                  "ru": "Отправлено ({networks}): Metricool опубликует в течение нескольких минут."},
    "cancel": {"en": "Remove a planned post — {networks}, {when}: {said}. It will not be published.",
               "uz": "Rejalashtirilgan postni olib tashlash — {networks}, {when}: {said}. U joylanmaydi.",
               "ru": "Удалить запланированный пост — {networks}, {when}: {said}. Он не будет опубликован."},
    "cancelled": {"en": "Removed: the post planned for {when} will not be published.",
                  "uz": "Olib tashlandi: {when} dagi post joylanmaydi.",
                  "ru": "Удалено: пост на {when} не будет опубликован."},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
}


class MetricoolError(Exception):
    pass


# ------------------------------------------------------------------ helpers

def _lang() -> str:
    """The reader's language: the approver's while an approved call runs (agentco.runtime.acting), else the company's."""
    lang = None
    try:
        from agentco.runtime import acting
        lang = acting.language()
    except Exception:  # noqa: BLE001 — outside the platform (a script): the company's language
        lang = None
    lang = lang or os.environ.get("COMPANY_LANGUAGE", "en")
    return lang if lang in ("uz", "ru", "en") else "en"


def _t(key: str, **kw: Any) -> str:
    return WORDS[key][_lang()].format(**kw)


def _num(v: Any) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _first(row: Dict[str, Any], *keys: str) -> Any:
    """The first of several names a value may come under (Metricool's answers differ a little per network)."""
    for k in keys:
        v = row.get(k)
        if isinstance(v, dict) and "value" in v:
            v = v["value"]
        if v not in (None, ""):
            return v
    return None


def _clip(text: Any, n: int = 120) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def _tzname() -> str:
    return os.environ.get("COMPANY_TIMEZONE") or "Asia/Tashkent"


def _now() -> datetime:
    """Now on the company's clock (naive), never the server's."""
    from agentco.runtime.clock import company_now
    return company_now().replace(second=0, microsecond=0)


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()


def _when(text: Any) -> Optional[datetime]:
    """'YYYY-MM-DD HH:MM' (or with T, or seconds) on the company's clock."""
    text = str(text or "").strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19] if fmt.endswith("%S") else text[:16], fmt)
        except ValueError:
            continue
    return None


def _local(stamp: Any, tz: Optional[str]) -> Optional[datetime]:
    """A Metricool date ({dateTime, timezone} or an ISO string, in that time zone) on the company's clock."""
    if isinstance(stamp, dict):
        tz, stamp = stamp.get("timezone") or tz, stamp.get("dateTime") or stamp.get("date")
    text = str(stamp or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        moment = _when(text)
        if moment is None:
            return None
    if moment.tzinfo is None and tz and tz != _tzname():
        try:
            from zoneinfo import ZoneInfo
            moment = moment.replace(tzinfo=ZoneInfo(tz))
        except Exception:  # noqa: BLE001 — unknown zone: read it as the company's
            pass
    if moment.tzinfo is not None:
        from agentco.runtime.clock import local
        return local(moment)
    return moment


def _network(name: Any) -> Optional[str]:
    key = " ".join(str(name or "").strip().lower().replace("_", " ").split())
    key = ALIASES.get(key, key.replace(" ", "_"))
    return key if key in METRICOOL else None


def _names(nets: List[str]) -> str:
    return ", ".join(NAMES.get(n, n) for n in nets)


def _hide(text: str) -> str:
    token = os.environ.get("METRICOOL_USER_TOKEN", "")
    return text.replace(token, "***") if token else text


def _missing() -> Optional[Dict[str, Any]]:
    need = [v for v in ("METRICOOL_USER_TOKEN", "METRICOOL_USER_ID", "METRICOOL_BLOG_ID") if not os.environ.get(v)]
    return {"error": f"Metricool is not connected yet: {', '.join(need)} missing in .env", "needs": need} if need else None


def _message(body: Any) -> str:
    if isinstance(body, dict):
        for k in ("message", "error", "detail", "errorMessage", "title"):
            if isinstance(body.get(k), str) and body[k].strip():
                return body[k].strip()[:300]
    if isinstance(body, str):
        return body.strip()[:300]
    return ""


def _call(method: str, path: str, params: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
    """One API call as the company's Metricool user and brand: a growing pause and retry on 429; errors carry
    Metricool's message only, never the token."""
    import httpx
    token = os.environ.get("METRICOOL_USER_TOKEN", "")
    query = {"userId": os.environ.get("METRICOOL_USER_ID", ""), "blogId": os.environ.get("METRICOOL_BLOG_ID", "")}
    query.update(params or {})
    query = {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in query.items() if v not in (None, "")}
    headers = {"X-Mc-Auth": token, "Accept": "application/json"}
    r = None
    for attempt in range(4):
        try:
            r = httpx.request(method, BASE + path, params=query, json=body, headers=headers, timeout=60)
        except httpx.HTTPError as exc:
            raise MetricoolError(f"Metricool did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(min(float(r.headers.get("Retry-After") or 2 ** attempt), 20))
    try:
        data = r.json() if r.content else {}
    except ValueError:
        data = r.text
    if r.status_code in (401, 403):
        raise MetricoolError(_hide(f"Metricool refused the API token or this brand ({_message(data) or r.status_code}): "
                                   "check METRICOOL_USER_TOKEN, METRICOOL_USER_ID and METRICOOL_BLOG_ID; the API needs "
                                   "Metricool's Advanced plan or higher"))
    if r.status_code >= 400:
        raise MetricoolError(_hide(f"Metricool: {_message(data) or 'HTTP ' + str(r.status_code)}"))
    return data


def _rows(data: Any) -> List[Dict[str, Any]]:
    """The list in an answer: the answer itself, or its `data` (sometimes one level deeper)."""
    for _ in range(3):
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
        if isinstance(data, dict) and "data" in data:
            data = data["data"]
            continue
        break
    return []


def _span(days: int, offset: bool = False) -> Dict[str, str]:
    """The last N days up to today on the company's clock, as Metricool's from/to (local time + timezone; the
    timelines want the offset in the time itself)."""
    end = _now().replace(hour=23, minute=59, second=59)
    start = (end - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0)
    if offset:
        from agentco.runtime.clock import company_tz
        zone = company_tz()
        show = (lambda m: m.replace(tzinfo=zone).isoformat()) if zone else (lambda m: m.strftime("%Y-%m-%dT%H:%M:%S"))
        return {"from": show(start), "to": show(end), "timezone": _tzname()}
    return {"from": start.strftime("%Y-%m-%dT%H:%M:%S"), "to": end.strftime("%Y-%m-%dT%H:%M:%S"), "timezone": _tzname()}


# ------------------------------------------------------------------ the brand and its networks

BRAND_FIELDS = {                 # where a brand (GET /admin/simpleProfiles: PublicBlog) names each connected account
    "instagram": ("instagram",), "facebook": ("facebook", "facebookPageId"), "tiktok": ("tiktok",),
    "youtube": ("youtubeChannelName", "youtube"), "linkedin": ("linkedInCompanyName", "linkedinCompany"), "x": ("twitter",),
    "threads": ("threadsAccountName", "threads"), "bluesky": ("blueskyHandle", "bluesky"), "pinterest": ("pinterest",),
    "google_business": ("gmbAccountName", "gmb"), "twitch": ("twitchName", "twitch")}
AT = ("instagram", "tiktok", "x", "threads")
_cache: Dict[str, Any] = {}


def _handle(net: str, value: Any) -> Optional[str]:
    if isinstance(value, dict):
        value = value.get("username") or value.get("name") or value.get("id")
    value = str(value or "").strip()
    if not value or value.lower() in ("false", "none", "null"):
        return None
    return "@" + value if net in AT and not value.startswith("@") and " " not in value else value


def _brand() -> Dict[str, Any]:
    """The brand METRICOOL_BLOG_ID names: its name, time zone and connected networks (kept for 10 minutes)."""
    hit = _cache.get("brand")
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    blog = str(os.environ.get("METRICOOL_BLOG_ID", ""))
    brands = _rows(_call("GET", "/admin/simpleProfiles"))
    brand = next((b for b in brands if str(_first(b, "id", "blogId")) == blog and not b.get("deleted")), None)
    if brand is None:
        raise MetricoolError(f"brand {blog} is not in this Metricool account: check METRICOOL_BLOG_ID "
                             f"({len(brands)} brand(s) there)")
    channels = []
    for net, fields in BRAND_FIELDS.items():
        account = next((_handle(net, brand.get(f)) for f in fields if _handle(net, brand.get(f))), None)
        if account:
            channels.append({"network": net, "account": account})
    out = {"brand": str(_first(brand, "label", "title") or blog), "timezone": brand.get("timezone"), "channels": channels,
           "instagram_login": str(brand.get("instagramConnectionType") or "")}
    _cache["brand"] = (time.time(), out)
    return out


def _connected() -> Dict[str, Optional[str]]:
    if MODE == "mock":
        return {c["network"]: c["account"] for c in DEMO_BRAND["channels"]}
    return {c["network"]: c["account"] for c in _brand()["channels"]}


def _pick(network: Any, allowed: Tuple[str, ...] = tuple(METRICOOL)) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """(the network to read, None) or (None, a refusal): a network the brand has connected, the main one when none is named."""
    have = _connected()
    if not network:
        main = _network(os.environ.get("METRICOOL_NETWORK"))
        net = main if main in have else ("instagram" if "instagram" in have else next(iter(have), None))
        if net is None:
            return None, {"error": "no social network is connected to this brand in Metricool yet: connect one there first"}
    else:
        net = _network(network)
        if net is None:
            return None, {"error": f"unknown network '{network}'; these are connected: {', '.join(have) or 'none'}"}
        if net not in have:
            return None, {"error": f"{NAMES[net]} is not connected to this brand in Metricool; connected: {', '.join(have) or 'none'}"}
    if net not in allowed:
        return None, {"error": f"Metricool does not offer this for {NAMES[net]}; it does for: {', '.join(NAMES[n] for n in allowed)}"}
    return net, None


# ------------------------------------------------------------------ demo data

DEMO_BRAND = {"brand": "Demo Brand", "timezone": "Asia/Tashkent",
              "channels": [{"network": "instagram", "account": "@demo_brand"}, {"network": "facebook", "account": "Demo Brand"},
                           {"network": "tiktok", "account": "@demo_brand"}]}
DEMO_FOLLOWERS = {"instagram": 12480, "facebook": 5310, "tiktok": 20950}
DEMO_KINDS = {"instagram": ["reel", "photo", "carousel"], "facebook": ["post", "reel", "video"], "tiktok": ["video"]}
DEMO_REACH = {"instagram": (900, 7000), "facebook": (300, 2500), "tiktok": (1500, 16000)}
DEMO_CAPTIONS = [
    "Yangi ta'm keldi! Sinab ko'rdingizmi? 🔥", "Oshxonamiz ichidan: hammasi qanday tayyorlanadi 👀",
    "3 ta sabab: nega mijozlarimiz qaytib kelishadi 👇", "Aksiya: 2 ta xaridga 1 ta sovg'a 🎁", "Jamoamiz bilan tanishing 👋",
    "Qaysi birini tanlaysiz: A yoki B? Izohda yozing 👇", "Yetkazib berish endi Chilonzorda ham 🚚",
    "Qanday saqlash kerak: 4 ta foydali maslahat", "Yangi filial ochildi! 📍", "Mijozimiz fikri ❤️"]
DEMO_HOURS = {"instagram": (12, 19, 21), "facebook": (9, 13, 20), "tiktok": (18, 21, 22), "youtube": (17, 20, 21),
              "linkedin": (9, 12, 17), "x": (8, 12, 18)}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_demo_posts: Dict[str, List[Dict[str, Any]]] = {}
_demo_plan: List[Dict[str, Any]] = []


def _seed(text: str) -> int:
    return sum(map(ord, text))


def _demo(net: str) -> List[Dict[str, Any]]:
    """A month of posts per network, the same every run: one post that took off, one weak one."""
    if net in _demo_posts:
        return _demo_posts[net]
    rnd = random.Random(_seed(net))
    now = _now().replace(minute=0)
    posts = []
    for i, caption in enumerate(DEMO_CAPTIONS):
        kind = rnd.choice(DEMO_KINDS.get(net, ["post"]))
        reach = rnd.randint(*DEMO_REACH.get(net, (300, 3000)))
        likes = int(reach * rnd.uniform(0.03, 0.08))
        posts.append({"id": f"demo-{net}-{i + 1}", "when": (now - timedelta(days=i * 3 + 1)).replace(hour=rnd.choice(DEMO_HOURS.get(net, (19,)))),
                      "type": kind, "caption": caption, "link": f"https://example.com/demo/{net}/{i + 1}", "reach": reach,
                      "views": int(reach * rnd.uniform(1.2, 2.4)), "likes": likes, "comments": int(likes * rnd.uniform(0.03, 0.1)),
                      "shares": int(reach * rnd.uniform(0.003, 0.02)), "saves": int(reach * rnd.uniform(0.002, 0.015))})
    posts[1].update(reach=posts[1]["reach"] * 6, views=posts[1]["views"] * 7, shares=posts[1]["shares"] * 9 + 40, saves=posts[1]["saves"] * 5 + 20)
    posts[6].update(reach=max(posts[6]["reach"] // 9, 60), likes=3, comments=0, shares=0, saves=1)
    _demo_posts[net] = posts
    return posts


def _demo_row(p: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": p["id"], "date": p["when"].strftime("%Y-%m-%d %H:%M"), "hour": p["when"].hour, "type": p["type"],
            "caption": _clip(p["caption"]), "link": p["link"], "reach": p["reach"], "views": p["views"], "likes": p["likes"],
            "comments": p["comments"], "shares": p["shares"], "saves": p["saves"]}


def _plan() -> List[Dict[str, Any]]:
    if not _demo_plan:
        now = _now()
        _demo_plan.extend([
            {"id": "demo-plan-1", "when": (now + timedelta(days=1)).replace(hour=19, minute=0), "networks": ["instagram", "facebook"],
             "kind": "reel", "text": "Oshxonamiz ichidan 👀 Har kuni ertalab 7:00 dan", "media": 1, "draft": False},
            {"id": "demo-plan-2", "when": (now + timedelta(days=3)).replace(hour=12, minute=0), "networks": ["instagram"],
             "kind": "post", "text": "Dam olish kunlari rejangiz qanday?", "media": 3, "draft": False}])
    return _demo_plan


# ------------------------------------------------------------------ real reads: posts of a network

POSTS_PATHS = {                  # the posts analytics of each network (Reels and Stories are their own lists)
    "instagram": ("/v2/analytics/posts/instagram", "/v2/analytics/reels/instagram"),
    "facebook": ("/v2/analytics/posts/facebook", "/v2/analytics/reels/facebook"),
    "tiktok": ("/v2/analytics/posts/tiktok",), "youtube": ("/v2/analytics/posts/youtube",),
    "linkedin": ("/v2/analytics/posts/linkedin",), "x": ("/v2/analytics/posts/twitter",),
    "threads": ("/v2/analytics/posts/threads",), "bluesky": ("/v2/analytics/posts/bluesky",),
    "pinterest": ("/v2/analytics/posts/pinterest",)}


def _post_row(net: str, p: Dict[str, Any], reels: bool) -> Optional[Dict[str, Any]]:
    """One post of Metricool's analytics as the contract's row (InstagramPost/Reel, FacebookPost, TikTokPost… name the
    same numbers differently)."""
    when = _local(_first(p, "publishedAt", "created", "createTime", "date", "publicationDate", "timestamp"), _tzname())
    if when is None:
        return None
    kind = "reel" if reels else str(_first(p, "type", "mediaType", "postType") or ("video" if net in ("tiktok", "youtube") else "post")).lower()
    kind = {"image": "photo", "carousel_album": "carousel", "reels": "reel", "feed": "post", "short": "reel"}.get(kind, kind)
    return {"id": str(_first(p, "postId", "reelId", "videoId", "id", "mediaId") or ""), "date": when.strftime("%Y-%m-%d %H:%M"),
            "hour": when.hour, "type": kind,
            "caption": _clip(_first(p, "content", "text", "videoDescription", "caption", "title", "description")),
            "link": _first(p, "url", "shareUrl", "permalink", "link"),
            "reach": _num(_first(p, "reach", "impressionsUnique", "uniqueViews", "views", "viewCount", "impressions")),
            "views": _num(_first(p, "views", "videoViews", "viewCount", "plays", "impressions")),
            "likes": _num(_first(p, "likes", "likeCount", "reactions", "favorites")),
            "comments": _num(_first(p, "comments", "commentCount", "replies")),
            "shares": _num(_first(p, "shares", "shareCount", "retweets", "reposts")),
            "saves": _num(_first(p, "saved", "saves", "bookmarks"))}


def _posts(net: str, days: int) -> List[Dict[str, Any]]:
    rows, seen = [], set()
    for i, path in enumerate(POSTS_PATHS.get(net, ())):
        try:
            data = _call("GET", path, _span(days))
        except MetricoolError:
            if i == 0:
                raise
            continue                                         # Reels not offered for this account: the posts are enough
        for p in _rows(data):
            row = _post_row(net, p, reels=i == 1)
            if row and (row["id"], row["date"]) not in seen:
                seen.add((row["id"], row["date"]))
                rows.append(row)
    return sorted(rows, key=lambda r: r["date"], reverse=True)


FOLLOWERS = {                    # the followers metric of each network (Metricool's MCP catalog, network_subject_metrics)
    "instagram": "followers", "facebook": "pageFollows", "tiktok": "followers_count", "linkedin": "followers",
    "threads": "followers_count", "bluesky": "followers_count", "pinterest": "followers"}
FOLLOWERS_LEGACY = {"youtube": "yttotalSubscribers", "x": "twitterFollowers", "twitch": "twitchTotalFollowers"}


def _followers(net: str, days: int) -> Optional[int]:
    """The account's followers at the end of the period, from Metricool's timeline of its followers metric; None when
    Metricool does not say."""
    try:
        if net in FOLLOWERS_LEGACY:                      # these accounts' timelines are on the older /stats endpoint
            span = _span(days)
            data = _call("GET", f"/stats/timeline/{FOLLOWERS_LEGACY[net]}",
                         {"start": span["from"][:10].replace("-", ""), "end": span["to"][:10].replace("-", ""),
                          "timezone": _tzname()})
            values = [_num(row[-1]) for row in (data if isinstance(data, list) else []) if isinstance(row, list) and row]
        elif net in FOLLOWERS:
            extra = {"metricType": "account"} if net == "linkedin" else {"subject": "account"}
            data = _call("GET", "/v2/analytics/timelines", dict(_span(days, offset=True), network=METRICOOL[net],
                                                                metric=FOLLOWERS[net], **extra))
            points: List[Any] = []
            for row in _rows(data):
                points.extend(row.get("values") or [])
            values = [_num(p.get("value")) for p in points if isinstance(p, dict)]
        else:
            return None
    except MetricoolError:
        return None
    values = [v for v in values if v > 0]
    return values[-1] if values else None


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
                           "avg_engagement_pct": round(sum(r["engagement_pct"] for r in mine) / len(mine), 2)}
    hours: Dict[int, List[int]] = {}
    for r in rows:
        hours.setdefault(r["hour"], []).append(r["reach"])
    best_hours = sorted(({"hour": f"{h:02d}:00", "avg_reach": round(sum(v) / len(v)), "posts": len(v)} for h, v in hours.items()),
                        key=lambda x: -x["avg_reach"])[:3]
    ranked = sorted(rows, key=lambda r: (-r["score"], -r["reach"]))
    brief = lambda r: {k: r[k] for k in ("id", "date", "type", "caption", "link", "reach", "shares", "saves", "score")}  # noqa: E731
    return {"by_format": by_format, "best_hours": best_hours, "top": [brief(r) for r in ranked[:5]],
            "bottom": [brief(r) for r in ranked[-3:][::-1]] if len(ranked) > 5 else [], "how_ranked": RANKED}


def _totals(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    return {"posts": len(rows), "reach": sum(r["reach"] for r in rows), "views": sum(r["views"] for r in rows),
            "likes": sum(r["likes"] for r in rows), "comments": sum(r["comments"] for r in rows),
            "shares": sum(r["shares"] for r in rows), "saves": sum(r["saves"] for r in rows)}


# ------------------------------------------------------------------ social: the networks' numbers

def account_stats(days: int = 7, audience: bool = False, network: str = "", brand: str = "") -> Dict[str, Any]:
    """One network of the brand over the last N days: followers and the totals of its posts in that time."""
    days = max(1, min(int(days or 7), 30))
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        net, refused = _pick(network)
        if refused:
            return refused
        have = _connected()
        others = [n for n in have if n != net]
        note = "totals are the sums of the posts published in these days (Metricool); compare networks per 100 people reached"
        if MODE == "mock":
            since = _now() - timedelta(days=days)
            rows = [_demo_row(p) for p in _demo(net) if p["when"] >= since]
            out: Dict[str, Any] = {"account": have[net], "network": net, "followers": DEMO_FOLLOWERS.get(net), "days": days,
                                   "totals": _totals(rows), "other_networks": others, "note": note, "demo": True,
                                   "source": "Metricool (demo data)"}
        else:
            rows = _posts(net, days)
            out = {"account": have[net], "network": net, "followers": _followers(net, days), "days": days,
                   "totals": _totals(rows), "other_networks": others, "note": note, "as_of": _stamp(), "source": SOURCE}
        if audience:
            out["audience"] = {"note": "followers' age, gender and city: explore's `audience` endpoint (Metricool's "
                                       "distribution) gives them"}
        return out
    except MetricoolError as exc:
        return {"error": str(exc)}


def post_stats(days: int = 30, limit: int = 25, network: str = "", brand: str = "") -> Dict[str, Any]:
    days, limit = max(1, min(int(days or 30), 90)), max(1, min(int(limit or 25), 50))
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        net, refused = _pick(network)
        if refused:
            return refused
        account = _connected()[net]
        if MODE == "mock":
            since = _now() - timedelta(days=days)
            rows = [_demo_row(p) for p in _demo(net) if p["when"] >= since][:limit]
            return dict({"account": account, "network": net, "days": days, "posts": rows}, **_summary(rows),
                        demo=True, source="Metricool (demo data)")
        rows = _posts(net, days)[:limit]
        return dict({"account": account, "network": net, "days": days, "posts": rows}, **_summary(rows),
                    as_of=_stamp(), source=SOURCE)
    except MetricoolError as exc:
        return {"error": str(exc)}


def _competitor(name: str, followers: Optional[int], posts: List[Dict[str, Any]]) -> Dict[str, Any]:
    dates = sorted(datetime.strptime(p["date"], "%Y-%m-%d") for p in posts if p.get("date"))
    weeks = max((dates[-1] - dates[0]).days / 7, 1) if len(dates) > 1 else 1
    base = max(followers or 0, 1)
    for p in posts:
        p["engagement_pct"] = round((p["likes"] + p["comments"]) / base * 100, 2) if followers else None
    scored = [p for p in posts if p["engagement_pct"] is not None]
    by_format: Dict[str, Any] = {}
    for kind in sorted({p["type"] for p in posts}):
        mine = [p for p in scored if p["type"] == kind]
        by_format[kind] = {"posts": len([p for p in posts if p["type"] == kind]),
                           "avg_engagement_pct": round(sum(p["engagement_pct"] for p in mine) / len(mine), 2) if mine else None}
    return {"account": name, "followers": followers, "posts_per_week": round(len(posts) / weeks, 1) if posts else None,
            "avg_engagement_pct": round(sum(p["engagement_pct"] for p in scored) / len(scored), 2) if scored else None,
            "by_format": by_format, "top": sorted(scored, key=lambda p: -p["engagement_pct"])[:3], "recent": posts}


def competitor_posts(username: str, limit: int = 12, network: str = "", brand: str = "", days: int = 0) -> Dict[str, Any]:
    """A competitor the company added in Metricool (Analytics → Competitors): followers, posts a week, engagement, best
    posts. Metricool reads only public accounts added there; nothing is scraped. `days`: every post of the last N days
    (at most 90; the Analytics page compares 60 days), instead of the latest `limit` of the last 60."""
    who = str(username or "").strip().lstrip("@")
    limit = max(1, min(int(limit or 12), 30))
    try:
        days = max(0, min(int(days or 0), 90))
    except (TypeError, ValueError):
        days = 0
    if days:
        limit = 50
    if not re.fullmatch(r"[\w.\- ]{1,60}", who):
        return {"error": "give the competitor's account name, e.g. @brand"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        net, refused = _pick(network, COMPETITORS)
        if refused:
            return refused
        if MODE == "mock":
            rnd = random.Random(_seed(who + net))
            followers = rnd.randint(5000, 80000)
            now = _now()
            posts = []
            for i in range(limit):
                kind = rnd.choice(["reel", "reel", "photo", "carousel"] if net == "instagram" else ["post", "video"])
                likes = int(followers * rnd.uniform(0.004, 0.03) * (2.2 if kind in ("reel", "video") else 1))
                posts.append({"date": (now - timedelta(days=i * rnd.uniform(1.2, 2.6))).strftime("%Y-%m-%d"), "type": kind,
                              "caption": rnd.choice(["Yangi mahsulot 🔥", "Aksiya faqat bugun!", "Mijozlarimiz fikri",
                                                     "Qanday tayyorlanadi 👀", "Savolingiz bormi? Izohda yozing"]),
                              "link": None, "likes": likes, "comments": int(likes * rnd.uniform(0.02, 0.08))})
            return dict(_competitor("@" + who, followers, posts), network=net, demo=True,
                        source="Metricool competitors (demo data)")
        span = _span(days or 60)
        rivals = _rows(_call("GET", f"/v2/analytics/competitors/{METRICOOL[net]}", dict(span, limit=50)))
        key = who.lower()
        rival = next((r for r in rivals if key in {str(_first(r, f) or "").lstrip("@").lower()
                                                     for f in ("screenName", "displayName", "username", "providerId", "id")}), None)
        if rival is None:
            names = ", ".join(str(_first(r, "screenName", "displayName") or "?") for r in rivals[:10]) or "none yet"
            return {"error": f"@{who} is not among this brand's {NAMES[net]} competitors in Metricool; add it there first "
                             f"(Analytics → Competitors). Added now: {names}"}
        rid = str(_first(rival, "id", "providerId") or "")
        if not re.fullmatch(r"[\w\-.]{1,80}", rid):
            return {"error": f"Metricool gave no usable id for @{who}"}
        paths = [f"/v2/analytics/competitors/{METRICOOL[net]}/{rid}/posts"]
        if net == "instagram":
            paths.append(f"/v2/analytics/competitors/instagram/{rid}/reels")
        posts = []
        for i, path in enumerate(paths):
            try:
                found = _rows(_call("GET", path, dict(span, limit=limit)))
            except MetricoolError:
                if i == 0:
                    raise
                continue
            for p in found:
                when = _local(_first(p, "publishedAt", "created", "createTime", "date", "timestamp"), _tzname())
                posts.append({"date": when.strftime("%Y-%m-%d") if when else None,
                              "type": "reel" if i == 1 else str(_first(p, "type", "mediaType") or "post").lower(),
                              "caption": _clip(_first(p, "content", "text", "caption", "title"), 80),
                              "link": _first(p, "url", "permalink", "link"),
                              "likes": _num(_first(p, "likes", "likeCount", "reactions", "favorites")),
                              "comments": _num(_first(p, "comments", "commentCount", "replies"))})
        posts = sorted(posts, key=lambda p: p["date"] or "", reverse=True)[:limit]
        followers = _num(_first(rival, "followers", "followersCount", "subscribers")) or None
        return dict(_competitor("@" + str(_first(rival, "screenName") or who).lstrip("@"), followers, posts), network=net,
                    as_of=_stamp(), source=f"{SOURCE} competitors")
    except MetricoolError as exc:
        return {"error": str(exc)}


INBOX = {                        # GET /v2/inbox/post-comments?provider=… (Metricool's inbox: the 50 latest posts per network)
    "instagram": ("INSTAGRAMBUSINESS", "INSTAGRAM"), "facebook": ("FACEBOOK",), "tiktok": ("TIKTOKBUSINESS",),
    "youtube": ("YOUTUBE",), "linkedin": ("LINKEDIN",), "google_business": ("GMB",)}
DEMO_COMMENTS = [(0, "Narxi qancha?"), (0, "Сколько стоит?"), (3, "Aksiya qachongacha?"), (3, "Promo kod ishlamadi 😕"),
                 (6, "Sergeli tumaniga yetkazib berasizlarmi?"), (6, "Доставка есть в Юнусабад?"), (8, "Samarqandda ham ochinglar!"),
                 (1, "Juda mazali ekan, rahmat!"), (1, "Zo'r video 🔥"), (2, "Порция стала меньше"), (5, "B variant albatta!"),
                 (9, "Sifat a'lo 👍"), (0, "Narxini yozib qo'yinglar"), (4, "Dam olish kunlari soat nechagacha ishlaysizlar?")]


def comments(days: int = 7, limit: int = 100, network: str = "", brand: str = "") -> Dict[str, Any]:
    """Comments on the brand's own recent posts (Metricool's inbox), never who wrote them: what people ask for, praise
    and complain about."""
    days, limit = max(1, min(int(days or 7), 30)), max(1, min(int(limit or 100), 300))
    note = "Authors are left out on purpose. Group the comments by theme, count them, quote short examples."
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        net, refused = _pick(network, tuple(INBOX))
        if refused:
            return refused
        cutoff = _now() - timedelta(days=days)
        if MODE == "mock":
            posts, rnd, out = _demo(net), random.Random(_seed(net) + 11), []
            for idx, text in DEMO_COMMENTS:
                when = posts[idx]["when"] + timedelta(hours=rnd.randint(1, 30))
                if when >= cutoff:
                    out.append({"post": posts[idx]["link"], "post_caption": _clip(posts[idx]["caption"], 60), "text": text,
                                "date": when.strftime("%Y-%m-%d %H:%M"), "likes": None, "answered": rnd.random() < 0.35})
            out = sorted(out, key=lambda c: c["date"], reverse=True)[:limit]
            return {"network": net, "days": days, "count": len(out), "unanswered": sum(1 for c in out if not c["answered"]),
                    "comments": out, "note": note, "demo": True, "source": "Metricool (demo data)"}
        providers = list(INBOX[net])
        if net == "instagram" and _brand().get("instagram_login") == "FACEBOOK_LOGIN":
            providers.reverse()
        threads, problems = None, []
        for provider in providers:
            try:
                found = _rows(_call("GET", "/v2/inbox/post-comments", {"provider": provider}))
            except MetricoolError as exc:
                problems.append(str(exc))
                continue
            threads = found if found or threads is None else threads
            if found:
                break
        if threads is None:
            raise MetricoolError(problems[0] if problems else "Metricool gave no comments")
        out = []
        for thread in threads:
            root = thread.get("root") or {}
            when = _local(root.get("creationDate") or thread.get("creationDate"), _tzname())
            if when is None or when < cutoff or not root.get("text"):
                continue
            post = root.get("element") or {}
            brand = {str(v) for v in ((post.get("owner") or {}).get("id"), (post.get("owner") or {}).get("name")) if v}
            replies = [c for c in (root.get("comments") or []) if isinstance(c, dict)]
            answered = (str(thread.get("status") or "").upper() == "RESOLVED"
                        or any(str(c.get("owner") or "") in brand for c in replies))
            out.append({"post": post.get("link"), "post_caption": _clip(post.get("text"), 60), "text": root.get("text"),
                        "date": when.strftime("%Y-%m-%d %H:%M"), "likes": None, "answered": answered})
        out = sorted(out, key=lambda c: c["date"], reverse=True)[:limit]
        return {"network": net, "days": days, "count": len(out), "unanswered": sum(1 for c in out if not c["answered"]),
                "comments": out, "note": note + " Metricool keeps the comments of each network's 50 latest posts.",
                "as_of": _stamp(), "source": f"{SOURCE} inbox"}
    except MetricoolError as exc:
        return {"error": str(exc)}


# ------------------------------------------------------------------ planner: channels, best hours, the calendar

def channels(brand: str = "") -> Dict[str, Any]:  # brand: Metricool holds one brand
    if MODE == "mock":
        return dict(json.loads(json.dumps(DEMO_BRAND)), demo=True, source="Metricool (demo data)")
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        brand = _brand()
        return {"brand": brand["brand"], "timezone": _tzname(), "brand_timezone": brand["timezone"],
                "channels": brand["channels"], "as_of": _stamp(), "source": SOURCE}
    except MetricoolError as exc:
        return {"error": str(exc)}


def _best(points: List[Tuple[datetime, float]], net: str) -> Dict[str, Any]:
    ranked = sorted(points, key=lambda p: (-p[1], p[0]))
    by_weekday: Dict[str, str] = {}
    for moment, _ in ranked:
        by_weekday.setdefault(WEEKDAYS[moment.weekday()], f"{moment.hour:02d}:00")
    return {"network": net, "timezone": _tzname(),
            "best": [{"day": m.strftime("%Y-%m-%d"), "weekday": WEEKDAYS[m.weekday()], "hour": f"{m.hour:02d}:00",
                      "score": round(v, 1)} for m, v in ranked[:10]],
            "by_weekday": {d: by_weekday[d] for d in WEEKDAYS if d in by_weekday}}


def best_times(network: str, days: int = 7, brand: str = "") -> Dict[str, Any]:
    """The hours the brand's audience is most active on a network over the next days (the company's time)."""
    days = max(1, min(int(days or 7), 7))
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        net, refused = _pick(network, BEST_TIMES)
        if refused:
            return refused
        start = _now().replace(hour=0, minute=0)
        if MODE == "mock":
            rnd = random.Random(_seed(net))
            points = []
            for d in range(days):
                day = start + timedelta(days=d)
                for h in range(7, 24):
                    peak = 40 if h in DEMO_HOURS.get(net, (19,)) else 0
                    points.append((day.replace(hour=h), min(100.0, 30 + peak + rnd.uniform(0, 25) + (6 if day.weekday() >= 4 else 0))))
            return dict(_best(points, net), demo=True, source="Metricool (demo data)")
        end = start + timedelta(days=days - 1)
        data = _call("GET", f"/v2/scheduler/besttimes/{METRICOOL[net]}",
                     {"start": start.strftime("%Y-%m-%dT00:00:00"), "end": end.strftime("%Y-%m-%dT23:59:59"),
                      "timezone": _tzname()})
        # {"data": [{"dayOfWeek": 1..7 (1 = Sunday), "bestTimesByHour": [{"hourOfDay": 0..23, "value": n}]}]}
        hours_of: Dict[int, List[Dict[str, Any]]] = {}
        for row in _rows(data):
            try:
                weekday = (int(row.get("dayOfWeek")) - 2) % 7          # → Python's weekday(): 0 = Monday … 6 = Sunday
            except (TypeError, ValueError):
                continue
            hours_of[weekday] = [h for h in (row.get("bestTimesByHour") or []) if isinstance(h, dict)]
        points = []
        for d in range(days):
            day = start + timedelta(days=d)
            for h in hours_of.get(day.weekday(), []):
                try:
                    hour, value = int(h.get("hourOfDay")), float(h.get("value"))
                except (TypeError, ValueError):
                    continue
                if 0 <= hour <= 23 and value > 0:
                    points.append((day.replace(hour=hour), value))
        if not points:
            return {"error": f"Metricool has no best times for {NAMES[net]} yet (it needs some weeks of the account's posts)"}
        return dict(_best(points, net), as_of=_stamp(), source=SOURCE)
    except MetricoolError as exc:
        return {"error": str(exc)}


def _scheduled_row(p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    when = _local(_first(p, "publicationDate", "dateTime", "date"), _tzname())
    if when is None:
        return None
    providers = [x for x in (p.get("providers") or []) if isinstance(x, dict)]
    if providers and all(str(x.get("status") or "").upper() == "PUBLISHED" for x in providers):
        return None                                      # published already: not a planned post any more
    nets = [OURS.get(str(x.get("network") or "").lower(), str(x.get("network") or "")) for x in providers]
    kind = None
    for key in ("instagramData", "facebookData", "youtubeData"):
        t = str((p.get(key) or {}).get("type") or "").lower()
        if t:
            kind = {"short": "reel", "video": "post"}.get(t, t)
            break
    return {"id": str(_first(p, "id", "uuid") or ""), "uuid": p.get("uuid"), "date": when.strftime("%Y-%m-%d %H:%M"),
            "networks": nets, "kind": kind, "text": _clip(p.get("text"), 200), "media": len(p.get("media") or []),
            "draft": bool(p.get("draft")), "link": _first(p, "plannerUrl", "url")}


OURS = {v: k for k, v in METRICOOL.items()}


def _calendar(days: int) -> List[Dict[str, Any]]:
    start = _now()
    end = start + timedelta(days=days)
    data = _call("GET", "/v2/scheduler/posts", {"start": start.strftime("%Y-%m-%dT%H:%M:%S"),
                                                 "end": end.strftime("%Y-%m-%dT23:59:59"), "timezone": _tzname()})
    rows = [r for r in (_scheduled_row(p) for p in _rows(data)) if r]
    return sorted(rows, key=lambda r: r["date"])


def scheduled_posts(days: int = 14, network: str = "", brand: str = "") -> Dict[str, Any]:
    days = max(1, min(int(days or 14), 60))
    only = _network(network) if network else None
    if network and only is None:
        return {"error": f"unknown network '{network}'"}
    if MODE == "mock":
        end = _now() + timedelta(days=days)
        rows = [{"id": p["id"], "date": p["when"].strftime("%Y-%m-%d %H:%M"), "networks": list(p["networks"]), "kind": p["kind"],
                 "text": _clip(p["text"], 200), "media": p["media"], "draft": p["draft"], "link": None}
                for p in sorted(_plan(), key=lambda p: p["when"]) if p["when"] <= end and (not only or only in p["networks"])]
        return {"days": days, "count": len(rows), "posts": rows, "demo": True, "source": "Metricool (demo data)"}
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        rows = [r for r in _calendar(days) if not only or only in r["networks"]]
        return {"days": days, "timezone": _tzname(), "count": len(rows), "posts": rows, "as_of": _stamp(), "source": SOURCE}
    except MetricoolError as exc:
        return {"error": str(exc)}


# ------------------------------------------------------------------ planner: scheduling (approved first)

def _list(value: Any) -> List[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str) and value.strip().startswith("["):     # a list sent as its JSON text (the subscription)
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            value = parsed
    if isinstance(value, str):
        value = re.split(r"[,\s]+", value)
    return [str(v).strip() for v in value if str(v).strip()]


def _check(nets: List[str], kind: str, text: str, media: List[str], title: str, first_comment: str) -> Optional[str]:
    """Why Metricool would refuse this post, said before anyone is asked to approve it; None when it can go."""
    if kind not in ("post", "reel", "story"):
        return "kind must be post, reel or story"
    if kind == "story" and set(nets) - set(STORIES):
        return f"a story exists only on Instagram and Facebook, not on {_names([n for n in nets if n not in STORIES])}"
    if len(media) > 10:
        return f"{len(media)} media files; at most 10 (a carousel)"
    bad = [u for u in media if not u.startswith("https://")]
    if bad:
        return f"media must be public https:// links (the networks fetch them from there): {bad[0][:80]}"
    images_only = bool(media) and all(IMAGE.search(u) for u in media)
    for n in nets:
        if n in NEEDS_MEDIA and not media:
            return f"{NAMES[n]} needs a picture or a video: give media_urls"
        if n == "youtube" and images_only:
            return "YouTube needs a video, not pictures"
        if n == "youtube" and not title.strip():
            return "YouTube needs the video's title: give title"
    if kind == "reel" and (not media or images_only):
        return "a reel needs a video link (.mp4 or .mov)"
    if kind != "story":
        need = [n for n in nets if n != "instagram" and not (n == "google_business" and media)]
        if need and not text.strip():
            return f"write the post's text: {_names(need)} need it"
    for n in nets:
        limit = TEXT_LIMITS.get(n)
        if limit and kind != "story" and len(text) > limit:
            return f"the text is {len(text)} characters; {NAMES[n]} allows {limit}"
    if "instagram" in nets and len(re.findall(r"#\w+", text)) > 30:
        return "more than 30 hashtags; Instagram allows 30 (3–6 work best)"
    if len(title) > 100:
        return f"the title is {len(title)} characters; YouTube allows 100"
    if len(first_comment) > 2200:
        return "the first comment is longer than 2200 characters"
    return None


def _is_video(media: List[str]) -> bool:
    return any(VIDEO.search(u) for u in media) or (bool(media) and not all(IMAGE.search(u) for u in media))


def _body(nets: List[str], when: datetime, kind: str, text: str, media: List[str], title: str, first_comment: str,
          ai: bool, draft: bool, video: Optional[bool] = None) -> Dict[str, Any]:
    """The post as Metricool's planner takes it (POST /v2/scheduler/posts: ScheduledPost), in the company's time zone."""
    video = _is_video(media) if video is None else video
    story_only = kind == "story"
    body: Dict[str, Any] = {
        "autoPublish": True, "draft": bool(draft), "descendants": [], "firstCommentText": first_comment,
        "hasNotReadNotes": False, "media": media, "mediaAltText": [], "providers": [{"network": METRICOOL[n]} for n in nets],
        "publicationDate": {"dateTime": when.strftime("%Y-%m-%dT%H:%M:00"), "timezone": _tzname()},
        "shortener": False, "smartLinkData": {"ids": []}, "text": "" if story_only else text}
    meta_type = {"post": "POST", "reel": "REEL", "story": "STORY"}[kind]
    for n in nets:
        if n == "instagram":
            body["instagramData"] = {"type": meta_type, "isAiGenerated": bool(ai), **({"showReelOnFeed": True} if kind == "reel" else {})}
        elif n == "facebook":
            body["facebookData"] = {"type": meta_type}
        elif n == "tiktok":
            body["tiktokData"] = {"privacyOption": "PUBLIC_TO_EVERYONE", "isAigc": bool(ai and video)}
        elif n == "youtube":
            body["youtubeData"] = {"title": title.strip(), "type": "short" if kind == "reel" else "video", "privacy": "public",
                                   "madeForKids": False, "isAiGeneratedContent": bool(ai)}
        elif n == "linkedin":
            body["linkedinData"] = {"type": "post", "previewIncluded": True}
        elif n == "x":
            body["twitterData"] = {"tags": []}
        elif n == "threads":
            body["threadsData"] = {}
        elif n == "bluesky":
            body["blueskyData"] = {}
        elif n == "google_business":
            body["gmbData"] = {"type": "photo" if media and not text.strip() else "publication"}
    return body


def _describe(key: str, nets: List[str], when: Optional[datetime], kind: str, text: str, media: List[str], title: str,
              first_comment: str, ai: bool) -> str:
    said = _t("said", text=_clip(text, 400), n=len(text)) if text.strip() and kind != "story" else _t("no_text")
    extra = (_t("media", n=len(media), first=media[0][:120]) if media else _t("no_media"))
    if title.strip() and "youtube" in nets:
        extra += _t("titled", title=_clip(title, 100))
    if first_comment.strip():
        extra += _t("comment", text=_clip(first_comment, 120))
    if ai:
        extra += _t("ai")
    networks = ", ".join(f"{NAMES[n]} ({_connected().get(n) or '?'})" for n in nets)
    return _t(key, what=_t(kind), networks=networks, when=when.strftime("%d.%m.%Y %H:%M") if when else "",
              tz=_tzname(), said=said, extra=extra).strip()


def _normalize(url: str) -> str:
    """Metricool's copy of a public media file (GET /actions/normalize/image/url): its planner publishes from that copy,
    so a link that expires later (a generation's) still works at the scheduled time."""
    data = _call("GET", "/actions/normalize/image/url", {"url": url})
    if isinstance(data, dict):
        data = _first(data, "data", "url", "normalizedUrl")
        if isinstance(data, dict):
            data = _first(data, "url", "normalizedUrl")
    hosted = str(data or "").strip().strip('"')
    if not hosted.startswith("http"):
        raise MetricoolError(f"Metricool could not take the media file {url[:100]}: is it public, and does it still open?")
    return hosted


def _send(nets: List[str], when: datetime, kind: str, text: str, media: List[str], title: str, first_comment: str,
          ai: bool, draft: bool) -> Dict[str, Any]:
    """Schedules the post (demo: in memory). Returns {id, link}."""
    if MODE == "mock":
        pid = f"demo-plan-{len(_plan()) + 1}"
        _demo_plan.append({"id": pid, "when": when, "networks": list(nets), "kind": kind, "text": text, "media": len(media),
                           "draft": bool(draft)})
        return {"id": pid, "link": None}
    hosted = [_normalize(u) for u in media]              # Metricool publishes from its own copy of each file
    data = _call("POST", "/v2/scheduler/posts", body=_body(nets, when, kind, text, hosted, title, first_comment, ai, draft,
                                                           video=_is_video(media)))
    row = data.get("data") if isinstance(data, dict) and isinstance(data.get("data"), dict) else data
    row = row if isinstance(row, dict) else {}
    pid = str(_first(row, "id", "uuid") or "")
    if not pid:
        raise MetricoolError("Metricool did not say the post was scheduled (no id in its answer); look in its planner "
                             "before trying again, so it is not doubled")
    return {"id": pid, "link": _first(row, "plannerUrl", "url")}


def schedule_post(networks: Any, date: str, text: str = "", media_urls: Any = None, kind: str = "post", title: str = "",
                  first_comment: str = "", ai_generated: bool = False, draft: bool = False,
                  dry_run: bool = False, brand: str = "") -> Dict[str, Any]:
    """Schedule one post on one or several of the brand's networks for a day and hour (the company's time). With
    dry_run it only checks the post and says exactly what would be scheduled."""
    kind = str(kind or "post").strip().lower()
    text, title, first_comment = str(text or "").strip(), str(title or ""), str(first_comment or "").strip()
    media = _list(media_urls)
    names = _list(networks)
    if not names:
        return {"error": "say on which networks: e.g. networks=[instagram, facebook] (channels lists them)"}
    nets: List[str] = []
    for name in names:
        n = _network(name)
        if n is None:
            return {"error": f"unknown network '{name}'"}
        if n not in SCHEDULABLE:
            return {"error": f"{NAMES[n]} posts are scheduled in Metricool itself (it needs choices made there, such as a Pinterest board)"}
        if n not in nets:
            nets.append(n)
    when = _when(date)
    if when is None:
        return {"error": "date must be 'YYYY-MM-DD HH:MM' in the company's time, e.g. '2026-11-02 19:00'"}
    now = _now()
    if when <= now:
        return {"error": f"{when:%d.%m.%Y %H:%M} has passed (it is {now:%d.%m.%Y %H:%M} now, {_tzname()}): "
                         "nothing was scheduled; choose a new time"}
    if dry_run and when < now + timedelta(minutes=SOONEST_MIN):
        return {"error": f"choose a time at least {SOONEST_MIN} minutes ahead: a person approves it first"}
    if when > now + timedelta(days=LATEST_DAYS):
        return {"error": f"at most {LATEST_DAYS} days ahead"}
    problem = _check(nets, kind, text, media, title, first_comment)
    if problem:
        return {"error": problem}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        have = _connected()
        missing = [n for n in nets if n not in have]
        if missing:
            return {"error": f"{_names(missing)} not connected to this brand in Metricool; connected: {', '.join(have) or 'none'}"}
        if dry_run:
            return {"ok": True, "preview": _describe("draft" if draft else "schedule", nets, when, kind, text, media, title,
                                                    first_comment, bool(ai_generated))}
        sent = _send(nets, when, kind, text, media, title, first_comment, bool(ai_generated), bool(draft))
    except MetricoolError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": sent["id"], "date": when.strftime("%Y-%m-%d %H:%M"), "networks": nets, "link": sent["link"],
           "message": _t("saved" if draft else "scheduled", networks=_names(nets), when=when.strftime("%d.%m.%Y %H:%M"))}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


def publish_post(kind: str, media_url: str = "", caption: str = "", network: str = "", brand: str = "",
                 media_urls: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Publish now on one network through Metricool: scheduled a couple of minutes ahead, which Metricool needs. A
    carousel is a post with 2–10 pictures and videos (media_urls, in their order)."""
    kind = str(kind or "").strip().lower()
    carousel = kind == "carousel"
    kind = {"photo": "post", "image": "post", "carousel": "post"}.get(kind, kind)
    if kind not in ("post", "reel", "story"):
        return {"error": "kind must be photo, reel, story or carousel"}
    media = [str(u).strip() for u in (media_urls or []) if str(u or "").strip()] if carousel else []
    media = media or ([str(media_url).strip()] if str(media_url or "").strip() else [])
    if carousel and not 2 <= len(media) <= 10:
        return {"error": f"a carousel needs 2–10 pictures or videos in media_urls, in their order (got {len(media)})"}
    if not media or any(not u.startswith("https://") for u in media):
        return {"error": "media_url must be a public https:// link to the image or video"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        net, refused = _pick(network, SCHEDULABLE)
        if refused:
            return refused
        caption = str(caption or "").strip()
        problem = _check([net], kind, caption, media, "", "")
        if problem:
            return {"error": problem}
        if dry_run:
            return {"ok": True, "preview": _describe("publish", [net], None, kind, caption, media, "", "", False)}
        when = _now() + timedelta(minutes=2)
        sent = _send([net], when, kind, caption, media, "", "", False, False)
    except MetricoolError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": sent["id"], "link": sent["link"], "message": _t("published", networks=NAMES[net])}
    if MODE == "mock":
        out.update(demo=True, message=out["message"] + _t("demo"))
    return out


def cancel_post(id: str, dry_run: bool = False, brand: str = "") -> Dict[str, Any]:  # noqa: A002 — the contract's name
    """Remove a scheduled post before it is published (its id from scheduled_posts)."""
    pid = str(id or "").strip()
    if not re.fullmatch(r"[\w\-]{1,80}", pid):
        return {"error": "give the post's id from scheduled_posts"}
    if MODE == "mock":
        post = next((p for p in _plan() if p["id"] == pid), None)
        if post is None:
            return {"error": f"no scheduled post {pid}; scheduled_posts lists them"}
        when, nets, text = post["when"], post["networks"], post["text"]
    else:
        if _missing():
            return _missing()  # type: ignore[return-value]
        try:
            row = next((r for r in _calendar(LATEST_DAYS) if pid in (r["id"], str(r.get("uuid") or ""))), None)
        except MetricoolError as exc:
            return {"error": str(exc)}
        if row is None:
            return {"error": f"no post {pid} is scheduled ahead in Metricool (published already, or removed); scheduled_posts lists them"}
        when, nets, text = _when(row["date"]), row["networks"], row["text"] or ""
    said = _t("said", text=_clip(text, 200), n=len(text)) if text else _t("no_text")
    shown = when.strftime("%d.%m.%Y %H:%M") if when else "?"
    if dry_run:
        return {"ok": True, "preview": _t("cancel", when=shown, networks=_names([n for n in nets if n in NAMES]), said=said)}
    if MODE == "mock":
        _demo_plan[:] = [p for p in _demo_plan if p["id"] != pid]
        return {"ok": True, "id": pid, "demo": True, "message": _t("cancelled", when=shown) + _t("demo")}
    try:
        done = _call("DELETE", f"/v2/scheduler/posts/{row['id']}")
    except MetricoolError as exc:
        return {"error": str(exc)}
    if isinstance(done, dict) and done.get("data") is False:
        return {"error": f"Metricool did not remove post {pid}; look at it in Metricool's planner"}
    return {"ok": True, "id": pid, "message": _t("cancelled", when=shown)}


# ------------------------------------------------------------------ explore

# What an agent may read when the questions above do not reach it (agentco/explore.py): Metricool's read endpoints
# (app.metricool.com/resources/apidocs), GET only, on the company's own user and brand (userId and blogId are added by
# _call, never by the agent). Ads campaigns of Meta, Google and TikTok are here: read-only, for reports.
SPAN = {"from": "YYYY-MM-DDT00:00:00", "to": "YYYY-MM-DDT23:59:59", "timezone": "IANA, default the company's"}
EXPLORE = [
    {"id": "posts", "method": "GET", "path": "/v2/analytics/posts/{network}",
     "about": "a network's published posts with their numbers",
     "choices": {"network": ["instagram", "facebook", "tiktok", "youtube", "linkedin", "twitter", "threads", "bluesky", "pinterest"]},
     "params": dict(SPAN, network="instagram, facebook, tiktok, youtube, linkedin, twitter, threads, bluesky, pinterest")},
    {"id": "reels", "method": "GET", "path": "/v2/analytics/reels/{network}", "about": "Instagram or Facebook reels with their numbers",
     "choices": {"network": ["instagram", "facebook"]}, "params": dict(SPAN, network="instagram, facebook")},
    {"id": "stories", "method": "GET", "path": "/v2/analytics/stories/{network}", "about": "Instagram or Facebook stories with their numbers",
     "choices": {"network": ["instagram", "facebook"]}, "params": dict(SPAN, network="instagram, facebook")},
    {"id": "timeline", "method": "GET", "path": "/v2/analytics/timelines",
     "about": "one metric of an account day by day (followers, reach, impressions, profile views…)",
     "params": {"from": "YYYY-MM-DDT00:00:00+05:00 (with the offset)", "to": "YYYY-MM-DDT23:59:59+05:00", "timezone": "IANA",
                "network": "instagram, facebook, tiktok…", "metric": "followers, reach, impressions, …",
                "subject": "account | posts | reels | stories (Instagram needs it)"}},
    {"id": "audience", "method": "GET", "path": "/v2/analytics/distribution",
     "about": "a metric broken down (followers by age, gender, country or city; reach by source…)",
     "params": dict(SPAN, network="instagram, facebook, tiktok…", metric="e.g. age, gender, country, city",
                    subject="account")},
    {"id": "competitors", "method": "GET", "path": "/v2/analytics/competitors/{network}",
     "about": "the competitors added in Metricool, with their numbers", "choices": {"network": ["instagram", "facebook", "youtube", "twitter", "twitch", "bluesky"]},
     "params": dict(SPAN, network="instagram, facebook, youtube, twitter, twitch, bluesky", limit="≤ 50")},
    {"id": "competitor_posts", "method": "GET", "path": "/v2/analytics/competitors/{network}/posts",
     "about": "the competitors' recent posts", "choices": {"network": ["instagram", "facebook", "youtube", "twitter", "twitch", "bluesky"]},
     "params": dict(SPAN, network="instagram, facebook, youtube, twitter, twitch, bluesky", limit="≤ 50")},
    {"id": "ads_campaigns", "method": "GET", "path": "/v2/analytics/campaigns/{platform}",
     "about": "ad campaigns with spend, impressions, clicks and results (read only)",
     "choices": {"platform": ["facebookads", "googleads", "tiktokads"]},
     "params": dict(SPAN, platform="facebookads (Meta), googleads, tiktokads")},
    {"id": "scheduled", "method": "GET", "path": "/v2/scheduler/posts", "about": "the posts scheduled ahead, every field",
     "params": {"start": "YYYY-MM-DDTHH:MM:SS", "end": "YYYY-MM-DDTHH:MM:SS", "timezone": "IANA", "extendedRange": "true|false"}},
    {"id": "brands", "method": "GET", "path": "/v2/settings/brands", "about": "the account's brands and their connected networks"},
]
REFUSED = re.compile(r"token|auth|password|secret|userid|blogid", re.I)


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    for name, value in params.items():
        if REFUSED.search(str(name)) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,40}", str(name)):
            raise MetricoolError(f"'{name}' cannot be used here: explore reads only this brand's own data")
    query = dict(params)
    query.setdefault("timezone", _tzname())
    if path == "/v2/settings/brands":
        query["blogId"] = None
        blog = str(os.environ.get("METRICOOL_BLOG_ID", ""))
        return [b for b in _rows(_call(method, path, query)) if str(_first(b, "id", "blogId")) == blog]
    return _call(method, path, query)


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only (agentco/explore.py), on the company's own brand."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("Metricool", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except MetricoolError as exc:
        return {"error": str(exc)}


TOOLS = {"account_stats": account_stats, "post_stats": post_stats, "comments": comments, "competitor_posts": competitor_posts,
         "publish_post": publish_post, "channels": channels, "best_times": best_times, "scheduled_posts": scheduled_posts,
         "schedule_post": schedule_post, "cancel_post": cancel_post, "explore": explore}
