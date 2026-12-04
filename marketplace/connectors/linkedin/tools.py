"""LinkedIn (linkedin.com): the connected person's own profile, through LinkedIn's official API
(https://learn.microsoft.com/en-us/linkedin/).

LINKEDIN_MODE=mock   a demo profile with one post. Every answer says "demo": true; what is published in the demo is kept
                     in memory until the company restarts.
LINKEDIN_MODE=real   the API as the profile's owner: LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET (the app's, linkedin.com/
                     developers → Auth) and LINKEDIN_ACCESS_TOKEN (made once by the profile's owner with the scopes openid,
                     profile, email and w_member_social: docs/linkedin.md).

The capability `professional_network`: whose profile it is and what was published through here (reads); a post, a poll, a
post shared again, the text of a post changed, a post deleted, a comment written, changed or deleted, a reaction put or
taken off (writes). Every write checks itself with dry_run and the engine has a person approve the exact change first. A
file comes from the company's own folder (sent in a chat, or a finished studio video) or a public https link. The token and
the secret never appear in an answer or an error, and go to LinkedIn's own hosts only.

What the two products every app may have give (Share on LinkedIn: w_member_social; Sign In with OpenID Connect), read on
LinkedIn's pages and checked with a real token on 2026-12-01:
- /rest/posts (with the header Linkedin-Version) creates, changes the text of and deletes the person's own posts;
  /rest/images, /rest/videos and /rest/documents take the files and say when they are ready.
- comments and reactions: /rest answers 403 (it wants w_member_social_feed, for approved apps); the older
  /v2/socialActions and /v2/reactions take them with w_member_social.
- nothing is read: posts, statistics, comments and likes answer 403 (r_member_social is for approved apps), organizations
  too. So what is published here is written down (data/linkedin/posts.json): only that can be listed, changed, deleted.
- the token lives 60 days and is not renewed by itself (refresh tokens are for approved partners).
- at most 150 requests a day for one person. A version of the API is kept at least a year.
"""

from __future__ import annotations

import io
import ipaddress
import json
import os
import re
import socket
import subprocess
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, unquote, urljoin, urlsplit

MODE = os.environ.get("LINKEDIN_MODE", "mock")
VERSION = "202611"                           # Linkedin-Version: kept at least a year (learn.microsoft.com …/versioning)
REST = "https://api.linkedin.com/rest"
V2 = "https://api.linkedin.com/v2"
INTROSPECT = "https://www.linkedin.com/oauth/v2/introspectToken"
KEYS = ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET", "LINKEDIN_ACCESS_TOKEN")
POST_SCOPE, PROFILE_SCOPES = "w_member_social", {"openid", "profile"}
FOLDERS = ("video/inbox", "videos", "video/out", "ads", "media")     # where a file to publish may be, in the company's folder
IMAGES = (".jpg", ".jpeg", ".png", ".gif", ".webp")
VIDEOS = (".mp4", ".mov", ".m4v")            # LinkedIn takes MP4; the others are named so the refusal says what to do
DOCUMENTS = (".pdf", ".doc", ".docx", ".ppt", ".pptx")
TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp", "video/mp4": ".mp4",
         "video/quicktime": ".mov", "application/pdf": ".pdf", "application/msword": ".doc", "application/vnd.ms-powerpoint": ".ppt",
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
         "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx"}
MB = 1024 * 1024
IMAGE_MB, VIDEO_MB, DOCUMENT_MB = 25, 500, 100
PIXELS = 36_152_320                          # a picture has fewer than this
VIDEO_SECONDS = (3, 1800)
VIDEO_MIN_BYTES = 75 * 1024
TEXT_MAX, COMMENT_MAX, TITLE_MAX, CARD_MAX, ALT_MAX = 3000, 1250, 200, 250, 1000
QUESTION_MAX, OPTION_MAX = 140, 30
DAYS = {1: "ONE_DAY", 3: "THREE_DAYS", 7: "SEVEN_DAYS", 14: "FOURTEEN_DAYS"}
REACTIONS = {"like": "LIKE", "celebrate": "PRAISE", "love": "EMPATHY", "insightful": "INTEREST", "support": "APPRECIATION",
             "funny": "ENTERTAINMENT"}
VISIBILITY = {"public": "PUBLIC", "connections": "CONNECTIONS"}
JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
KEPT = 300                                   # posts, comments and reactions remembered
WARN_DAYS = 10                               # from here on everyone is told that the token is ending
TIMEOUT = 60

WORDS = {                                    # what a person reads (the approval preview, the result), in their language
    "public": {"en": "Public (everyone)", "uz": "Public (hamma ko'radi)", "ru": "Открыто (все)"},
    "connections": {"en": "Connections only", "uz": "Faqat kontaktlar (connections)", "ru": "Только контакты"},
    "publish": {"en": "Post on LinkedIn — the profile «{who}». Visibility: {visibility}. {what}{no_reshare}",
                "uz": "LinkedIn'ga post — «{who}» profili. Ko'rinishi: {visibility}. {what}{no_reshare}",
                "ru": "Пост в LinkedIn — профиль «{who}». Доступ: {visibility}. {what}{no_reshare}"},
    "only_text": {"en": "Text only. ", "uz": "Faqat matn. ", "ru": "Только текст. "},
    "link": {"en": "Link: «{title}» {url}{line}. ", "uz": "Havola: «{title}» {url}{line}. ", "ru": "Ссылка: «{title}» {url}{line}. "},
    "pictures": {"en": "Pictures ({n}): {files}. ", "uz": "Rasmlar ({n}): {files}. ", "ru": "Изображения ({n}): {files}. "},
    "alt": {"en": "What the pictures show (alt): «{alt}». ", "uz": "Rasmlarda nima borligi (alt): «{alt}». ", "ru": "Описание изображений (alt): «{alt}». "},
    "video": {"en": "Video{title}: {files}. ", "uz": "Video{title}: {files}. ", "ru": "Видео{title}: {files}. "},
    "document": {"en": "Document «{title}»: {files}. ", "uz": "Hujjat «{title}»: {files}. ", "ru": "Документ «{title}»: {files}. "},
    "no_reshare": {"en": "Nobody can share it again. ", "uz": "Uni hech kim qayta ulasha olmaydi. ", "ru": "Делиться им нельзя. "},
    "poll": {"en": "Poll on LinkedIn — the profile «{who}». Visibility: {visibility}. For {days} day(s). Question: «{question}». Options: {options}.",
             "uz": "LinkedIn'ga so'rovnoma — «{who}» profili. Ko'rinishi: {visibility}. Muddati: {days} kun. Savol: «{question}». Variantlar: {options}.",
             "ru": "Опрос в LinkedIn — профиль «{who}». Доступ: {visibility}. Дней: {days}. Вопрос: «{question}». Варианты: {options}."},
    "reshare": {"en": "Share a post again on LinkedIn — the profile «{who}». Visibility: {visibility}. The post: {post}",
                "uz": "LinkedIn'da postni qayta ulashish — «{who}» profili. Ko'rinishi: {visibility}. Post: {post}",
                "ru": "Поделиться постом в LinkedIn — профиль «{who}». Доступ: {visibility}. Пост: {post}"},
    "edit": {"en": "Change the text of the LinkedIn post {link}\n\nNow: «{before}»\n\nNew text:",
             "uz": "LinkedIn postining matnini o'zgartirish: {link}\n\nHozir: «{before}»\n\nYangi matn:",
             "ru": "Изменить текст поста в LinkedIn: {link}\n\nСейчас: «{before}»\n\nНовый текст:"},
    "delete": {"en": "DELETE for good the LinkedIn post of {date}: «{text}» ({link}). LinkedIn cannot bring it back.",
               "uz": "LinkedIn'dan {date} dagi postni BUTUNLAY O'CHIRISH: «{text}» ({link}). LinkedIn uni qaytara olmaydi.",
               "ru": "УДАЛИТЬ навсегда пост в LinkedIn от {date}: «{text}» ({link}). LinkedIn не сможет его вернуть."},
    "comment": {"en": "Comment on LinkedIn as «{who}» under {post}:", "uz": "LinkedIn'da «{who}» nomidan izoh, post ostiga: {post}:",
                "ru": "Комментарий в LinkedIn от «{who}» под постом {post}:"},
    "edit_comment": {"en": "Change the comment under {post}\n\nNow: «{before}»\n\nNew words:", "uz": "Izohni o'zgartirish, post: {post}\n\nHozir: «{before}»\n\nYangi so'zlar:",
                     "ru": "Изменить комментарий под {post}\n\nСейчас: «{before}»\n\nНовый текст:"},
    "delete_comment": {"en": "Delete the comment «{text}» under {post}", "uz": "Izohni o'chirish: «{text}», post: {post}",
                       "ru": "Удалить комментарий «{text}» под {post}"},
    "react": {"en": "Reaction «{reaction}» as «{who}» on {post}", "uz": "«{who}» nomidan «{reaction}» reaksiyasi, post: {post}",
              "ru": "Реакция «{reaction}» от «{who}» на {post}"},
    "unreact": {"en": "Take the reaction «{reaction}» off {post}", "uz": "«{reaction}» reaksiyasini olib tashlash, post: {post}",
                "ru": "Убрать реакцию «{reaction}» с {post}"},
    "published": {"en": "Published on LinkedIn: {link}", "uz": "LinkedIn'ga joylandi: {link}", "ru": "Опубликовано в LinkedIn: {link}"},
    "first_comment": {"en": "First comment: «{text}»", "uz": "Birinchi izoh: «{text}»", "ru": "Первый комментарий: «{text}»"},
    "comment_too": {"en": " The first comment is under it.", "uz": " Birinchi izoh ham yozildi.", "ru": " Первый комментарий тоже опубликован."},
    "comment_failed": {"en": " The post is up, but its first comment was not written: {why}", "uz": " Post chiqdi, lekin birinchi izoh yozilmadi: {why}",
                       "ru": " Пост вышел, но первый комментарий не опубликован: {why}"},
    "reshared": {"en": "Shared again on LinkedIn: {link}", "uz": "LinkedIn'da qayta ulashildi: {link}", "ru": "Опубликовано в LinkedIn: {link}"},
    "edited": {"en": "The post's text was changed: {link}", "uz": "Post matni o'zgartirildi: {link}", "ru": "Текст поста изменён: {link}"},
    "deleted": {"en": "Deleted from LinkedIn: «{text}»", "uz": "LinkedIn'dan o'chirildi: «{text}»", "ru": "Удалено из LinkedIn: «{text}»"},
    "commented": {"en": "Comment written: {link}", "uz": "Izoh yozildi: {link}", "ru": "Комментарий опубликован: {link}"},
    "comment_edited": {"en": "The comment was changed: {link}", "uz": "Izoh o'zgartirildi: {link}", "ru": "Комментарий изменён: {link}"},
    "comment_deleted": {"en": "The comment was deleted: «{text}»", "uz": "Izoh o'chirildi: «{text}»", "ru": "Комментарий удалён: «{text}»"},
    "reacted": {"en": "Reaction «{reaction}» put: {link}", "uz": "«{reaction}» reaksiyasi qo'yildi: {link}", "ru": "Реакция «{reaction}» поставлена: {link}"},
    "unreacted": {"en": "The reaction was taken off: {link}", "uz": "Reaksiya olib tashlandi: {link}", "ru": "Реакция убрана: {link}"},
    "ending": {"en": " The LinkedIn token ends on {day}: a new one is needed (Connections → LinkedIn).",
               "uz": " LinkedIn token'i {day} da tugaydi: yangisi kerak (Ulanishlar → LinkedIn).",
               "ru": " Токен LinkedIn заканчивается {day}: нужен новый (Подключения → LinkedIn)."},
    "demo": {"en": " (demo)", "uz": " (sinov)", "ru": " (демо)"},
}

CAN = ["publish text, links, 1-20 pictures, an MP4 video or a document from the person's own profile, now",
       "polls", "share a post again (one published here, or by a share/ugcPost link)",
       "change the text of, or delete, a post published here", "comment under a post, change or delete that comment",
       "put a reaction on a post and take it off"]
CANNOT = ["read posts, their statistics (views, likes), comments, messages, followers or other people's profiles",
          "publish from a company page (LinkedIn gives that to an app it approved: Community Management API)",
          "publish at a set time (LinkedIn's API has none)", "change or delete a post that was not published through here"]


class LinkedInError(Exception):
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


def _demo_mark() -> str:
    return _t("demo") if MODE == "mock" else ""


def _clip(text: Any, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()


def _now() -> str:
    from agentco.runtime.clock import company_now
    return company_now().strftime("%Y-%m-%d %H:%M")


def _day(epoch: Any) -> Optional[str]:
    """An epoch second on the company's clock."""
    from datetime import datetime, timezone
    from agentco.runtime.clock import local
    try:
        moment = datetime.fromtimestamp(int(epoch), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return local(moment, os.environ.get("COMPANY_TIMEZONE") or "Asia/Tashkent").strftime("%Y-%m-%d")


def _hide(text: str) -> str:
    for secret in (os.environ.get(k, "") for k in KEYS):
        if secret:
            text = text.replace(secret, "…")
    return re.sub(r"urn:li:person:[\w-]+", "urn:li:person:…", text)


def _missing() -> Optional[Dict[str, Any]]:
    need = [k for k in KEYS if not os.environ.get(k)]
    return {"error": f"LinkedIn is not connected yet: {', '.join(need)} missing (Connections → LinkedIn, docs/linkedin.md)",
            "needs": need} if need else None


def _link(urn: str) -> str:
    return f"https://www.linkedin.com/feed/update/{urn}/"


def _visibility(value: Any) -> Optional[str]:
    v = str(value or "").strip().lower()
    v = {"ochiq": "public", "hammaga": "public", "hamma": "public", "anyone": "public", "everyone": "public", "kontaktlar": "connections",
         "connection": "connections", "faqat kontaktlar": "connections"}.get(v, v)
    return v if v in VISIBILITY else None


ASK_WHO = "ask the person who may see it: public (everyone) or connections (only the profile's connections)"
TEXT_FROM = ("theirs", "agreed", "left_to_me")
ASK_FIRST = ("ask the person first, in one short message, what they have not said yet: who may see it (public or connections), the post's "
             "text (theirs, or your draft written out for them to agree to), a video's or a document's title, and whether a first comment "
             "goes under it. Then call again with text_from: theirs (their own words), agreed (your draft they agreed to) or left_to_me "
             "(they themself told you to write and post it)")

RESERVED = re.compile(r"([\\|{}@\[\]()<>#*_~])")
HASHTAG = re.compile(r"(?<![\w&#/=?.-])#(\w*[^\W\d_]\w*)")


def little(text: str) -> str:
    """Plain text as LinkedIn's little text format: its signs escaped, so a person's words come out as they wrote them
    (an unescaped sign cuts a post off), and #words made hashtags."""
    out, at = [], 0
    for m in HASHTAG.finditer(text):
        out.append(RESERVED.sub(r"\\\1", text[at:m.start()]))
        out.append("{hashtag|\\#|" + RESERVED.sub(r"\\\1", m.group(1)) + "}")
        at = m.end()
    out.append(RESERVED.sub(r"\\\1", text[at:]))
    return "".join(out)


def _text(value: Any, limit: int, what: str, empty: bool = False) -> Tuple[str, Optional[str]]:
    text = re.sub(r"\n{3,}", "\n\n", str(value or "").replace("\r\n", "\n")).strip()
    if not text and not empty:
        return "", f"{what} needs its words: the person's, or yours that they agreed to"
    if len(text) > limit:
        return "", f"{what} is {len(text)} characters: LinkedIn allows {limit}"
    return text, None


# ------------------------------------------------------------------ the API (real mode)

def _request(method: str, url: str, **kw: Any) -> Any:
    import httpx
    try:
        return httpx.request(method, url, timeout=kw.pop("timeout", TIMEOUT), **kw)
    except httpx.HTTPError as exc:
        raise LinkedInError(f"LinkedIn did not answer ({type(exc).__name__})") from None


def _headers(versioned: bool = True) -> Dict[str, str]:
    head = {"Authorization": f"Bearer {os.environ.get('LINKEDIN_ACCESS_TOKEN', '').strip()}", "X-Restli-Protocol-Version": "2.0.0"}
    return {**head, "Linkedin-Version": VERSION} if versioned else head


def _why(r: Any) -> str:
    """What LinkedIn said when it refused, as a person can act on it; never a token."""
    try:
        data = r.json()
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    message, code = str(data.get("message") or ""), str(data.get("code") or "")
    if r.status_code == 401:
        return ("LinkedIn no longer accepts LINKEDIN_ACCESS_TOKEN: its 60 days ended, it was taken back, or the app's scopes were "
                "changed; make a new one (docs/linkedin.md) and put it on Connections → LinkedIn")
    if "duplicate" in (message + code).lower():
        return "LinkedIn refuses the same post twice: change its words"
    if r.status_code == 403:
        return ("LinkedIn does not let this token do it: it needs the scope w_member_social (the product Share on LinkedIn) — "
                f"{_clip(_hide(message), 160)}")
    if r.status_code == 404:
        return "LinkedIn has no such post (it was deleted, or only some people may see it)"
    if r.status_code == 426:
        return f"LinkedIn no longer takes version {VERSION} of its API: the connector needs a newer one"
    if r.status_code == 429:
        return "LinkedIn's daily allowance (150 requests for one person) is used up: it starts again at midnight UTC (05:00 in Tashkent)"
    return _hide(f"LinkedIn: {_clip(message, 300) or 'HTTP ' + str(r.status_code)}")


def _call(method: str, url: str, body: Any = None, versioned: bool = True, extra: Optional[Dict[str, str]] = None, again: bool = False) -> Any:
    """One API call as the profile's owner. Only what may be asked twice is tried again (`again`): never a new post."""
    r = None
    for attempt in range(3 if again else 1):
        r = _request(method, url, json=body, headers={**_headers(versioned), **(extra or {})})
        if r.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
            break
        if again:
            time.sleep(min(float(r.headers.get("Retry-After") or 2 ** attempt), 20))
    if r.status_code >= 400:
        raise LinkedInError(_why(r))
    return r


_TOKEN: Dict[str, Any] = {}
_ME: Dict[str, Any] = {}


def _token_state() -> Dict[str, Any]:
    """{active, scopes, expires_at}: LinkedIn's own word on the token (kept for ten minutes)."""
    token = os.environ.get("LINKEDIN_ACCESS_TOKEN", "").strip()
    if _TOKEN.get("for") == token and _TOKEN.get("at", 0) > time.time() - 600:
        return _TOKEN["state"]
    r = _request("POST", INTROSPECT, data={"client_id": os.environ.get("LINKEDIN_CLIENT_ID", "").strip(),
                                           "client_secret": os.environ.get("LINKEDIN_CLIENT_SECRET", "").strip(), "token": token})
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code == 401:
        raise LinkedInError("LinkedIn refused LINKEDIN_CLIENT_SECRET: copy it again from the app's Auth page")
    if r.status_code >= 400:
        raise LinkedInError("LinkedIn refused LINKEDIN_CLIENT_ID or the token: copy them again (docs/linkedin.md)")
    state = {"active": bool(data.get("active")), "status": str(data.get("status") or ""), "expires_at": data.get("expires_at"),
             "scopes": {s.strip() for s in re.split(r"[,\s]+", str(data.get("scope") or "")) if s.strip()}}
    _TOKEN.update({"for": token, "at": time.time(), "state": state})
    return state


def _me() -> Dict[str, str]:
    """{urn, name} of the profile's owner (kept for ten minutes)."""
    token = os.environ.get("LINKEDIN_ACCESS_TOKEN", "").strip()
    if _ME.get("for") == token and _ME.get("at", 0) > time.time() - 600:
        return _ME["row"]
    r = _call("GET", f"{V2}/userinfo", versioned=False, again=True)
    data = r.json()
    if not data.get("sub"):
        raise LinkedInError("LinkedIn did not say whose token this is: it needs the scopes openid and profile")
    row = {"urn": f"urn:li:person:{data['sub']}", "name": str(data.get("name") or "LinkedIn")}
    _ME.update({"for": token, "at": time.time(), "row": row})
    return row


def _ready() -> Dict[str, str]:
    """The profile's owner, once the token is alive and may publish: refused before anyone is asked to approve."""
    if MODE == "mock":
        return {"urn": "urn:li:person:demo", "name": _demo()["name"]}
    state = _token_state()
    if not state["active"]:
        raise LinkedInError(f"the LinkedIn token is {state['status'] or 'not active'}: make a new one (docs/linkedin.md) and put it on "
                            "Connections → LinkedIn")
    if POST_SCOPE not in state["scopes"]:
        raise LinkedInError("the LinkedIn token was made without the scope w_member_social (the product Share on LinkedIn): make it "
                            "again with it (docs/linkedin.md)")
    return _me()


def _ending() -> str:
    """Said with every result from ten days before the token ends."""
    if MODE == "mock":
        return ""
    try:
        until = int(_token_state()["expires_at"] or 0)
    except (LinkedInError, TypeError, ValueError):
        return ""
    return _t("ending", day=_day(until)) if until and until - time.time() < WARN_DAYS * 86400 else ""


# ------------------------------------------------------------------ what was published here

_LOCK = threading.Lock()
_DEMO: Dict[str, Any] = {}


def _demo() -> Dict[str, Any]:
    if not _DEMO:
        from agentco import contracts
        shown = contracts.demo("professional_network", "posts")
        _DEMO.update(name=contracts.demo("professional_network", "profile")["profile"]["name"], n=7000000000000000020,
                     book={"posts": [dict(p) for p in shown["posts"]], "comments": [], "reactions": []})
    return _DEMO


def _file() -> Path:
    return Path(os.environ.get("COMPANY_DIR") or ".").resolve() / "data" / "linkedin" / "posts.json"


def _book() -> Dict[str, List[Dict[str, Any]]]:
    if MODE == "mock":
        return _demo()["book"]
    try:
        kept = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    kept = kept if isinstance(kept, dict) else {}
    return {k: [r for r in kept.get(k) or [] if isinstance(r, dict)] for k in ("posts", "comments", "reactions")}


def _keep(change: Any) -> None:
    """Change the list of what was published here, under a lock, the file written whole (mode 600)."""
    with _LOCK:
        book = _book()
        change(book)
        if MODE == "mock":
            return
        for rows in book.values():
            del rows[KEPT:]
        path = _file()
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(part, 0o600)
        os.replace(part, path)


def _urn(text: Any) -> Optional[str]:
    """A post's URN from the URN itself or a LinkedIn link."""
    text = unquote(str(text or "").strip())
    m = re.search(r"urn:li:(share|ugcPost|activity):(\d{5,25})", text)
    if m:
        return f"urn:li:{m.group(1)}:{m.group(2)}"
    if not re.match(r"https?://([a-z]+\.)?linkedin\.com/", text, re.I):
        return None
    m = re.search(r"[-/](share|ugcpost|activity)[-:](\d{10,25})", text, re.I)
    if not m:
        return None
    kind = {"share": "share", "ugcpost": "ugcPost", "activity": "activity"}[m.group(1).lower()]
    return f"urn:li:{kind}:{m.group(2)}"


def _own(post: Any) -> Dict[str, Any]:
    """A post published here, by its id, its link or 'last'."""
    rows = _book()["posts"]
    name = str(post or "").strip()
    if name.lower() in ("last", "oxirgi", "latest") and rows:
        return rows[0]
    urn = _urn(name)
    found = next((p for p in rows if urn and urn in (p.get("id"), p.get("activity"))), None)
    if found is None:
        raise LinkedInError("that is not a post published through here (posts lists them): LinkedIn lets this connection read no "
                            "other, so only those can be changed or deleted")
    return found


def _any(post: Any) -> Tuple[str, str]:
    """(URN, how a person reads it) of a post published here or given by its LinkedIn link."""
    name = str(post or "").strip()
    try:
        mine = _own(name)
        return mine["id"], f"«{_clip(mine.get('text'), 80)}» {mine['link']}"
    except LinkedInError:
        pass
    urn = _urn(name)
    if not urn:
        raise LinkedInError("give the post's id (posts lists them), 'last', or its full LinkedIn link (a short lnkd.in link: open it "
                            "and copy the address)")
    return urn, _link(urn)


def _comment(comment: Any) -> Dict[str, Any]:
    rows = _book()["comments"]
    name = str(comment or "").strip()
    if name.lower() in ("last", "oxirgi", "latest") and rows:
        return rows[0]
    found = next((c for c in rows if name and c.get("id") == name), None)
    if found is None:
        raise LinkedInError("that is not a comment written through here (posts lists them)")
    return found


# ------------------------------------------------------------------ files

def _public(url: str) -> None:
    """Refuses what is not a public https link."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise LinkedInError("a file's link must be a public https:// link to the file itself")
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise LinkedInError(f"{parts.hostname} was not found") from None
    if any(not ipaddress.ip_address(str(e[4][0]).split("%")[0]).is_global for e in found):
        raise LinkedInError("the link leads to a private address: only public addresses are fetched")


def _fetch(url: str, folder: Path, n: int) -> Path:
    """A picture, video or document from a public https link, into a private temporary folder."""
    import httpx
    for _ in range(6):
        _public(url)
        try:
            with httpx.stream("GET", url, timeout=120, follow_redirects=False) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code >= 400:
                    raise LinkedInError(f"the link answered HTTP {r.status_code}: it must be a public link to the file itself")
                kind = str(r.headers.get("content-type") or "").split(";")[0].strip().lower()
                suffix = TYPES.get(kind) or Path(urlsplit(url).path).suffix.lower()
                if kind.startswith("text/") or suffix not in IMAGES + VIDEOS + DOCUMENTS:
                    raise LinkedInError("the link opens a page, not a picture, an MP4 video or a document: give a link to the file itself")
                target, got = folder / f"file{n}{suffix}", 0
                with open(target, "wb") as f:
                    for chunk in r.iter_bytes(MB):
                        got += len(chunk)
                        if got > VIDEO_MB * MB:
                            raise LinkedInError(f"the file at the link is bigger than {VIDEO_MB} MB")
                        f.write(chunk)
                return target
        except httpx.HTTPError as exc:
            raise LinkedInError(f"the file could not be fetched from the link ({type(exc).__name__})") from None
    raise LinkedInError("the link redirects too many times")


def _folder() -> Path:
    return Path(os.environ.get("COMPANY_DIR") or ".").resolve()


def _sent(name: str) -> Path:
    """The company's file by that name: nothing else on this disk, no link out of its folder."""
    bare = Path(str(name or "").strip().replace("\\", "/")).name
    if not bare or bare.startswith(".") or Path(bare).suffix.lower() not in IMAGES + VIDEOS + DOCUMENTS:
        raise LinkedInError(f"«{str(name)[:80]}» is neither a public https link nor a picture, MP4 video or document of the company "
                            "by its file name")
    for place in FOLDERS:
        folder = _folder() / place
        path = folder / bare
        if path.is_file() and not path.is_symlink() and path.resolve().parent == folder.resolve():
            return path
    raise LinkedInError(f"there is no {bare} among the company's files ({', '.join(FOLDERS)}): ask the person to send it again")


def _studio(job_id: str) -> Path:
    """A finished video of the video studio (video/jobs/<job_id>.json)."""
    if not JOB_ID.fullmatch(str(job_id or "")):
        raise LinkedInError(f"{job_id!r} is not a studio video's id")
    try:
        job = json.loads((_folder() / "video" / "jobs" / f"{job_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LinkedInError(f"there is no studio video {job_id} here (finished videos are kept for a while, then removed)") from None
    path = Path(str(job.get("file") or ""))
    if not job.get("file") or not path.is_file():
        raise LinkedInError(f"the studio video {job_id} is not finished yet (or was removed): ask job_status")
    return path


def _kind_of(name: str) -> Optional[str]:
    suffix = Path(str(name).split("?", 1)[0]).suffix.lower()
    return "picture" if suffix in IMAGES else "video" if suffix in VIDEOS else "document" if suffix in DOCUMENTS else None


def _probe(path: Path) -> Dict[str, float]:
    """A video's seconds, width and height (ffprobe); what cannot be told is left out (LinkedIn decides then)."""
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    try:
        done = subprocess.run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                               "-of", "default=nw=1", str(path)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return {}
    out: Dict[str, float] = {}
    for line in (done.stdout or "").splitlines():
        key, _, value = line.partition("=")
        try:
            out[key.strip()] = float(value)
        except ValueError:
            continue
    return out


def _picture(path: Path) -> Tuple[bytes, str]:
    """(the picture as LinkedIn takes it, its size): JPG, PNG and GIF as they are; WebP, or too many pixels, as a JPEG."""
    if path.stat().st_size > IMAGE_MB * MB:
        raise LinkedInError(f"{path.name} is {path.stat().st_size / MB:.0f} MB; a picture may be up to {IMAGE_MB} MB")
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise LinkedInError("pictures cannot be prepared here: Pillow is not installed (./install.sh --no-setup puts it in)") from None
    try:
        with Image.open(path) as im:
            im.load()
            size = f"{im.width}×{im.height}"
            if im.format in ("JPEG", "PNG", "GIF") and im.width * im.height < PIXELS:
                return path.read_bytes(), size
            turned = ImageOps.exif_transpose(im) or im
            flat = Image.new("RGB", turned.size, "white")
            rgba = turned.convert("RGBA")
            flat.paste(rgba, mask=rgba.split()[-1])
            if flat.width * flat.height >= PIXELS:
                flat.thumbnail((5000, 5000))
            out = io.BytesIO()
            flat.save(out, "JPEG", quality=92)
            return out.getvalue(), f"{flat.width}×{flat.height}"
    except LinkedInError:
        raise
    except Exception:  # noqa: BLE001 — Pillow's own errors for a file that is not a picture
        raise LinkedInError(f"{path.name} is not a picture that can be read") from None


def _checked(path: Path, kind: str) -> str:
    """The file is one LinkedIn takes: what it is, in a few words for the approval. Else LinkedInError."""
    size = path.stat().st_size
    if kind == "picture":
        return _picture(path)[1]
    with path.open("rb") as f:
        head = f.read(12)
    if kind == "video":
        if path.suffix.lower() == ".mov" or head[4:8] != b"ftyp" or head[8:10] == b"qt":
            raise LinkedInError(f"{path.name} is not an MP4 video: LinkedIn takes MP4 only (the video studio can make one)")
        if not VIDEO_MIN_BYTES <= size <= VIDEO_MB * MB:
            raise LinkedInError(f"{path.name} is {size / MB:.1f} MB; LinkedIn takes a video of 75 KB to {VIDEO_MB} MB")
        seen = _probe(path)
        seconds = seen.get("duration")
        if seconds and not VIDEO_SECONDS[0] <= seconds <= VIDEO_SECONDS[1] + 0.5:
            raise LinkedInError(f"{path.name} is {seconds:.0f} s; LinkedIn takes a video of 3 seconds to 30 minutes")
        shape = f"{int(seen['width'])}×{int(seen['height'])}, " if seen.get("width") and seen.get("height") else ""
        return f"{shape}{f'{seconds:.0f} s, ' if seconds else ''}{size / MB:.1f} MB"
    if size > DOCUMENT_MB * MB:
        raise LinkedInError(f"{path.name} is {size / MB:.0f} MB; LinkedIn takes a document of up to {DOCUMENT_MB} MB and 300 pages")
    right = head[:4] == b"%PDF" if path.suffix.lower() == ".pdf" else head[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0")
    if not right:
        raise LinkedInError(f"{path.name} is not a {path.suffix.lower()[1:]} document inside, whatever its name says")
    return f"{size / MB:.1f} MB"


def _own_host(url: str) -> str:
    """The token goes to LinkedIn's own hosts only."""
    host = (urlsplit(url).hostname or "").lower()
    if not url.startswith("https://") or not (host == "linkedin.com" or host.endswith(".linkedin.com")):
        raise LinkedInError("LinkedIn gave an upload address outside linkedin.com: nothing was sent there")
    return url


def _wait(kind: str, urn: str, seconds: int) -> None:
    """Until LinkedIn has worked through the file (AVAILABLE); it publishes nothing that is not."""
    end, pause, state = time.time() + seconds, 1.0, ""
    while True:
        r = _request("GET", f"{REST}/{kind}/{quote(urn, safe='')}", headers=_headers())
        state = str((r.json() or {}).get("status") or "") if r.status_code == 200 else ""
        if state == "AVAILABLE":
            return
        if state == "PROCESSING_FAILED":
            raise LinkedInError("LinkedIn could not read this file: nothing was published")
        if time.time() > end:
            raise LinkedInError("LinkedIn is still working on the file after a few minutes: nothing was published, try again later")
        time.sleep(pause)
        pause = min(pause * 1.5, 10)


def _send(url: str, content: bytes, headers: Dict[str, str]) -> Any:
    for attempt in range(3):
        try:
            r = _request("PUT", url, content=content, headers=headers, timeout=600)
        except LinkedInError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
            continue
        if r.status_code < 500 or attempt == 2:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        raise LinkedInError(_why(r))
    return r


def _upload_simple(kind: str, owner: str, content: bytes) -> str:
    """A picture (images) or a document (documents): LinkedIn gives an address, the bytes go there, its URN comes back."""
    value = _call("POST", f"{REST}/{kind}?action=initializeUpload", {"initializeUploadRequest": {"owner": owner}}, again=True).json()["value"]
    urn = value["image" if kind == "images" else "document"]
    _send(_own_host(value["uploadUrl"]), content, {"Authorization": _headers()["Authorization"], "Content-Type": "application/octet-stream"})
    _wait(kind, urn, 90 if kind == "images" else 240)
    return urn


def _upload_video(owner: str, path: Path) -> str:
    """LinkedIn's multipart upload: each part to its own address (no token there), its ETag kept, then finalized."""
    size = path.stat().st_size
    value = _call("POST", f"{REST}/videos?action=initializeUpload", {"initializeUploadRequest": {
        "owner": owner, "fileSizeBytes": size, "uploadCaptions": False, "uploadThumbnail": False}}, again=True).json()["value"]
    tags: List[str] = []
    with path.open("rb") as f:
        for part in value["uploadInstructions"]:
            f.seek(int(part["firstByte"]))
            r = _send(_own_host(part["uploadUrl"]), f.read(int(part["lastByte"]) - int(part["firstByte"]) + 1),
                      {"Content-Type": "application/octet-stream"})
            tags.append(str(r.headers.get("etag") or "").strip('"'))
    _call("POST", f"{REST}/videos?action=finalizeUpload", {"finalizeUploadRequest": {
        "video": value["video"], "uploadToken": value.get("uploadToken") or "", "uploadedPartIds": tags}}, again=True)
    _wait("videos", value["video"], 480)
    return value["video"]


# ------------------------------------------------------------------ the contract: reads

def profile() -> Dict[str, Any]:
    """Whose profile is connected, what the connection can do, and until when."""
    if MODE == "mock":
        from agentco import contracts
        return {**contracts.demo("professional_network", "profile"), "as_of": _stamp(), "demo": True}
    if _missing():
        return _missing()  # type: ignore[return-value]
    try:
        state = _token_state()
        missing, notes = [], []
        if not state["active"]:
            missing.append("token")
            notes.append(f"the token is {state['status'] or 'not active'}: make a new one (docs/linkedin.md)")
        if state["active"] and POST_SCOPE not in state["scopes"]:
            missing.append(f"scope:{POST_SCOPE}")
            notes.append("the token cannot publish: make it again with w_member_social (the product Share on LinkedIn)")
        if state["active"] and not PROFILE_SCOPES <= state["scopes"]:
            missing.append("scope:openid profile")
            notes.append("the token does not say whose it is: make it again with openid and profile")
        until = int(state["expires_at"] or 0)
        left = max(int((until - time.time()) // 86400), 0) if until else None
        if left is not None and left <= WARN_DAYS and state["active"]:
            notes.append(f"the token ends in {left} days: make a new one before that and put it on Connections → LinkedIn")
        who = {"name": _me()["name"]} if state["active"] and "scope:openid profile" not in missing else None
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ready": not missing, "missing": missing, "profile": who, "can": CAN if not missing else [], "cannot": CANNOT,
           "token_until": _day(until) if until else None, "days_left": left, "as_of": _stamp()}
    if notes:
        out["note"] = "; ".join(notes)
    return out


def posts(limit: int = 10) -> Dict[str, Any]:
    """What was published on the profile through here, newest first."""
    limit = max(1, min(int(limit or 10), 50))
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    book = _book()
    shown = [{k: p.get(k) for k in ("id", "kind", "text", "date", "visibility", "link", "edited")} for p in book["posts"][:limit]]
    out = {"count": len(shown), "posts": shown,
           "comments": [{k: c.get(k) for k in ("id", "post", "text", "date", "link")} for c in book["comments"][:limit]],
           "reactions": [{k: r.get(k) for k in ("post", "reaction", "date", "link")} for r in book["reactions"][:limit]],
           "note": "only what was published through here: LinkedIn gives this connection no other posts and no statistics",
           "as_of": _stamp()}
    return {**out, "demo": True} if MODE == "mock" else out


def check_sample(tool: str, args: Dict[str, Any]) -> Any:
    """What `agentco check` asks for real: both reads as they are."""
    return args


# ------------------------------------------------------------------ the contract: posts

def _create(me: Dict[str, str], text: str, visibility: str, kind: str, content: Optional[Dict[str, Any]] = None,
            parent: str = "", no_reshare: bool = False) -> Dict[str, Any]:
    """Publish one post and write it down."""
    body: Dict[str, Any] = {"author": me["urn"], "commentary": little(text), "visibility": VISIBILITY[visibility],
                            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": bool(no_reshare)}
    if content:
        body["content"] = content
    if parent:
        body["reshareContext"] = {"parent": parent}
    if MODE == "mock":
        _demo()["n"] += 1
        urn = f"urn:li:share:{_demo()['n']}"
    else:
        r = _call("POST", f"{REST}/posts", body)
        urn = unquote(str(r.headers.get("x-restli-id") or r.headers.get("x-linkedin-id") or ""))
        if not urn.startswith("urn:li:"):
            raise LinkedInError("LinkedIn took the post but gave no id: look at the profile before publishing it again")
    row = {"id": urn, "kind": kind, "text": text, "date": _now(), "visibility": visibility, "link": _link(urn), "edited": None}
    _keep(lambda book: book["posts"].insert(0, row))
    out = {"ok": True, "id": urn, "kind": kind, "visibility": visibility, "link": row["link"],
           "message": _t("reshared" if parent else "published", link=row["link"]) + _ending() + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


def _names(value: Any) -> List[str]:
    """A list, however an agent wrote it: a list, its JSON as one text, or one a line or after a comma and a space."""
    if isinstance(value, str):
        try:
            read = json.loads(value)
        except ValueError:
            read = None
        value = read if isinstance(read, list) else re.split(r"\n|,\s+", value)
    return [str(v).strip() for v in (value or []) if str(v or "").strip()]


def publish_post(text: str, visibility: str, files: Any = None, job_id: str = "", link: str = "", link_title: str = "",
                 link_description: str = "", title: str = "", alt: str = "", no_reshare: bool = False, text_from: str = "",
                 first_comment: str = "", dry_run: bool = False) -> Dict[str, Any]:
    """Publish one post. With dry_run it checks everything it can and says exactly what would be published; it publishes
    nothing. What kind of post it is follows from what is given: files, a studio video, a link, or the text alone.
    `text_from`: whose text it is, so nobody is asked to approve words the agent made up without asking. `first_comment`
    is written under the post right after it, within the same approval."""
    text, problem = _text(text, TEXT_MAX, "a post")
    if problem:
        return {"error": problem}
    if str(text_from or "").strip().lower() not in TEXT_FROM:
        return {"error": ASK_FIRST}
    who = _visibility(visibility)
    if not who:
        return {"error": ASK_WHO}
    comment, problem = _text(first_comment, COMMENT_MAX, "the first comment", empty=True)
    if problem:
        return {"error": problem}
    given, job, link = _names(files), str(job_id or "").strip(), str(link or "").strip()
    title, card, line = (" ".join(str(v or "").split()) for v in (title, link_title, link_description))
    alt = " ".join(str(alt or "").split())[:ALT_MAX]
    if sum(bool(x) for x in (given, job, link)) > 1:
        return {"error": "a LinkedIn post has either files (pictures, a video or a document), a studio video (job_id) or a link card, not "
                         "several: a page's address may also simply stand in the text"}
    if link:
        if not re.match(r"https?://[^\s/]+\.[^\s]+$", link):
            return {"error": "link must be a page's full address (https://…)"}
        if not card:
            return {"error": "give link_title too, the card's title: LinkedIn does not read it from the page"}
        if len(card) > TITLE_MAX or len(line) > CARD_MAX:
            return {"error": f"link_title is at most {TITLE_MAX} characters and link_description {CARD_MAX}"}
    if len(title) > TITLE_MAX:
        return {"error": f"title is at most {TITLE_MAX} characters"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        me = _ready()
        items: List[Tuple[str, Optional[Path]]] = []                 # (as it was given, the file here or None: fetched later)
        for name in given:
            if name.lower().startswith(("http://", "https://")):
                _ok_link(name)
                items.append((name, None))
            else:
                items.append((Path(name.replace("\\", "/")).name, _found(_sent, name)))
        if job:
            items.append((job, _found(_studio, job)))
        kinds = {("video" if n == job and job else _kind_of(p.name if p else n)) for n, p in items}
        kind = _what(kinds, len(items), link)
        if kind == "document" and not title:
            return {"error": "a document needs a title (what it is called on LinkedIn): the person's, or propose one"}
        facts = [f" ({_checked(p, _kind_of(p.name) or kind)})" if p else "" for _, p in items]
        if dry_run:
            shown = ", ".join(f"{_clip(n, 90)}{f}" for (n, _), f in zip(items, facts))
            what = (_t("link", title=card, url=_clip(link, 120), line=f" ({line})" if line else "") if link
                    else _t("pictures", n=len(items), files=shown) + (_t("alt", alt=alt) if alt else "") if kind in ("picture", "pictures")
                    else _t("video", title=f" «{title}»" if title else "", files=shown) if kind == "video"
                    else _t("document", title=title, files=shown) if kind == "document" else _t("only_text"))
            head = _t("publish", who=me["name"], visibility=_t(who), what=what, no_reshare=_t("no_reshare") if no_reshare else "").strip()
            after = "\n\n" + _t("first_comment", text=comment) if comment else ""
            return {"ok": True, "preview": f"{head}{_demo_mark()}\n\n{text}{after}"}
        content: Optional[Dict[str, Any]] = None
        if link:
            content = {"article": {"source": link, "title": card, **({"description": line} if line else {})}}
        elif items and MODE != "mock":
            content, kind = _upload(me["urn"], items, kind, title, alt)
        out = _create(me, text, who, kind, content, no_reshare=bool(no_reshare))
    except LinkedInError as exc:
        return {"error": str(exc)}
    return _with_comment(out, comment) if comment else out


def _with_comment(out: Dict[str, Any], comment: str) -> Dict[str, Any]:
    """The first comment under a post just made: LinkedIn may need a moment to find it (asked again only while it says
    there is no such post). What fails is said; the post is up."""
    said: Dict[str, Any] = {}
    for attempt in range(3):
        said = comment_post(out["id"], comment)
        if "no such post" not in str(said.get("error") or ""):
            break
        time.sleep(4)
    key, why = ("comment_failed", str(said["error"])) if said.get("error") else ("comment_too", "")
    return {**out, "message": out["message"] + _t(key, why=why), **({"comment": said["id"]} if said.get("id") else {})}


def _ok_link(url: str) -> None:
    if not url.lower().startswith("https://"):
        raise LinkedInError("a file's link must be a public https:// link to the file itself")


def _found(how: Any, name: str) -> Optional[Path]:
    try:
        return how(name)
    except LinkedInError:
        if MODE != "mock":
            raise
        return None                                                  # the demo takes any name


def _what(kinds: Any, n: int, link: str) -> str:
    """What kind of post these files make; refused when LinkedIn has no such post."""
    if link:
        return "link"
    if not n:
        return "text"
    known = {k for k in kinds if k}
    if len(known) > 1:
        raise LinkedInError("a LinkedIn post takes pictures, or one video, or one document: not mixed")
    kind = next(iter(known), "picture")                              # a link that does not say: known once it is fetched
    if kind in ("video", "document") and n > 1:
        raise LinkedInError(f"a LinkedIn post takes one {kind}: give one file")
    if kind == "picture" and n > 20:
        raise LinkedInError(f"a LinkedIn post takes at most 20 pictures: {n} were given")
    return "pictures" if kind == "picture" and n > 1 else kind


def _upload(owner: str, items: List[Tuple[str, Optional[Path]]], kind: str, title: str, alt: str) -> Tuple[Dict[str, Any], str]:
    """The files on LinkedIn, as the post's content; its kind as the files really are."""
    with tempfile.TemporaryDirectory(prefix="agentco-linkedin-") as tmp:
        os.chmod(tmp, 0o700)
        paths: List[Path] = []
        for n, (name, path) in enumerate(items):
            paths.append(path or _fetch(name, Path(tmp), n))
        real = _what({_kind_of(p.name) for p in paths}, len(paths), "")
        if real == "document" and not title:
            raise LinkedInError("a document needs a title (what it is called on LinkedIn)")
        for path in paths:
            _checked(path, "picture" if real in ("picture", "pictures") else real)
        if real == "video":
            return {"media": {"id": _upload_video(owner, paths[0]), **({"title": title} if title else {})}}, real
        if real == "document":
            return {"media": {"id": _upload_simple("documents", owner, paths[0].read_bytes()), "title": title}}, real
        urns = [_upload_simple("images", owner, _picture(p)[0]) for p in paths]
        extra = {"altText": alt} if alt else {}
        if len(urns) == 1:
            return {"media": {"id": urns[0], **extra}}, real
        return {"multiImage": {"images": [{"id": u, **extra} for u in urns]}}, real


def publish_poll(text: str, question: str, options: Any, days: int, visibility: str, dry_run: bool = False) -> Dict[str, Any]:
    """Publish a poll. With dry_run it only checks and says what would be published."""
    text, problem = _text(text, TEXT_MAX, "the post above a poll")
    if problem:
        return {"error": problem}
    question, choices = " ".join(str(question or "").split()), [" ".join(o.split()) for o in _names(options)]
    if not question or len(question) > QUESTION_MAX:
        return {"error": f"a poll's question is 1 to {QUESTION_MAX} characters (this one: {len(question)})"}
    if not 2 <= len(choices) <= 4 or len({c.lower() for c in choices}) < len(choices):
        return {"error": "a poll has 2 to 4 different options"}
    long = [c for c in choices if len(c) > OPTION_MAX]
    if long:
        return {"error": f"an option is at most {OPTION_MAX} characters: «{long[0]}» is {len(long[0])}"}
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 0
    if days not in DAYS:
        return {"error": "a poll runs 1, 3, 7 or 14 days: ask the person which"}
    who = _visibility(visibility)
    if not who:
        return {"error": ASK_WHO}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        me = _ready()
        if dry_run:
            head = _t("poll", who=me["name"], visibility=_t(who), days=days, question=question, options=" / ".join(choices))
            return {"ok": True, "preview": f"{head}{_demo_mark()}\n\n{text}"}
        return _create(me, text, who, "poll", {"poll": {"question": question, "options": [{"text": c} for c in choices],
                                                        "settings": {"duration": DAYS[days]}}})
    except LinkedInError as exc:
        return {"error": str(exc)}


def reshare_post(post: str, visibility: str, text: str = "", dry_run: bool = False) -> Dict[str, Any]:
    """Share a post again. With dry_run it only checks and says so."""
    text, problem = _text(text, TEXT_MAX, "the text above it", empty=True)
    if problem:
        return {"error": problem}
    who = _visibility(visibility)
    if not who:
        return {"error": ASK_WHO}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        urn, shown = _any(post)
        if urn.startswith("urn:li:activity:"):
            raise LinkedInError("LinkedIn shares again by a share or ugcPost link only, and this link carries another number (activity): "
                                "on the post choose ⋯ → Copy link to post, or share it from LinkedIn itself")
        me = _ready()
        if dry_run:
            head = _t("reshare", who=me["name"], visibility=_t(who), post=shown) + _demo_mark()
            return {"ok": True, "preview": f"{head}\n\n{text}".strip()}
        return _create(me, text, who, "reshare", parent=urn)
    except LinkedInError as exc:
        return {"error": str(exc)}


def edit_post(post: str, text: str, dry_run: bool = False) -> Dict[str, Any]:
    """Change the text of a post published here. With dry_run it only says what would change."""
    text, problem = _text(text, TEXT_MAX, "a post")
    if problem:
        return {"error": problem}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        row = _own(post)
        if text == str(row.get("text") or "").strip():
            return {"error": "that is already the post's text: there is nothing to change"}
        _ready()
        if dry_run:
            return {"ok": True, "preview": f"{_t('edit', link=row['link'], before=_clip(row.get('text'), 300))}{_demo_mark()}\n{text}"}
        if MODE != "mock":
            _call("POST", f"{REST}/posts/{quote(row['id'], safe='')}", {"patch": {"$set": {"commentary": little(text)}}},
                  extra={"X-RestLi-Method": "PARTIAL_UPDATE"})
        _keep(lambda book: next(p for p in book["posts"] if p["id"] == row["id"]).update(text=text, edited=_now()))
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": row["id"], "link": row["link"], "message": _t("edited", link=row["link"]) + _ending() + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


def delete_post(post: str, dry_run: bool = False) -> Dict[str, Any]:
    """Delete a post published here for good. With dry_run it only says what would be deleted."""
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        row = _own(post)
        _ready()
        if dry_run:
            return {"ok": True, "preview": _t("delete", date=row.get("date") or "?", text=_clip(row.get("text"), 300), link=row["link"]) + _demo_mark()}
        if MODE != "mock":
            _call("DELETE", f"{REST}/posts/{quote(row['id'], safe='')}", extra={"X-RestLi-Method": "DELETE"})

        def gone(book: Dict[str, Any]) -> None:
            for part, key in (("posts", "id"), ("comments", "post"), ("reactions", "post")):
                book[part][:] = [r for r in book[part] if r.get(key) != row["id"]]
        _keep(gone)
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": row["id"], "message": _t("deleted", text=_clip(row.get("text"), 80)) + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


# ------------------------------------------------------------------ the contract: comments and reactions (the older /v2)

def comment_post(post: str, text: str, dry_run: bool = False) -> Dict[str, Any]:
    """Write one comment under a post. With dry_run it only says what would be written."""
    text, problem = _text(text, COMMENT_MAX, "a comment")
    if problem:
        return {"error": problem}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        urn, shown = _any(post)
        me = _ready()
        if dry_run:
            return {"ok": True, "preview": f"{_t('comment', who=me['name'], post=shown)}{_demo_mark()}\n\n{text}"}
        activity = None
        if MODE == "mock":
            _demo()["n"] += 1
            cid = str(_demo()["n"])
        else:
            r = _call("POST", f"{V2}/socialActions/{quote(urn, safe='')}/comments", {"actor": me["urn"], "object": urn, "message": {"text": text}},
                      versioned=False)
            data = r.json() if r.content else {}
            named = re.search(r"urn:li:comment:\((urn:li:\w+:\d+),(\d+)\)", unquote(str(data.get("$URN") or "") + str(r.headers.get("x-restli-id") or "")))
            cid = str(data.get("id") or (named.group(2) if named else "") or unquote(str(r.headers.get("x-restli-id") or "")))
            activity = str(data.get("object") or (named.group(1) if named else "") or "") or None
            if not cid:
                raise LinkedInError("LinkedIn took the comment but gave no id: look under the post before writing it again")
        row = {"id": cid, "post": urn, "text": text, "date": _now(), "link": _link(urn), "activity": activity}

        def add(book: Dict[str, Any]) -> None:
            book["comments"].insert(0, row)
            mine = next((p for p in book["posts"] if p["id"] == urn), None)
            if mine is not None and str(activity or "").startswith("urn:li:activity:"):
                mine["activity"] = activity                          # the number LinkedIn's own page shows in the address
        _keep(add)
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": cid, "post": urn, "link": row["link"], "message": _t("commented", link=row["link"]) + _ending() + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


def _comment_url(row: Dict[str, Any], me: Dict[str, str]) -> str:
    target = row["post"]
    return f"{V2}/socialActions/{quote(target, safe='')}/comments/{quote(row['id'], safe='')}?actor={quote(me['urn'], safe='')}"


def edit_comment(comment: str, text: str, dry_run: bool = False) -> Dict[str, Any]:
    """Change the words of a comment written here. With dry_run it only says what would change."""
    text, problem = _text(text, COMMENT_MAX, "a comment")
    if problem:
        return {"error": problem}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        row = _comment(comment)
        if text == row.get("text"):
            return {"error": "those are already the comment's words: there is nothing to change"}
        me = _ready()
        if dry_run:
            return {"ok": True, "preview": f"{_t('edit_comment', post=row['link'], before=row.get('text'))}{_demo_mark()}\n{text}"}
        if MODE != "mock":
            _call("POST", _comment_url(row, me), {"patch": {"message": {"$set": {"text": text}}}}, versioned=False,
                  extra={"X-RestLi-Method": "PARTIAL_UPDATE"})
        _keep(lambda book: next(c for c in book["comments"] if c["id"] == row["id"]).update(text=text))
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": row["id"], "post": row["post"], "link": row["link"], "message": _t("comment_edited", link=row["link"]) + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


def delete_comment(comment: str, dry_run: bool = False) -> Dict[str, Any]:
    """Delete a comment written here. With dry_run it only says what would be deleted."""
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        row = _comment(comment)
        me = _ready()
        if dry_run:
            return {"ok": True, "preview": _t("delete_comment", text=_clip(row.get("text"), 200), post=row["link"]) + _demo_mark()}
        if MODE != "mock":
            _call("DELETE", _comment_url(row, me), versioned=False, extra={"X-RestLi-Method": "DELETE"})

        def gone(book: Dict[str, Any]) -> None:
            book["comments"][:] = [c for c in book["comments"] if c["id"] != row["id"]]
        _keep(gone)
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "id": row["id"], "post": row["post"], "message": _t("comment_deleted", text=_clip(row.get("text"), 80)) + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


def react_post(post: str, reaction: str, dry_run: bool = False) -> Dict[str, Any]:
    """Put one reaction on a post. With dry_run it only says what would be put."""
    reaction = str(reaction or "").strip().lower()
    if reaction not in REACTIONS:
        return {"error": f"reaction must be one of {', '.join(REACTIONS)}"}
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        urn, shown = _any(post)
        there = next((r for r in _book()["reactions"] if r.get("post") == urn), None)
        if there is not None:
            return {"error": f"«{there['reaction']}» is already on this post (remove_reaction takes it off)"}
        me = _ready()
        if dry_run:
            return {"ok": True, "preview": _t("react", reaction=reaction, who=me["name"], post=shown) + _demo_mark()}
        if MODE != "mock":
            _call("POST", f"{V2}/reactions?actor={quote(me['urn'], safe='')}", {"root": urn, "reactionType": REACTIONS[reaction]}, versioned=False)
        _keep(lambda book: book["reactions"].insert(0, {"post": urn, "reaction": reaction, "date": _now(), "link": _link(urn)}))
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "post": urn, "reaction": reaction, "link": _link(urn),
           "message": _t("reacted", reaction=reaction, link=_link(urn)) + _ending() + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


def remove_reaction(post: str, dry_run: bool = False) -> Dict[str, Any]:
    """Take a reaction put here off a post. With dry_run it only says so."""
    if MODE != "mock" and _missing():
        return _missing()  # type: ignore[return-value]
    try:
        rows = _book()["reactions"]
        if str(post or "").strip().lower() in ("last", "oxirgi", "latest") and rows:
            urn = rows[0]["post"]
        else:
            urn, _ = _any(post)
        there = next((r for r in rows if r.get("post") == urn), None)
        if there is None:
            return {"error": "no reaction was put on this post through here (posts lists them)"}
        me = _ready()
        if dry_run:
            return {"ok": True, "preview": _t("unreact", reaction=there["reaction"], post=there["link"]) + _demo_mark()}
        if MODE != "mock":
            _call("DELETE", f"{V2}/reactions/(actor:{quote(me['urn'], safe='')},entity:{quote(urn, safe='')})", versioned=False,
                  extra={"X-RestLi-Method": "DELETE"})

        def gone(book: Dict[str, Any]) -> None:
            book["reactions"][:] = [r for r in book["reactions"] if r.get("post") != urn]
        _keep(gone)
    except LinkedInError as exc:
        return {"error": str(exc)}
    out = {"ok": True, "post": urn, "message": _t("unreacted", link=_link(urn)) + _demo_mark()}
    return {**out, "demo": True} if MODE == "mock" else out


TOOLS = {"profile": profile, "posts": posts, "publish_post": publish_post, "publish_poll": publish_poll, "reshare_post": reshare_post,
         "edit_post": edit_post, "delete_post": delete_post, "comment_post": comment_post, "edit_comment": edit_comment,
         "delete_comment": delete_comment, "react_post": react_post, "remove_reaction": remove_reaction}
