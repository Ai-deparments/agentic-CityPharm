"""Instagram planner: the `planner` contract (marketplace/capabilities/planner.yaml) for each brand's own Instagram
account, answered from the instagram-planner package's queue in the company's database, and the upload that publishes
a queued video at its time (publish_file, called by the package's worker, never by an agent).

IG_PLANNER_MODE=mock   the contract's demo answers, marked "demo": true; nothing is queued or sent.
IG_PLANNER_MODE=real   the package's queue (bind: the engine hands this connector the company's database and folder),
                       META_BRANDS for each brand's account, Meta's Graph API only for best_times and the upload.

A post is a video: a media code the content bot gave (V-0412, a file in the company's media inbox) or a public https
link to an .mp4/.mov. Photos and carousels are not planned here (docs/superpowers/specs/2026-11-06-…-design.md).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("IG_PLANNER_MODE", "mock")
SETTINGS = json.loads(os.environ.get("IG_PLANNER_CONFIG") or "{}")
PACKAGE = Path(__file__).resolve().parents[2]
QUEUE = None                     # the package's queue, once the engine binds this connector
INBOX = None                     # the company's media inbox
VIDEO_LINK = re.compile(r"^https://\S+\.(mp4|mov|m4v)(\?\S*)?$", re.I)
CODE = re.compile(r"^V-\d{4,}$")


def _module(name: str):
    spec = importlib.util.spec_from_file_location(f"agentco_pkg_instagram_planner_{name}", PACKAGE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database and folder."""
    global QUEUE, INBOX
    from agentco import companydata
    QUEUE = _module("queue").Queue(store)
    folder = Path(company_dir or os.environ.get("COMPANY_DIR") or ".")
    INBOX = _module("inbox").Inbox(companydata.home(folder))


# ------------------------------------------------------------------ brands and time

def _tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo(os.environ.get("COMPANY_TIMEZONE") or "Asia/Tashkent")


def _now() -> datetime:
    return datetime.now(_tz())


def _plain(text: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _brands() -> Dict[str, Dict[str, str]]:
    try:
        data = json.loads(os.environ.get("META_BRANDS", "").strip() or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k).strip().lower(): {str(kk): str(vv) for kk, vv in (v or {}).items() if vv not in (None, "")}
            for k, v in data.items() if isinstance(v, dict)}


def _names() -> str:
    return ", ".join(b.get("name") or k for k, b in _brands().items())


def _pick(brand: Any) -> Tuple[Optional[str], Optional[Dict[str, str]], Optional[str]]:
    """(key, settings, None), or (None, None, why): a brand by key, name or @username; never guessed among several."""
    brands = _brands()
    if not brands:
        return None, None, "no brands are set (META_BRANDS in the company's .env)"
    want = _plain(brand)
    if not want:
        if len(brands) == 1:
            key = next(iter(brands))
            return key, brands[key], None
        return None, None, f"which brand? say one of: {_names()}"
    for key, b in brands.items():
        if want in {_plain(key), _plain(b.get("name")), _plain(b.get("instagram"))}:
            return key, b, None
    return None, None, f"there is no brand «{brand}»: the brands are {_names()}"


def _when(text: Any) -> Tuple[Optional[datetime], Optional[str]]:
    try:
        when = datetime.strptime(str(text or "").strip(), "%Y-%m-%d %H:%M").replace(tzinfo=_tz())
    except ValueError:
        return None, "date must be YYYY-MM-DD HH:MM on the company's clock"
    if when <= _now():
        return None, f"{when:%Y-%m-%d %H:%M} has passed: give a time in the future"
    return when, None


def _account(b: Dict[str, str], key: str) -> str:
    return "@" + (b.get("instagram") or key).lstrip("@")


def _demo(tool: str) -> Dict[str, Any]:
    return dict(contracts.demo("planner", tool), demo=True)


def _unbound() -> Dict[str, Any]:
    return {"error": "The planner's queue is in the running company's database: ask an agent of the company "
                     "(this check runs outside it)", "unavailable": True}


# ------------------------------------------------------------------ the contract

def channels(brand: str = "") -> Dict[str, Any]:
    if MODE == "mock":
        return _demo("channels")
    brands = _brands()
    if brand:
        key, b, why = _pick(brand)
        if why:
            return {"error": why}
        brands = {key: b}
    return {"brand": ", ".join(b.get("name") or k for k, b in brands.items()) or "-",
            "timezone": str(_tz()), "channels": [{"network": "instagram", "account": _account(b, k)} for k, b in brands.items()],
            "source": "Instagram planner (the company's queue)"}


def best_times(network: str, days: int = 7, brand: str = "") -> Dict[str, Any]:
    """When the brand's followers are online, by hour (Meta's online_followers insight), turned into the company's
    hours and ranked; the next `days` days at those hours."""
    if MODE == "mock":
        return _demo("best_times")
    if str(network or "instagram").lower() != "instagram":
        return {"error": "the Instagram planner plans Instagram only"}
    key, b, why = _pick(brand)
    if why:
        return {"error": why}
    import httpx
    token = os.environ.get(b.get("ig_token") or "") or os.environ.get("META_SYSTEM_USER_TOKEN", "")
    host = "graph.instagram.com" if token.startswith("IG") else "graph.facebook.com"
    version = os.environ.get("META_API_VERSION", "v25.0")
    try:
        r = httpx.get(f"https://{host}/{version}/{b.get('ig_user_id') or 'me'}/insights", timeout=30,
                      params={"metric": "online_followers", "period": "lifetime", "access_token": token})
        data = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {"error": f"Meta could not be reached ({type(exc).__name__})"}
    if "error" in data:
        return {"error": "Meta: " + str((data["error"] or {}).get("message", ""))[:200]}
    values = ((data.get("data") or [{}])[0].get("values") or [{}])
    by_hour = {}
    for v in values:                                    # {"0": n, …, "23": n} in Meta's Pacific time
        for hour, count in (v.get("value") or {}).items():
            by_hour[int(hour)] = by_hour.get(int(hour), 0) + int(count or 0)
    if not by_hour:
        return {"error": "Meta gave no follower hours for this account yet"}
    from zoneinfo import ZoneInfo
    pacific, tz, top = ZoneInfo("America/Los_Angeles"), _tz(), max(by_hour.values()) or 1
    now = _now()
    today = now.date()
    local: Dict[int, int] = {}                          # the company's hour → followers online (Meta counts lifetime)
    for hour, count in by_hour.items():
        at = datetime(today.year, today.month, today.day, hour, tzinfo=pacific).astimezone(tz)
        local[at.hour] = max(local.get(at.hour, 0), count)
    ranked = sorted(local.items(), key=lambda kv: -kv[1])[:5]
    slots = []
    for offset in range(max(1, min(int(days or 7), 7))):
        day = today + timedelta(days=offset)
        for hour, count in ranked:
            at = datetime(day.year, day.month, day.day, hour, tzinfo=tz)
            if at > now:                                # an hour of today that has passed is never offered
                slots.append((-count, at))
    slots.sort()
    best, seen = [], {}                                 # the same every day: each hour at most twice, so several show
    for count, at in slots:
        if seen.get(at.hour, 0) < 2:
            seen[at.hour] = seen.get(at.hour, 0) + 1
            best.append({"day": at.strftime("%Y-%m-%d"), "weekday": at.strftime("%A"), "hour": at.strftime("%H:00"),
                         "score": round(100 * -count / top, 1)})
    return {"network": "instagram", "timezone": str(tz), "best": best[:10], "brand": b.get("name") or key}


def scheduled_posts(days: int = 14, network: str = "", brand: str = "") -> Dict[str, Any]:
    if MODE == "mock":
        return _demo("scheduled_posts")
    if network and str(network).lower() != "instagram":
        return {"days": days, "count": 0, "posts": []}
    if QUEUE is None:
        return _unbound()
    key = None
    if brand:
        key, _, why = _pick(brand)
        if why:
            return {"error": why}
    days = max(1, min(int(days or 14), 60))
    rows = [(r, "scheduled") for r in QUEUE.upcoming(_now(), days, key)]
    rows += [(r, "published") for r in QUEUE.published_lately(_now(), 24, key)]   # with their link: an ad is made of it
    posts = [{"id": str(r["id"]), "date": r["publish_at"].astimezone(_tz()).strftime("%Y-%m-%d %H:%M"),
              "networks": ["instagram"], "kind": r["kind"], "text": r["caption"] or None, "media": 1, "draft": False,
              "link": (r.get("link") or None) if status == "published" else None, "status": status,
              "brand": r["brand"]} for r, status in rows]
    return {"days": days, "count": len(posts), "posts": posts}


VIDEO_FILE = (".mp4", ".mov", ".m4v")


def _as_list(value: Any) -> List[Any]:
    """A list, one value, or a list that arrived as its JSON text ('["instagram"]': a tool call through the
    subscription; 2026-11-14 the planner refused «["instagram"]» as a network and the targetologist was left silent)."""
    if value is None or value == "":
        return []
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            return parsed
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _company_video(name: Any) -> Optional[Path]:
    """A video sent in a chat (kept in the company's videos/ folder, or the video studio's video/inbox/), finished by the
    studio (video/out/) or put in ads/ or media/, by its file name; nothing outside those folders (the same folders the
    targetologist's ads and social:publish_post read)."""
    base = Path(os.environ.get("COMPANY_DIR") or ".").resolve()
    clean = Path(str(name or "").strip()).name
    if not clean:
        return None
    for folder in ("videos", "video/inbox", "video/out", "ads", "media"):
        path = (base / folder / clean).resolve()
        if path.parent == (base / folder).resolve() and path.is_file() and path.suffix.lower() in VIDEO_FILE:
            return path
    return None


def schedule_post(networks: Any, date: str, text: str = "", media_urls: Any = None, kind: str = "post", title: str = "",
                  first_comment: str = "", ai_generated: bool = False, draft: bool = False, dry_run: bool = False,
                  brand: str = "") -> Dict[str, Any]:
    """Queue one video for a brand's account at a day and hour; with dry_run only check it and say what it would do."""
    nets = [str(n).strip().lower() for n in _as_list(networks) if str(n or "").strip()]
    if nets != ["instagram"]:
        return {"error": "the Instagram planner publishes on Instagram only: networks must be [instagram]"}
    kind = str(kind or "post").lower()
    if kind not in ("post", "reel", "story"):
        return {"error": "kind is post, reel or story (a post here is a video: it goes out as a reel)"}
    if draft:
        return {"error": "drafts are not kept here: schedule the post, or cancel it later"}
    key, b, why = _pick(brand)
    if why:
        return {"error": why}
    when, why = _when(date)
    if why:
        return {"error": why}
    media = [str(m).strip() for m in _as_list(media_urls)
             if str(m or "").strip()]
    if len(media) != 1:
        return {"error": "one video: a code from the content bot (V-0412), a video sent in the chat (its file name) or "
                         "one https link to an .mp4/.mov"}
    item = media[0]
    if CODE.match(item):
        if MODE != "mock" and (INBOX is None or INBOX.find(item) is None):
            return {"error": f"there is no {item} in the media inbox: send the video to the content bot again"}
    elif _company_video(item) is not None:              # a video sent in the chat: posted from the company's folder
        item = f"file:{_company_video(item).name}"
    elif not VIDEO_LINK.match(item):
        return {"error": "only videos are planned here: a code from the content bot (V-0412), a video sent in the chat "
                         "(its file name, e.g. 20261114-101500-a1b2c3-video.mp4) or an https link to an .mp4/.mov"}
    shown = "story" if kind == "story" else "reel"
    caption = str(text or "").strip()
    if shown == "story" and caption:
        caption = ""                                     # Instagram shows no caption on a story
    if len(caption) > 2200:
        return {"error": f"the caption is {len(caption)} characters; Instagram allows 2200"}
    stamp = when.strftime("%Y-%m-%d %H:%M")
    preview = (f"Instagram {_account(b, key)} ({b.get('name') or key}) · {shown} · {stamp} · {item}"
               + (f" · «{caption[:300]}»" if caption else ""))
    if dry_run:
        return dict({"ok": True, "preview": preview}, **({"demo": True} if MODE == "mock" else {}))
    if MODE == "mock":
        return _demo("schedule_post")
    if QUEUE is None:
        return _unbound()
    try:
        from agentco.runtime import acting
        call = acting.current() or {}
    except ImportError:
        call = {}
    pid = QUEUE.add(key, shown, item, caption, when, agent=call.get("agent"), approval_id=call.get("approval"))
    return {"ok": True, "id": str(pid), "date": stamp, "networks": ["instagram"], "link": None}


def cancel_post(id: str, dry_run: bool = False, brand: str = "") -> Dict[str, Any]:  # noqa: A002 — the contract's name
    if MODE == "mock":
        return {"ok": True, "preview": f"cancel {id} (demo)", "demo": True} if dry_run else _demo("cancel_post")
    if QUEUE is None:
        return _unbound()
    row = QUEUE.get(id)
    if not row or row["status"] != "scheduled":
        return {"error": f"no scheduled post {id}: scheduled_posts lists them"}
    stamp = row["publish_at"].astimezone(_tz()).strftime("%Y-%m-%d %H:%M")
    if dry_run:
        return {"ok": True, "preview": f"cancel {row['kind']} {row['media']} on {row['brand']} at {stamp}"}
    if not QUEUE.cancel(row["id"]):
        return {"error": f"post {id} is no longer waiting"}
    return {"ok": True, "id": str(row["id"])}


# ------------------------------------------------------------------ the upload (the package's worker, never an agent)

LIMITS = {"story": (60, 100), "reel": (900, 300)}       # (seconds, MB): Meta's limits for a video story and a reel
_sleep = time.sleep


def _duration(path: Path) -> Optional[float]:
    """The video's length in seconds (ffprobe), or None when it cannot be told (Meta decides then)."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _meta_error(answer: Any, token: str) -> Optional[Dict[str, Any]]:
    """Meta's refusal as {error, code}, never with the token in it; None when it is not one."""
    if not isinstance(answer, dict) or "error" not in answer:
        return None
    message = str((answer.get("error") or {}).get("message") or answer.get("error"))[:300]
    if token:
        message = message.replace(token, "***")
    if "instagram_content_publish" in message or (answer.get("error") or {}).get("code") in (10, 200):
        return {"error": "Meta refused: the Facebook token has no instagram_content_publish — Meta grants it through "
                         f"App Review of the company's app ({message})", "code": "needs_review"}
    return {"error": f"Meta: {message}", "code": "meta"}


def publish_file(brand: str, kind: str, path: Path, caption: str = "") -> Dict[str, Any]:
    """Upload one video from the company's server to the brand's Instagram account and publish it now: Meta's
    resumable upload (graph.facebook.com, then rupload.facebook.com), which takes a file, not a link. Facebook token
    only (META_SYSTEM_USER_TOKEN with instagram_content_publish)."""
    import httpx
    kind = "story" if str(kind) == "story" else "reel"
    key, b, why = _pick(brand)
    if why:
        return {"error": why, "code": "brand"}
    path = Path(path)
    if MODE == "mock":
        return {"ok": True, "id": "demo-media-1", "link": "https://www.instagram.com/p/DEMO001/", "demo": True}
    own = os.environ.get(b.get("ig_token") or "", "")     # the brand's own Facebook token (a system user of its
    token = own if own.startswith("EAA") else os.environ.get("META_SYSTEM_USER_TOKEN", "")   # Business Manager)
    if not token or not token.startswith("EAA"):
        return {"error": "a file is uploaded only with a Facebook token (META_SYSTEM_USER_TOKEN, EAA…) holding "
                         "instagram_content_publish, which Meta grants through App Review", "code": "needs_review"}
    seconds_max, mb_max = LIMITS[kind]
    size = path.stat().st_size
    if size > mb_max * 1024 * 1024:
        return {"error": f"the video is {size / 1048576:.1f} MB; a {kind} may be at most {mb_max} MB", "code": "too_big"}
    seconds = _duration(path)
    if seconds is not None and seconds > seconds_max:
        return {"error": f"the video is {seconds:.0f} s; a {kind} may be at most {seconds_max} s", "code": "too_long"}
    version = os.environ.get("META_API_VERSION", "v25.0")
    graph, ig = f"https://graph.facebook.com/{version}", b.get("ig_user_id", "")
    params: Dict[str, Any] = {"media_type": "STORIES" if kind == "story" else "REELS", "upload_type": "resumable",
                              "access_token": token}
    if kind == "reel":
        params["share_to_feed"] = "true"
        if caption:
            params["caption"] = caption
    try:
        made = httpx.post(f"{graph}/{ig}/media", params=params, timeout=60).json()
        refused = _meta_error(made, token)
        if refused:
            return refused
        container = str(made["id"])
        uri = made.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{version}/{container}"
        sent = httpx.post(uri, headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)},
                          content=path.read_bytes(), timeout=600).json()
        refused = _meta_error(sent, token)
        if refused:
            return refused
        status = ""
        for _ in range(120):                              # up to 10 minutes while Meta processes the video
            status = str(httpx.get(f"{graph}/{container}", params={"fields": "status_code", "access_token": token},
                                   timeout=30).json().get("status_code") or "")
            if status in ("FINISHED", "ERROR", "EXPIRED"):
                break
            _sleep(5)
        if status != "FINISHED":
            return {"error": f"Meta did not finish processing the video ({status or 'no answer'}); nothing was published",
                    "code": "meta"}
        done = httpx.post(f"{graph}/{ig}/media_publish", params={"creation_id": container, "access_token": token},
                          timeout=60).json()
        refused = _meta_error(done, token)
        if refused:
            return refused
        media_id = str(done["id"])
        link = httpx.get(f"{graph}/{media_id}", params={"fields": "permalink", "access_token": token},
                         timeout=30).json().get("permalink") or ""
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return {"error": f"Meta could not be reached or answered oddly ({type(exc).__name__})", "code": "meta"}
    return {"ok": True, "id": media_id, "link": link}


TOOLS = {"channels": channels, "best_times": best_times, "scheduled_posts": scheduled_posts,
         "schedule_post": schedule_post, "cancel_post": cancel_post}
