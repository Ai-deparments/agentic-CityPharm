"""The seller desk's channels (docs/seller-desk.md → Channels): the seller's own Telegram bot (Bot API), each brand's
Instagram account (Meta's Graph API, official only) and amoCRM's chats (its webhook in; out through a lead field and a
Salesbot). Used by the runtime (receiving, the seller's answers) and by the Seller pages (staff answers, a
customer's photo or voice, the channels' state). Synchronous (httpx); every setting comes from the `env` mapping given
(os.environ in the runtime, the company's .env on the pages). Tokens never appear in an answer, a log or an error: a
failure is a SendError with a code the pages translate and a short detail."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import re
import threading
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from urllib.parse import quote, urlencode, urljoin, urlparse, urlsplit

import httpx

from ... import telegram_api

TG_API = "https://api.telegram.org"   # the cloud; a company may name a Bot API server of its own (agentco/telegram_api.py)
TG_MAX = 4000                          # one Telegram message (of 4096 characters), on word boundaries
IG_MAX_BYTES = 950                     # one Instagram Direct message is at most 1000 bytes of UTF-8
MAX_MEDIA = 20 * 1024 * 1024           # the Bot API serves files up to 20 MB
IG_HOSTS = (".fbsbx.com", ".fbcdn.net", ".cdninstagram.com", ".facebook.com", ".instagram.com")
AMO_HOSTS = (".amocrm.ru", ".amocrm.com", ".kommo.com")
AMO_FILE_HOSTS = (".vkcloud-storage.ru",)       # where amoCRM's file server sends a chat file (seen 2026-11-07); no token
AMO_MAX_TEXT = 4000                    # one answer (a text area field holds more; a chat shows it whole)
AMO_CONTACT = "contacts"               # the Salesbot API's entity type of a contact (a string: amoCRM refuses a number)
DEFAULTS = {"SELLER_PAUSE_MINUTES": 30.0, "SELLER_REPLY_DELAY": 3.0,
            # what the seller remembers of a customer's conversation (docs/seller-desk.md → Memory)
            "SELLER_MEMORY_TOKENS": 15000.0, "SELLER_MEMORY_DAYS": 30.0, "SELLER_MEMORY_MESSAGES": 60.0,
            # seconds the desk waits after running the answer's Salesbot, before it may write the next answer
            "AMOCRM_BOT_GAP": 4.0,
            # seconds more the desk waits for amoCRM to show the answer sent, before it says the Salesbot did not
            "AMOCRM_SENT_WAIT": 6.0,
            # minutes a manager has for the amoCRM task "talk to this customer" (a handoff, a lead, an order)
            "AMOCRM_TASK_MINUTES": 60.0}


class SendError(RuntimeError):
    """A channel refused or could not be reached. `code` is what the pages say (texts by code); `detail` a short
    sentence from the channel, never a token."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail[:300]


# ------------------------------------------------------------------ settings

def number(env: Mapping[str, str], key: str) -> float:
    try:
        return float(str(env.get(key) or "").strip() or DEFAULTS[key])
    except ValueError:
        return DEFAULTS[key]


def flag(env: Mapping[str, str], key: str, default: bool) -> bool:
    value = str(env.get(key) or "").strip().lower()
    return default if not value else value in ("1", "true", "yes", "on")


def live(env: Mapping[str, str]) -> bool:
    """SELLER_LIVE=false: test mode (only SELLER_TESTERS get answers: Telegram ids, Instagram-scoped ids or
    @usernames; on Instagram the others' answers are kept, not sent)."""
    return flag(env, "SELLER_LIVE", True)


def testers(env: Mapping[str, str]) -> set:
    return {x.strip() for x in str(env.get("SELLER_TESTERS") or "").split(",") if x.strip()}


# The company's working hours (SELLER_WORK_HOURS, e.g. "Mon-Sat 09:00-18:00"; the owner, 2026-11-14): while an
# operator is at work the seller in an amoCRM chat only asks the name, the phone and the problem and hands the customer
# over; after hours it works the lead as before. Days in English or Uzbek (du se ch pa ju sh ya); empty = never.
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
            "du": 0, "se": 1, "ch": 2, "pa": 3, "ju": 4, "sh": 5, "ya": 6,
            "dus": 0, "ses": 1, "cho": 2, "pay": 3, "jum": 4, "sha": 5, "yak": 6}   # dushanba … yakshanba
HOURS = re.compile(r"([a-z]{2,3})[a-z]*\s*-\s*([a-z]{2,3})[a-z]*\s+(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")


def work_hours(env: Mapping[str, str]) -> Optional[Tuple[set, int, int]]:
    """(the weekdays, the first minute, the minute after the last) of SELLER_WORK_HOURS, or None (not set or not read)."""
    m = HOURS.fullmatch(str(env.get("SELLER_WORK_HOURS") or "").strip().lower())
    if not m or m.group(1) not in WEEKDAYS or m.group(2) not in WEEKDAYS:
        return None
    first, last = WEEKDAYS[m.group(1)], WEEKDAYS[m.group(2)]
    days = {d % 7 for d in range(first, (last if last >= first else last + 7) + 1)}
    start, end = int(m.group(3)) * 60 + int(m.group(4)), int(m.group(5)) * 60 + int(m.group(6))
    return (days, start, end) if 0 <= start < end <= 24 * 60 else None


def at_work(env: Mapping[str, str], moment: Any = None) -> bool:
    """Whether `moment` (the company's local time; now by default) is inside SELLER_WORK_HOURS."""
    hours = work_hours(env)
    if not hours:
        return False
    if moment is None:
        from agentco.runtime.clock import company_now
        moment = company_now()
    minute = moment.hour * 60 + moment.minute
    return moment.weekday() in hours[0] and hours[1] <= minute < hours[2]


UZ_DAYS = ("dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba")


def work_when(env: Mapping[str, str], moment: Any = None) -> str:
    """Outside SELLER_WORK_HOURS: when people are at work again, as the customer is told ("bugun soat 09:00 da",
    "ertaga soat 09:00 da", "dushanba kuni soat 09:00 da"); "" at work, or when the hours are not set."""
    hours = work_hours(env)
    if not hours:
        return ""
    if moment is None:
        from agentco.runtime.clock import company_now
        moment = company_now()
    if at_work(env, moment):
        return ""
    days, start, _ = hours
    minute, at = moment.hour * 60 + moment.minute, f"soat {start // 60:02d}:{start % 60:02d} da"
    for ahead in range(8):
        day = (moment.weekday() + ahead) % 7
        if day in days and (ahead or minute < start):
            return f"bugun {at}" if not ahead else f"ertaga {at}" if ahead == 1 else f"{UZ_DAYS[day]} kuni {at}"
    return ""


def evening_at(env: Mapping[str, str]) -> Optional[int]:
    """SELLER_EVENING ("22:00"): the company's local minute of the day when the seller asks the customers who went silent
    that day one more question, and closes as not sold the ones still silent since the evening before (the owner,
    2026-11-14). None: off (not set, "off" or not a time)."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(env.get("SELLER_EVENING") or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def bot_token(env: Mapping[str, str]) -> str:
    return str(env.get("SELLER_BOT_TOKEN") or "").strip()


def front_id(env: Mapping[str, str]) -> str:
    """The API front the seller answers through (its reach is the seller alone): SELLER_FRONT, default "seller"."""
    return str(env.get("SELLER_FRONT") or "seller").strip()


def version(env: Mapping[str, str]) -> str:
    return str(env.get("META_API_VERSION") or "v25.0").strip()


# ------------------------------------------------------------------ helpers

def split_text(text: str, limit: int, size: Callable[[str], int] = len) -> List[str]:
    """A long reply in message-sized parts, on word boundaries (Instagram counts UTF-8 bytes)."""
    parts, current = [], ""
    for word in (text or "").replace("\r", "").split(" "):
        candidate = f"{current} {word}" if current else word
        if size(candidate) <= limit:
            current = candidate
            continue
        if current:
            parts.append(current)
        while size(word) > limit:                    # one huge "word": cut by characters
            cut = limit
            while size(word[:cut]) > limit:
                cut -= 1
            parts.append(word[:cut])
            word = word[cut:]
        current = word
    if current.strip():
        parts.append(current)
    return [p.strip() for p in parts if p.strip()]


def utf8_len(text: str) -> int:
    return len(text.encode())


def _client(timeout: float = 30) -> httpx.Client:
    return httpx.Client(timeout=timeout, headers={"User-Agent": "agentco-seller-desk"})


# ------------------------------------------------------------------ Telegram (the seller's own bot)

def tg_reason(description: str) -> SendError:
    d = (description or "").lower()
    if "blocked" in d:
        return SendError("tg_blocked")
    if "chat not found" in d or "user is deactivated" in d:
        return SendError("tg_not_found")
    if "too many requests" in d:
        return SendError("tg_limit")
    return SendError("tg_refused", description)


def tg_call(token: str, method: str, http_timeout: float = 30, **params: Any) -> Any:
    """One Bot API call; its result. `params` are the method's own (getUpdates' `timeout` among them)."""
    if not token:
        raise SendError("tg_no_token")
    try:
        with _client(http_timeout) as c:
            resp = c.post(telegram_api.method_url(token, method), json=params)
        data = resp.json() if resp.content else {}
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError("tg_unreachable", type(exc).__name__) from None
    if not data.get("ok"):
        raise tg_reason(str(data.get("description") or f"HTTP {resp.status_code}"))
    return data["result"]


def tg_send(env: Mapping[str, str], chat_id: str, text: str, markup: Optional[dict] = None) -> List[str]:
    """Sends a text (in parts); the channel message ids ("tg:<chat>:<id>")."""
    mids, parts = [], split_text(text, TG_MAX)
    for i, part in enumerate(parts):
        extra = {"reply_markup": markup} if markup and i == len(parts) - 1 else {}
        sent = tg_call(bot_token(env), "sendMessage", chat_id=chat_id, text=part, disable_web_page_preview=True,
                       **extra)
        mids.append(f"tg:{chat_id}:{sent.get('message_id', '')}")
    return mids


def tg_file(env: Mapping[str, str], file_id: str) -> Tuple[bytes, str]:
    info = tg_call(bot_token(env), "getFile", file_id=file_id)
    path = (info or {}).get("file_path")
    if not path:
        raise SendError("too_big")
    if telegram_api.on_disk(path, env):              # a server of our own: the file is on this machine's disk
        try:
            data = telegram_api.read_local(path, MAX_MEDIA)
        except telegram_api.TooBig:
            raise SendError("too_big") from None
        except OSError:
            raise SendError("expired") from None
        return data, mimetypes.guess_type(path)[0] or "application/octet-stream"
    return download(telegram_api.file_url(bot_token(env), quote(path), env))


def tg_photo(env: Mapping[str, str], chat_id: str, data: bytes = b"", url: str = "", name: str = "picture.jpg") ->         Tuple[List[str], str]:
    """A picture the seller made, sent as a photo (its bytes uploaded, or a public https link Telegram fetches): its
    channel message ids and the photo's file_id (what the page shows it by)."""
    token = bot_token(env)
    if not token:
        raise SendError("tg_no_token")
    try:
        with _client(60) as c:
            if data:
                resp = c.post(telegram_api.method_url(token, "sendPhoto"), data={"chat_id": chat_id},
                              files={"photo": (name, data)})
            else:
                resp = c.post(telegram_api.method_url(token, "sendPhoto"), json={"chat_id": chat_id, "photo": url})
        body = resp.json() if resp.content else {}
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError("tg_unreachable", type(exc).__name__) from None
    if not body.get("ok"):
        raise tg_reason(str(body.get("description") or f"HTTP {resp.status_code}"))
    sent = body["result"]
    sizes = sent.get("photo") or [{}]
    return [f"tg:{chat_id}:{sent.get('message_id', '')}"], str(sizes[-1].get("file_id") or "")


def chat_url(channel: str, username: str) -> str:
    """Where a person of the company opens the conversation with this customer in their own app: Telegram by
    @username (the bot's customers and the account's alike), Instagram's Direct by its account; "" when no username is
    known (then the page's conversation is the way)."""
    user = str(username or "").strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_.]{3,64}", user):
        return ""
    if channel in ("tg", "tga"):
        return f"https://t.me/{user}"
    if channel == "ig":
        return f"https://ig.me/m/{user}"
    return ""


# ------------------------------------------------------------------ Telegram (the company's own account, "tga")
# services/telegram-account signs in to the account (Telethon) and hands its private chats to the desk
# (webhook.telegram_account); the desk sends through it: its small HTTP door on this machine (TELEGRAM_ACCOUNT_URL,
# 127.0.0.1 only), both ways behind the shared TELEGRAM_ACCOUNT_SECRET. A file of the account is named "<chat>:<id>".

ACCOUNT_URL = "http://127.0.0.1:8395"
ACCOUNT_REF = re.compile(r"-?\d{1,20}:\d{1,20}")


def account_secret(env: Mapping[str, str]) -> str:
    return str(env.get("TELEGRAM_ACCOUNT_SECRET") or "").strip()


def account_url(env: Mapping[str, str]) -> str:
    url = str(env.get("TELEGRAM_ACCOUNT_URL") or ACCOUNT_URL).strip().rstrip("/")
    host = urlsplit(url).hostname or ""
    return url if host in ("127.0.0.1", "localhost", "::1") else ACCOUNT_URL     # never a door on another machine


def _account(env: Mapping[str, str], method: str, path: str, timeout: float = 30, **kw: Any) -> httpx.Response:
    secret = account_secret(env)
    if not secret:
        raise SendError("tga_off")
    try:
        with _client(timeout) as c:
            resp = c.request(method, account_url(env) + path, headers={"Authorization": f"Bearer {secret}"}, **kw)
    except httpx.HTTPError as exc:
        raise SendError("tga_unreachable", type(exc).__name__) from None
    if resp.status_code == 401:
        raise SendError("tga_secret")
    if resp.status_code >= 400:
        try:
            said = resp.json()
        except ValueError:
            said = {}
        code = str(said.get("error") or "")
        if code in ("blocked", "not_found", "limit"):
            raise SendError(f"tg_{code}")
        if code == "too_big":
            raise SendError("too_big")
        raise SendError("tga_refused", str(said.get("detail") or f"HTTP {resp.status_code}")[:200])
    return resp


def tga_send(env: Mapping[str, str], chat_id: str, text: str) -> List[str]:
    """Sends a text from the account (in parts); the channel message ids ("tga:<chat>:<id>")."""
    mids: List[str] = []
    for part in split_text(text, TG_MAX):
        ids = _account(env, "POST", "/send", json={"chat": str(chat_id), "text": part}).json().get("ids") or []
        mids += [f"tga:{chat_id}:{i}" for i in ids]
    return mids


def tga_photo(env: Mapping[str, str], chat_id: str, data: bytes = b"", url: str = "", name: str = "picture.jpg") ->         Tuple[List[str], str]:
    """A picture sent as a photo from the account: its ids and its file ref ("<chat>:<id>")."""
    body = {"chat": str(chat_id), "name": name, **({"data": base64.b64encode(data).decode()} if data else {"url": url})}
    ids = _account(env, "POST", "/photo", timeout=120, json=body).json().get("ids") or []
    return [f"tga:{chat_id}:{i}" for i in ids], (f"{chat_id}:{ids[-1]}" if ids else "")


def tga_typing(env: Mapping[str, str], chat_id: str) -> None:
    _account(env, "POST", "/typing", timeout=10, json={"chat": str(chat_id)})


def tga_file(env: Mapping[str, str], ref: str) -> Tuple[bytes, str]:
    """A file a customer sent the account ("<chat>:<message id>"), downloaded by the bridge when asked."""
    if not ACCOUNT_REF.fullmatch(str(ref or "")):
        raise SendError("expired")
    resp = _account(env, "GET", "/file", timeout=120, params={"ref": ref})
    if len(resp.content) > MAX_MEDIA:
        raise SendError("too_big")
    return resp.content, resp.headers.get("Content-Type", "application/octet-stream")


def account_health(env: Mapping[str, str]) -> Dict[str, Any]:
    """The Telegram account's bridge: off (no secret), unreachable, or signed in as @name."""
    def check() -> Dict[str, Any]:
        if not account_secret(env):
            return {"state": "off", "code": "tga_off"}
        me = _account(env, "GET", "/health", timeout=8).json()
        if not me.get("signed_in"):
            return {"state": "bad", "code": "tga_signed_out"}
        return {"state": "ok", "code": "tga_ok", "account": str(me.get("username") or me.get("name") or ""),
                "only": bool(me.get("only"))}
    return _cached(f"tga:{account_url(env)}:{hashlib.sha256(account_secret(env).encode()).hexdigest()[:12]}", 30, check)


# ------------------------------------------------------------------ Instagram (each brand's account)

def ig_accounts(env: Mapping[str, str]) -> List[Dict[str, str]]:
    """Every Instagram account the company answers on: META_BRANDS' brands (their `ig_user_id`, the token in the .env
    key their `ig_token` names, else META_SYSTEM_USER_TOKEN, their `page_id`), else the one account of META_IG_USER_ID
    (brand ""). An account without an id or a token is left out."""
    raw = str(env.get("META_BRANDS") or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    out = []
    if isinstance(data, dict) and data:
        for key, b in data.items():
            if not isinstance(b, dict):
                continue
            token = str(env.get(str(b.get("ig_token") or "META_SYSTEM_USER_TOKEN")) or "").strip()
            out.append({"brand": str(b.get("name") or key)[:60], "ig_user_id": str(b.get("ig_user_id") or "").strip(),
                        "page_id": str(b.get("page_id") or "").strip(), "token": token,
                        "username": str(b.get("instagram") or "").strip().lstrip("@")})
    else:
        out.append({"brand": "", "ig_user_id": str(env.get("META_IG_USER_ID") or "").strip(),
                    "page_id": str(env.get("META_PAGE_ID") or "").strip(),
                    "token": str(env.get("META_SYSTEM_USER_TOKEN") or "").strip(), "username": ""})
    return [a for a in out if a["ig_user_id"] and a["token"]]


def brand_rules(env: Mapping[str, str]) -> Dict[str, Dict[str, Any]]:
    """Each brand's seller settings in META_BRANDS, by the brand's name as the desk keeps it: whether the AI seller
    answers its customers (`seller_ai: false` = silent, the lines kept for staff) and the amoCRM sources its chats come
    through (`amo_sources`: amoCRM gives every connected Instagram account a source id of its own)."""
    raw = str(env.get("META_BRANDS") or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for key, b in (data.items() if isinstance(data, dict) else []):
        if not isinstance(b, dict):
            continue
        listed = b.get("amo_sources")
        items = listed if isinstance(listed, list) else str(listed or "").split(",")
        ai = b.get("seller_ai")
        out[str(b.get("name") or key)[:60]] = {
            "ai": not (ai is False or str(ai).strip().lower() in ("off", "false", "0", "no")),
            "amo_sources": {str(s).strip() for s in items if str(s).strip().isdigit()},
            "accounts": {str(b.get(f) or "").strip() for f in ("ig_user_id", "page_id") if str(b.get(f) or "").strip()}}
    return out


def quiet_brands(env: Mapping[str, str]) -> List[str]:
    """The brands whose customers the AI seller does not answer."""
    return [name for name, rule in brand_rules(env).items() if not rule["ai"]]


def amo_brand(env: Mapping[str, str], source_id: Any) -> str:
    """The brand an amoCRM source belongs to: the one whose META_BRANDS `amo_sources` names it, else the one whose
    Instagram account (ig_user_id, or its page) amoCRM named the source after (amo_learn_sources); "" when none."""
    sid = str(source_id or "").strip()
    if not sid:
        return ""
    rules = brand_rules(env)
    named = next((name for name, rule in rules.items() if sid in rule["amo_sources"]), "")
    if named:
        return named
    with _amo_lock:
        account = _amo_accounts.get(sid, "")
    return next((name for name, rule in rules.items() if account and account in rule["accounts"]), "")


AMO_ACCOUNT = re.compile(r"instagram_business(_comments)?:(\d{5,25})")
AMO_LEARN_SECONDS = 60
_amo_accounts: Dict[str, str] = {}           # amoCRM source id → the Instagram account it is (from Unsorted)
_amo_comments: set = set()                   # amoCRM source ids that are an account's comments, not its Direct
_amo_votes: Dict[str, List[int]] = {}        # source id → [leads seen as Direct, leads seen as comments]
_amo_counted: set = set()                    # leads already counted
_amo_learned = [0.0]


def amo_learn_sources(env: Mapping[str, str]) -> Dict[str, str]:
    """Which Instagram account each amoCRM source is: amoCRM names a chat in Unsorted after its source,
    "instagram_business:<account id>" (comments: "instagram_business_comments:<id>"), so the Unsorted list and its
    leads' source ids (one call each, at most once a minute) teach {source id: account id}, kept for the process's life.
    Read only (GET); never fails."""
    with _amo_lock:
        if time.monotonic() - _amo_learned[0] < AMO_LEARN_SECONDS:
            return dict(_amo_accounts)
        _amo_learned[0] = time.monotonic()
    try:
        data = _amo_get(env, "/api/v4/leads/unsorted?limit=250")
    except SendError:
        return dict(_amo_accounts)
    by_lead: Dict[str, Tuple[str, bool]] = {}
    for u in (data.get("_embedded") or {}).get("unsorted") or []:
        found = AMO_ACCOUNT.search(str(u.get("source_name") or ""))
        for lead in ((u.get("_embedded") or {}).get("leads") or []) if found else []:
            if str(lead.get("id") or "").isdigit():
                by_lead[str(lead["id"])] = (found.group(2), bool(found.group(1)))
    if not by_lead:
        return dict(_amo_accounts)
    query = "&".join(f"filter[id][]={i}" for i in list(by_lead)[:250])
    try:
        leads = _amo_get(env, f"/api/v4/leads?{query}&with=source_id&limit=250")
    except SendError:
        return dict(_amo_accounts)
    with _amo_lock:
        for lead in (leads.get("_embedded") or {}).get("leads") or []:
            lid = str(lead.get("id") or "")
            sid, learned = str(lead.get("source_id") or ""), by_lead.get(lid)
            if sid.isdigit() and learned:
                _amo_accounts[sid] = learned[0]
                if lid not in _amo_counted:
                    _amo_counted.add(lid)
                    _amo_votes.setdefault(sid, [0, 0])[1 if learned[1] else 0] += 1
        for sid, (direct, comments) in _amo_votes.items():   # comments only while nothing says Direct: one odd
            if comments and not direct:                       # lead never makes a Direct source a comments one
                _amo_comments.add(sid)
            else:
                _amo_comments.discard(sid)
        return dict(_amo_accounts)


def amo_comments(env: Mapping[str, str], source_id: Any) -> bool:
    """Whether an amoCRM source is an Instagram account's comments (its lines are comments under a post or an ad),
    learned from Unsorted (amo_learn_sources) when the source is not known yet. Never fails."""
    sid = str(source_id or "").strip()
    if not sid:
        return False
    with _amo_lock:
        known = sid in _amo_accounts
    if not known:
        amo_learn_sources(env)
    with _amo_lock:
        return sid in _amo_comments


def amo_source(env: Mapping[str, str], talk_id: Any = "", lead_id: Any = "") -> str:
    """The amoCRM source a chat came through (one per connected Instagram account or bot): its talk's source_id, else
    its lead's; "" when neither can be read. Read only (GET); never fails."""
    paths = ([f"/api/v4/talks/{talk_id}"] if str(talk_id or "").isdigit() else []) + \
        ([f"/api/v4/leads/{lead_id}?with=source_id"] if str(lead_id or "").isdigit() else [])
    for path in paths:
        try:
            sid = _amo_get(env, path).get("source_id")
        except SendError:
            continue
        if str(sid or "").isdigit():
            return str(sid)
    return ""


OWN_SECONDS = 3600.0
_own: List[Any] = [0.0, set()]              # (when read, the company's own accounts' names)
_own_lock = threading.Lock()


def plain_name(value: Any) -> str:
    """A name as compared: case, spaces and a leading @ left out."""
    return " ".join(str(value or "").split()).casefold().lstrip("@")


def own_names(env: Mapping[str, str]) -> set:
    """The company's own Instagram accounts as a customer's name shows them: each brand's display name and @username
    (Instagram's, read at most hourly; META_BRANDS `instagram` too). A customer with one of these names is the company
    itself — another brand's account writing — and never answered (2026-11-13: two brands' accounts answered each
    other in a loop). Never fails."""
    with _own_lock:
        if _own[1] and time.monotonic() - _own[0] < OWN_SECONDS:
            return set(_own[1])
    names: set = set()
    for a in ig_accounts(env):
        names.add(plain_name(a["username"]))
        host = "https://graph.instagram.com" if a["token"].startswith("IG") else "https://graph.facebook.com"
        try:
            said = _meta(env, "GET", f"{host}/{version(env)}/{a['ig_user_id']}", a["token"], {"fields": "name,username"})
        except SendError:
            continue
        names |= {plain_name(said.get("name")), plain_name(said.get("username"))}
    names.discard("")
    with _own_lock:
        _own[0], _own[1] = time.monotonic(), names
    return set(names)


def ig_account(env: Mapping[str, str], brand: str) -> Optional[Dict[str, str]]:
    return next((a for a in ig_accounts(env) if a["brand"] == (brand or "")), None)


def ig_account_for(env: Mapping[str, str], entry_id: str) -> Optional[Dict[str, str]]:
    """The account a webhook entry is for (its id is the Instagram account's, or its Facebook page's)."""
    return next((a for a in ig_accounts(env) if entry_id and entry_id in (a["ig_user_id"], a["page_id"])), None)


def verify_signature(env: Mapping[str, str], body: bytes, header: str) -> bool:
    """Meta signs every webhook with the app's secret (X-Hub-Signature-256: sha256=<hex>)."""
    secret = str(env.get("META_APP_SECRET") or "").strip()
    if not secret or not (header or "").startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):])


def _meta(env: Mapping[str, str], method: str, url: str, token: str, params: Optional[dict] = None,
          body: Optional[dict] = None) -> Dict[str, Any]:
    try:
        with _client() as c:
            resp = c.request(method, url, params={**(params or {}), "access_token": token}, json=body)
        data = resp.json() if resp.content else {}
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError("ig_unreachable", type(exc).__name__) from None
    if resp.status_code >= 400 or (isinstance(data, dict) and data.get("error")):
        err = (data or {}).get("error") or {}
        message = str(err.get("message") or f"HTTP {resp.status_code}")
        raise ig_reason(f"({err.get('code', '')}) {err.get('error_subcode', '')} {message}".replace(token, "…"))
    return data if isinstance(data, dict) else {}


def ig_reason(error: str) -> SendError:
    e = error.lower()
    if "outside of allowed window" in e or "(10)" in e or "2018278" in e:
        return SendError("ig_window")
    if "no matching user" in e:
        return SendError("ig_no_user")
    return SendError("ig_refused", error)


_page_tokens: Dict[str, Tuple[float, str]] = {}


def _sender(env: Mapping[str, str], account: Dict[str, str]) -> Tuple[str, str]:
    """Where an account's messages are sent from and with which token: an Instagram-login token (IG…) sends as the
    account itself (graph.instagram.com); a Facebook/Business token through the account's Facebook page and its page
    token (graph.facebook.com), kept for an hour."""
    if account["token"].startswith("IG"):
        return f"https://graph.instagram.com/{version(env)}/{account['ig_user_id']}", account["token"]
    if not account["page_id"]:
        raise SendError("ig_no_page")
    hit = _page_tokens.get(account["page_id"])
    if not hit or time.time() - hit[0] > 3600:
        data = _meta(env, "GET", f"https://graph.facebook.com/{version(env)}/{account['page_id']}", account["token"],
                     {"fields": "access_token"})
        if not data.get("access_token"):
            raise SendError("ig_no_page")
        hit = (time.time(), str(data["access_token"]))
        _page_tokens[account["page_id"]] = hit
    return f"https://graph.facebook.com/{version(env)}/{account['page_id']}", hit[1]


def ig_send(env: Mapping[str, str], brand: str, igsid: str, text: str) -> List[str]:
    """A Direct message to a customer (inside Instagram's 24 hours after their last message); the message ids."""
    account = ig_account(env, brand)
    if not account:
        raise SendError("ig_no_token")
    base, token = _sender(env, account)
    mids = []
    for part in split_text(text, IG_MAX_BYTES, utf8_len):
        data = _meta(env, "POST", f"{base}/messages", token, body={"recipient": {"id": igsid}, "message": {"text": part}})
        mids.append(str(data.get("message_id") or ""))
    return [m for m in mids if m]


SEE_MODEL = "google/gemini-3.8-flash"     # the model of the company's voice messages (OPENROUTER_MEDIA_MODEL)
SEE_URL = "https://openrouter.ai/api/v1/chat/completions"
SEE_PROMPT = ("A customer sent this picture to the chat of a company that makes signs and advertising. In Uzbek (Latin "
              "script), in 2 to 4 plain sentences, say exactly what it shows: the thing (a shop's facade, a sign, "
              "letters, a lightbox, a screenshot, a document…), every word written on it exactly as written, colours, "
              "any sizes or measurements shown, and the place. Say only what you see: never a price, never a guess "
              "at what they want.")


def see_picture(env: Mapping[str, str], data: bytes, mime: str) -> str:
    """What a customer's picture shows, in words (Gemini through OpenRouter, the company's OPENROUTER_API_KEY: the
    key and model of its voice messages): the seller reads it with their line and staff see it on the page. "" without
    the key or when it fails — the seller can still look at the picture itself (look_at_picture). Sent for this
    description only, never kept; the key is never in an error."""
    key = str(env.get("OPENROUTER_API_KEY") or "").strip()
    if not key or not data:
        return ""
    body = {"model": str(env.get("OPENROUTER_MEDIA_MODEL") or SEE_MODEL), "temperature": 0, "max_tokens": 400,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": SEE_PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:{mime or 'image/jpeg'};base64,"
                                                          + base64.b64encode(data).decode("ascii")}}]}]}
    try:
        r = httpx.post(SEE_URL, json=body, timeout=60, headers={"Authorization": f"Bearer {key}",
                                                                "X-Title": "Agent Company"})
        said = ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") if r.status_code == 200 else ""
    except (httpx.HTTPError, ValueError, AttributeError, IndexError):
        return ""
    return " ".join(str(said or "").replace("«", "\"").replace("»", "\"").split())[:800]


def ig_photo(env: Mapping[str, str], brand: str, igsid: str, url: str) -> List[str]:
    """A picture in Direct (inside Instagram's 24 hours), by a public https link Meta fetches it from: Instagram takes
    pictures only so. The message ids."""
    if not url.startswith("https://"):
        raise SendError("ig_no_link")
    account = ig_account(env, brand)
    if not account:
        raise SendError("ig_no_token")
    base, token = _sender(env, account)
    data = _meta(env, "POST", f"{base}/messages", token, body={
        "recipient": {"id": igsid}, "message": {"attachment": {"type": "image", "payload": {"url": url}}}})
    mid = str(data.get("message_id") or "")
    return [mid] if mid else []


def ig_profile(env: Mapping[str, str], brand: str, igsid: str) -> Dict[str, str]:
    """The customer's name and username, when Meta gives them (never fails)."""
    account = ig_account(env, brand)
    if not account:
        return {}
    try:
        base, token = _sender(env, account)
        host = base.split(f"/{version(env)}/")[0]
        data = _meta(env, "GET", f"{host}/{version(env)}/{igsid}", token, {"fields": "name,username"})
        return {"name": str(data.get("name") or ""), "username": str(data.get("username") or "")}
    except SendError:
        return {}


def ig_file(url: str) -> Tuple[bytes, str]:
    if not url.startswith("https://"):
        raise SendError("bad_host")
    host = urlparse(url).hostname or ""
    if not host.endswith(IG_HOSTS):
        raise SendError("bad_host")
    return download(url)


# ------------------------------------------------------------------ amoCRM (its webhook in, a lead field + Salesbot out)

def amo_host(env: Mapping[str, str]) -> str:
    """The account's host from AMOCRM_URL (written however a person writes it, as the amocrm connector reads it), or
    "" when it is not an amoCRM or Kommo address: the token is never sent anywhere else."""
    raw = str(env.get("AMOCRM_URL") or "").strip()
    try:
        parts = urlsplit(raw if "://" in raw else "https://" + raw)
        host, port = (parts.hostname or "").lower().rstrip("."), parts.port
    except ValueError:
        return ""
    if host and "." not in host:
        host += ".amocrm.ru"                                       # only the subdomain was given
    if parts.scheme != "https" or port or parts.username or parts.password or not host.endswith(AMO_HOSTS) \
            or host.split(".")[0] in ("", "www"):
        return ""
    return host


def amo_missing(env: Mapping[str, str]) -> List[str]:
    """What the amoCRM chats still need: the account's address and token, the webhook's key, the lead field the
    answer is written to and the Salesbot that sends it."""
    missing = [] if amo_host(env) else ["AMOCRM_URL"]
    missing += [k for k in ("AMOCRM_TOKEN", "AMOCRM_HOOK_KEY") if not str(env.get(k) or "").strip()]
    return missing + [k for k in ("AMOCRM_ANSWER_FIELD", "AMOCRM_ANSWER_BOT") if not amo_id(env.get(k))]


def amo_id(value: Any) -> int:
    text = str(value if value is not None else "").strip()
    return int(text) if text.isdigit() and 0 < len(text) <= 18 else 0


def amo_hook_ok(env: Mapping[str, str], key: str) -> bool:
    """amoCRM does not sign its webhooks: the address it calls carries the company's own key (AMOCRM_HOOK_KEY)."""
    want = str(env.get("AMOCRM_HOOK_KEY") or "").strip()
    return bool(want) and len(want) >= 16 and hmac.compare_digest(str(key or ""), want)


def amo_messages(form: Mapping[str, str]) -> Tuple[str, List[Dict[str, str]]]:
    """An account webhook as amoCRM sends it (a form: account[subdomain], message[add][0][text], …): the
    account's subdomain and the incoming messages, each {id, text, chat_id, talk_id, contact_id, lead_id, origin,
    name, kind, link}: `kind` the attachment's type (voice, audio, picture, video, file, sticker; "" for text) and
    `link` its address (attachment[link]: amoCRM's own hosts only, else "")."""
    rows: Dict[str, Dict[str, str]] = {}
    pattern = re.compile(r"message\[add\]\[(\d{1,4})\]\[(\w+)\](?:\[(\w+)\])?")
    for key, value in form.items():
        m = pattern.fullmatch(key)
        if not m:
            continue
        row = rows.setdefault(m.group(1), {})
        field = m.group(2) if not m.group(3) else f"{m.group(2)}.{m.group(3)}"
        row[field] = str(value)
    out = []
    for _, r in sorted(rows.items(), key=lambda kv: int(kv[0])):
        lead = r.get("element_id", "") if r.get("element_type", "") in ("2", "leads", "lead") else ""
        kind = re.sub(r"[^a-z_]", "", (r.get("attachment.type") or "").lower())[:20]
        if not kind and (r.get("message_type") or "").lower() not in ("", "text"):
            kind = re.sub(r"[^a-z_]", "", r["message_type"].lower())[:20]
        link = r.get("attachment.link", "") if amo_link_ok(r.get("attachment.link", "")) else ""
        out.append({"id": r.get("id", ""), "text": r.get("text", ""), "chat_id": r.get("chat_id", ""),
                    "talk_id": r.get("talk_id", ""), "contact_id": r.get("contact_id", ""), "lead_id": lead,
                    "origin": r.get("origin", ""), "name": r.get("author.name", ""), "kind": kind, "link": link})
    return str(form.get("account[subdomain]") or "").strip().lower(), out


def amo_link_ok(link: Any) -> bool:
    """An attachment's address on amoCRM's own hosts (amojo.amocrm.ru, drive-….amocrm.ru, Kommo), over https."""
    try:
        parts = urlsplit(str(link or ""))
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and not parts.port and not parts.username and host.endswith(AMO_HOSTS)


def amo_file_ok(link: Any) -> bool:
    """The storage amoCRM's file server redirects a chat file to (https, AMO_FILE_HOSTS)."""
    try:
        parts = urlsplit(str(link or ""))
    except ValueError:
        return False
    return parts.scheme == "https" and not parts.port and not parts.username and         (parts.hostname or "").lower().endswith(AMO_FILE_HOSTS)


def amo_download(env: Mapping[str, str], link: str, path: str, limit: int = MAX_MEDIA) -> None:
    """An attachment of an amoCRM chat (a customer's voice message) into `path`. amoCRM's chat link (amojo) answers with
    a redirect to its file server (drive-….amocrm.ru): followed, up to 3 times, only while it stays on amoCRM's own hosts
    (amo_link_ok), and on to the storage amoCRM keeps the file in (AMO_FILE_HOSTS: a signed address, asked without the
    token). Asked without the token first; only when amoCRM refuses that, once more with the account's token, which
    never leaves amoCRM's own hosts."""
    if not amo_link_ok(link):
        raise SendError("bad_host")
    token = str(env.get("AMOCRM_TOKEN") or "").strip()
    for headers in ({}, {"Authorization": f"Bearer {token}"} if token else None):
        if headers is None:
            break
        url, body, refused = link, b"", False
        try:
            with _client(60) as c:
                for _ in range(4):
                    hop = headers if amo_link_ok(url) else {}             # the token only to amoCRM itself
                    with c.stream("GET", url, headers=hop) as resp:
                        if resp.status_code in (301, 302, 303, 307, 308):
                            url = urljoin(url, resp.headers.get("location") or "")
                            if not (amo_link_ok(url) or amo_file_ok(url)):
                                raise SendError("bad_host")
                            continue
                        if resp.status_code in (401, 403) and not headers:
                            refused = True
                            break
                        if resp.status_code >= 400:
                            raise SendError("unreachable", f"HTTP {resp.status_code}")
                        for chunk in resp.iter_bytes():
                            body += chunk
                            if len(body) > limit:
                                raise SendError("too_big")
                        break
                else:
                    raise SendError("unreachable", "too many redirects")
        except httpx.HTTPError as exc:
            raise SendError("unreachable", type(exc).__name__) from None
        if refused:
            continue
        with open(path, "wb") as f:
            f.write(body)
        return
    raise SendError("unreachable", "refused")


def amo_lead_ad(env: Mapping[str, str], lead_id: str) -> str:
    """Which ad a lead came from, as amoCRM's own Meta integration wrote it on the lead (its fields «Meta Ads источник» =
    ADS and «Meta Ads ID объявления», or the same in English): "ad:<the ad's id>", or "" when it did not come from an ad
    or cannot be read. Read only (GET /api/v4/leads/<id>); never fails."""
    host, token = amo_host(env), str(env.get("AMOCRM_TOKEN") or "").strip()
    if not host or not token or not str(lead_id or "").isdigit():
        return ""
    try:
        with _client(15) as c:
            resp = c.get(f"https://{host}/api/v4/leads/{lead_id}", headers={"Authorization": f"Bearer {token}"})
        data = resp.json() if resp.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return ""
    fields: Dict[str, str] = {}
    for f in (data.get("custom_fields_values") or []) if isinstance(data, dict) else []:
        name = str(f.get("field_name") or f.get("field_code") or "").strip().lower()
        values = f.get("values") or []
        if name.startswith("meta ads") and values:
            fields[name] = str(values[0].get("value") or "").strip()
    source = next((v for n, v in fields.items() if "источник" in n or "source" in n), "")
    ad = next((v for n, v in fields.items() if ("объявлен" in n or "ad id" in n)
               and not any(w in n for w in ("групп", "group", "set", "кампани", "campaign", "креатив", "creative"))), "")
    return f"ad:{ad}"[:300] if source.upper() == "ADS" and re.fullmatch(r"\d{1,30}", ad) else ""


def amo_lead_created(env: Mapping[str, str], lead_id: str) -> float:
    """When amoCRM made the lead (Unix seconds; it makes it with a chat's first line), or 0 when it cannot be read.
    Read only (GET /api/v4/leads/<id>); never fails."""
    host, token = amo_host(env), str(env.get("AMOCRM_TOKEN") or "").strip()
    if not host or not token or not str(lead_id or "").isdigit():
        return 0.0
    try:
        with _client(15) as c:
            resp = c.get(f"https://{host}/api/v4/leads/{lead_id}", headers={"Authorization": f"Bearer {token}"})
        data = resp.json() if resp.status_code == 200 else {}
        return float(data.get("created_at") or 0) if isinstance(data, dict) else 0.0
    except (httpx.HTTPError, ValueError, TypeError):
        return 0.0


def _amo(env: Mapping[str, str], method: str, path: str, body: Any) -> None:
    host, token = amo_host(env), str(env.get("AMOCRM_TOKEN") or "").strip()
    if not host or not token:
        raise SendError("amo_no_token")
    try:
        with _client(20) as c:
            resp = c.request(method, f"https://{host}{path}", json=body, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        raise SendError("amo_unreachable", type(exc).__name__) from None
    if resp.status_code in (200, 202, 204):
        return
    try:
        data = resp.json()
    except ValueError:
        data = {}
    said = str(data.get("detail") or data.get("title") or "") if isinstance(data, dict) else ""
    raise SendError("amo_refused", (f"HTTP {resp.status_code}" + (f": {said}" if said else "")).replace(token, "…"))


# A lead's stage, moved by the desk as the conversation goes (the owner's decision, 2026-11-07): each stage the company
# lets the seller move is the id of that stage in its pipeline, AMOCRM_STAGE_<KEY>; a stage without an id is never
# touched. In the pipeline's own order: accepted (the customer left a phone), informed (told about a product), need (their
# need found), offer (prices given), thinking (told everything, their decision awaited). Payment, delivery, won and lost
# are staff's: no key reaches them.
AMO_STAGES = ("accepted", "informed", "need", "offer", "thinking")
AMO_CLOSED = (142, 143)                          # amoCRM's own "won" and "lost" in every pipeline
AMO_PIPELINE_SECONDS = 600
_amo_pipelines: Dict[Tuple[str, int], Tuple[float, Dict[int, Tuple[int, int]]]] = {}
_amo_lock = threading.Lock()


def amo_stage_ids(env: Mapping[str, str]) -> Dict[str, int]:
    """The stages this company lets the seller move a lead to: {stage: its id in amoCRM}."""
    return {s: amo_id(env.get(f"AMOCRM_STAGE_{s.upper()}")) for s in AMO_STAGES if amo_id(env.get(f"AMOCRM_STAGE_{s.upper()}"))}


def _amo_get(env: Mapping[str, str], path: str) -> Dict[str, Any]:
    host, token = amo_host(env), str(env.get("AMOCRM_TOKEN") or "").strip()
    if not host or not token:
        raise SendError("amo_no_token")
    try:
        with _client(20) as c:
            resp = c.get(f"https://{host}{path}", headers={"Authorization": f"Bearer {token}"})
        data = resp.json() if resp.status_code == 200 else None
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError("amo_unreachable", type(exc).__name__) from None
    if not isinstance(data, dict):
        raise SendError("amo_refused", f"HTTP {resp.status_code}")
    return data


def _amo_stages(env: Mapping[str, str], pipeline: int) -> Dict[int, Tuple[int, int]]:
    """A pipeline's stages: {status id: (sort, type)} (type 1 = Unsorted), read at most every 10 minutes."""
    key = (amo_host(env), pipeline)
    with _amo_lock:
        hit = _amo_pipelines.get(key)
        if hit and time.monotonic() - hit[0] < AMO_PIPELINE_SECONDS:
            return hit[1]
    data = _amo_get(env, f"/api/v4/leads/pipelines/{pipeline}")
    stages = {int(s["id"]): (int(s.get("sort") or 0), int(s.get("type") or 0))
              for s in (data.get("_embedded") or {}).get("statuses") or [] if str(s.get("id") or "").isdigit()}
    with _amo_lock:
        _amo_pipelines[key] = (time.monotonic(), stages)
    return stages


def _amo_order(env: Mapping[str, str], pipeline: int) -> Dict[int, int]:
    """A pipeline's stages and their order ({status id: sort})."""
    return {k: v[0] for k, v in _amo_stages(env, pipeline).items()}


def amo_move_lead(env: Mapping[str, str], lead_id: Any, stage: str) -> str:
    """Move the lead forward to the company's stage for `stage` (AMOCRM_STAGE_<STAGE>). Only forward, in its own
    pipeline; never out of won or lost; a lead staff put further stays where it is. What happened: "moved", "already"
    (there or further), "closed", "other_pipeline", "off" (no id for that stage) or "no_lead". A lead still in Unsorted
    is accepted by the move, which is what the first stage means. Raises SendError when amoCRM cannot be read or
    refuses."""
    target = amo_stage_ids(env).get(stage)
    if not target:
        return "off"
    lead = amo_id(lead_id)
    if not lead:
        return "no_lead"
    data = _amo_get(env, f"/api/v4/leads/{lead}")
    status, pipeline = int(data.get("status_id") or 0), int(data.get("pipeline_id") or 0)
    if status in AMO_CLOSED or data.get("closed_at"):
        return "closed"
    order = _amo_order(env, pipeline) if pipeline else {}
    if target not in order:
        return "other_pipeline"
    if status == target or order.get(status, 0) >= order[target]:
        return "already"
    _amo(env, "PATCH", f"/api/v4/leads/{lead}", {"status_id": target, "pipeline_id": pipeline})
    return "moved"


AMO_LOST = 143              # amoCRM's own "closed, not won" stage («Закрыто и не реализовано»), in every pipeline


def amo_close_lead(env: Mapping[str, str], lead_id: Any) -> str:
    """Close the lead as not sold (AMO_LOST) in its own pipeline: the seller's evening rule (the owner, 2026-11-14: a
    customer silent after the evening question until the next evening did not buy). What happened: "closed", "already"
    (won or lost already) or "no_lead". A lead still in Unsorted is accepted by the write, then closed. Raises SendError
    when amoCRM cannot be read or refuses."""
    lead = amo_id(lead_id)
    if not lead:
        return "no_lead"
    data = _amo_get(env, f"/api/v4/leads/{lead}")
    status, pipeline = int(data.get("status_id") or 0), int(data.get("pipeline_id") or 0)
    if status in AMO_CLOSED or data.get("closed_at"):
        return "already"
    _amo(env, "PATCH", f"/api/v4/leads/{lead}", {"status_id": AMO_LOST, **({"pipeline_id": pipeline} if pipeline else {})})
    return "closed"


AMO_RETURN_HOURS = 24.0     # a lead won or lost at least this long ago: whoever writes on it again is a returning customer


def amo_lead_past(env: Mapping[str, str], lead_id: Any, stage: str) -> bool:
    """Whether staff took the lead past the company's stage for `stage` (further in its pipeline, or won or lost): the
    seller works a lead only up to "need" (the owner's rule, 2026-11-10); the rest is staff's. A lead won or lost
    AMO_RETURN_HOURS or more ago is not: amoCRM puts a returning customer's new chat on their old closed lead, and the
    seller answers them (the owner, 2026-11-13: «Ha, javob bersin»); one closed lately stays staff's (they may still be
    finishing). False when that stage has no id, the lead is unknown or in another pipeline. Raises SendError when
    amoCRM cannot be read."""
    target, lead = amo_stage_ids(env).get(stage), amo_id(lead_id)
    if not target or not lead:
        return False
    data = _amo_get(env, f"/api/v4/leads/{lead}")
    status, pipeline = int(data.get("status_id") or 0), int(data.get("pipeline_id") or 0)
    if status in AMO_CLOSED or data.get("closed_at"):
        closed = int(data.get("closed_at") or 0)
        return not closed or time.time() - closed < AMO_RETURN_HOURS * 3600
    order = _amo_order(env, pipeline) if pipeline else {}
    return target in order and status in order and order[status] > order[target]


def amo_task_users(env: Mapping[str, str]) -> List[int]:
    """AMOCRM_TASK_USERS: the amoCRM users the seller's tasks go to in turn (a → b → c → a), ids in their order."""
    out: List[int] = []
    for part in re.split(r"[\s,;]+", str(env.get("AMOCRM_TASK_USERS") or "")):
        uid = amo_id(part)
        if uid and uid not in out:
            out.append(uid)
    return out


_amo_users: Dict[Tuple[str, int], str] = {}


def amo_user_name(env: Mapping[str, str], user_id: Any) -> str:
    """An amoCRM user's name (who a hand-over went to, shown as "taken by"), read once; "" when it cannot be read."""
    uid = amo_id(user_id)
    if not uid:
        return ""
    key = (amo_host(env), uid)
    if key not in _amo_users:
        try:
            _amo_users[key] = str(_amo_get(env, f"/api/v4/users/{uid}").get("name") or "").strip()[:60]
        except SendError:
            return ""
    return _amo_users[key]


def amo_task(env: Mapping[str, str], lead_id: Any, contact_id: Any, text: str, responsible: Any = 0) -> str:
    """A task in amoCRM for the people who answer this customer ("talk to this customer: …"), due in
    AMOCRM_TASK_MINUTES, given to `responsible` (whose turn it is: AMOCRM_TASK_USERS), else the lead's responsible user,
    else the contact's (a lead still in Unsorted has nobody: amoCRM gives such a task to the token's owner). On the lead; on the contact while the lead is still in Unsorted (a write to such a lead accepts it, seen
    2026-11-06: accepting is staff's or the stage rule's). A `responsible` given also becomes the contact's and, out of
    Unsorted, the deal's responsible user, so a manager who sees only her own deals can open them; the task opens with a
    link to its card. Returns where it went ("leads" or "contacts"); raises SendError when amoCRM cannot be reached or
    refuses."""
    lead, contact = amo_id(lead_id), amo_id(contact_id)
    if not lead and not contact:
        raise SendError("amo_no_contact")
    given = amo_id(responsible)
    entity, eid, responsible = "contacts", contact, given
    if lead:
        data = _amo_get(env, f"/api/v4/leads/{lead}")
        responsible = responsible or amo_id(data.get("responsible_user_id"))
        pipeline, status = int(data.get("pipeline_id") or 0), int(data.get("status_id") or 0)
        unsorted = bool(pipeline) and _amo_stages(env, pipeline).get(status, (0, 0))[1] == 1
        if not unsorted or not contact:
            entity, eid = "leads", lead
    if not responsible and contact:
        try:
            responsible = amo_id(_amo_get(env, f"/api/v4/contacts/{contact}").get("responsible_user_id"))
        except SendError:
            responsible = 0                                       # who it goes to is not worth losing the task
    if given:
        # the manager whose turn it is gets the customer too (the owner, 2026-11-13): a manager who may see only her own
        # deals could not open the task's deal nor its chat. The deal only out of Unsorted (a write there accepts it);
        # a refusal never costs the task.
        for kind, eid_ in ((("leads", lead),) if entity == "leads" else ()) + ((("contacts", contact),) if contact else ()):
            try:
                _amo(env, "PATCH", f"/api/v4/{kind}/{eid_}", {"responsible_user_id": given})
            except SendError:
                pass
    # the card the task is on — the one the manager can open, with the customer's chat — as a link at the task's START
    # (the owner, 2026-11-13: the task list shows only a text's first lines)
    card = f"https://{amo_host(env)}/{entity}/detail/{eid}" if amo_host(env) else ""
    said = " ".join(str(text or "").split())[:1800]
    task: Dict[str, Any] = {"text": f"Chat: {card}\n{said}" if card else said, "entity_id": eid, "entity_type": entity,
                            "task_type_id": 1, "complete_till": int(time.time() + number(env, "AMOCRM_TASK_MINUTES") * 60)}
    if responsible:
        task["responsible_user_id"] = responsible
    _amo(env, "POST", "/api/v4/tasks", [task])
    return entity


def amo_sent_since(env: Mapping[str, str], contact_id: Any, since: int, lead_id: Any = "") -> Optional[bool]:
    """Whether amoCRM shows a message sent to this customer's chat since `since` (unix seconds): an event
    `outgoing_chat_message` (the Salesbot's, or staff's) on the contact or on its lead — amoCRM files it under either
    (on the lead since 2026-11-13 13:10, when the check read only the contact and called sent answers unsent). False when
    neither has one (amoCRM answers 204); None when amoCRM cannot be read, so nothing is said either way. Read only."""
    unread = False
    for entity, eid in (("contact", amo_id(contact_id)), ("lead", amo_id(lead_id))):
        if not eid:
            continue
        try:
            data = _amo_get(env, f"/api/v4/events?filter[type]=outgoing_chat_message&filter[entity]={entity}"
                                 f"&filter[entity_id]={eid}&filter[created_at][from]={int(since)}&limit=5")
        except SendError as exc:
            if not (exc.code == "amo_refused" and "204" in exc.detail):
                unread = True
            continue
        if (data.get("_embedded") or {}).get("events"):
            return True
    if not amo_id(contact_id) and not amo_id(lead_id):
        return None
    return None if unread else False


def amo_phone(phone: Any) -> str:
    """A phone as amoCRM keeps it: +998 and its 9 digits for an Uzbek number, else as written ("" when it is no phone)."""
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    return str(phone or "").strip()[:40] if 9 <= len(digits) <= 15 else ""


def amo_contact_fill(env: Mapping[str, str], contact_id: Any, phone: Any = "", name: Any = "") -> str:
    """What a customer gave the seller, on their amoCRM contact card (the owner, 2026-11-16: «nomerni olganidan keyin
    … contact kartochkasiga yozib qo'ya oladimi» — the phone and the name): the phone added to the card's Phone field
    (field_code PHONE, as a mobile) beside the numbers it has, never twice (the last 9 digits compared); the card's
    name made the name they gave. Only the contact: a write to a lead in Unsorted accepts it (seen 2026-11-06).
    "filled", or "same" when the card already says it all; raises SendError when amoCRM refuses or cannot be reached."""
    contact = amo_id(contact_id)
    if not contact:
        raise SendError("amo_no_contact")
    card = _amo_get(env, f"/api/v4/contacts/{contact}")
    body: Dict[str, Any] = {}
    name = " ".join(str(name or "").split())[:200]
    if name and name != str(card.get("name") or "").strip():
        body["name"] = name
    number = amo_phone(phone)
    if number:
        field = next((f for f in card.get("custom_fields_values") or [] if f.get("field_code") == "PHONE"), {})
        have = [v for v in field.get("values") or [] if str(v.get("value") or "").strip()]
        tail = re.sub(r"\D", "", number)[-9:]
        if not any(re.sub(r"\D", "", str(v["value"]))[-9:] == tail for v in have):
            kept = [{"value": str(v["value"]), **({"enum_code": v["enum_code"]} if v.get("enum_code") else {})}
                    for v in have]
            body["custom_fields_values"] = [{"field_code": "PHONE", "values": kept + [{"value": number, "enum_code": "MOB"}]}]
    if not body:
        return "same"
    _amo(env, "PATCH", f"/api/v4/contacts/{contact}", body)
    return "filled"


def amo_send(env: Mapping[str, str], contact_id: str, text: str) -> None:
    """The answer to this amoCRM contact: written into the contact's text area AMOCRM_ANSWER_FIELD, then the Salesbot
    AMOCRM_ANSWER_BOT is run on the contact; its one step sends {{contact.cf.<field>}} to the chat they wrote in. The
    lead is never touched: writing to a lead in Unsorted makes amoCRM accept it (seen 2026-11-06)."""
    field, bot, contact = amo_id(env.get("AMOCRM_ANSWER_FIELD")), amo_id(env.get("AMOCRM_ANSWER_BOT")), amo_id(contact_id)
    if not field or not bot:
        raise SendError("amo_no_bot")
    if not contact:
        raise SendError("amo_no_contact")
    _amo(env, "PATCH", f"/api/v4/contacts/{contact}",
         {"custom_fields_values": [{"field_id": field, "values": [{"value": text[:AMO_MAX_TEXT]}]}]})
    _amo(env, "POST", "/api/v4/bots/run", [{"bot_id": bot, "entity_id": contact, "entity_type": AMO_CONTACT}])


def download(url: str, limit: int = MAX_MEDIA) -> Tuple[bytes, str]:
    try:
        with _client(60) as c, c.stream("GET", url) as resp:
            if resp.status_code in (403, 404, 410):
                raise SendError("expired")
            if resp.status_code >= 400:
                raise SendError("unreachable", f"HTTP {resp.status_code}")
            if int(resp.headers.get("Content-Length") or 0) > limit:
                raise SendError("too_big")
            body = b""
            for chunk in resp.iter_bytes():
                body += chunk
                if len(body) > limit:
                    raise SendError("too_big")
            return body, resp.headers.get("Content-Type", "application/octet-stream")
    except httpx.HTTPError as exc:
        raise SendError("unreachable", type(exc).__name__) from None


# ------------------------------------------------------------------ the channels' state (the Status page), cached

_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}


def _cached(key: str, ttl: float, fn: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        value = fn()
    except SendError as exc:
        value = {"state": "bad", "code": exc.code, "detail": exc.detail}
    except Exception as exc:                                       # a check never breaks the page
        value = {"state": "bad", "code": "check_failed", "detail": type(exc).__name__}
    _cache[key] = (time.time(), value)
    return value


def webhook_active(exc: BaseException) -> bool:
    """Telegram refused getUpdates because the bot has a webhook: another program reads it (amoCRM's Telegram source,
    say). Polling cannot take it back without breaking that program, so the desk stops asking."""
    detail = str(getattr(exc, "detail", "") or "").lower()
    return "webhook" in detail and ("getupdates" in detail or "setwebhook" in detail)


def hook_owner(url: str) -> str:
    """Who reads a bot whose webhook is `url`: "amocrm" for amoCRM's (or Kommo's) Telegram source, else its host."""
    host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    if any(host == d or host.endswith("." + d) for d in ("amocrm.com", "amocrm.ru", "kommo.com")):
        return "amocrm"
    return host


def telegram_health(env: Mapping[str, str]) -> Dict[str, Any]:
    def check() -> Dict[str, Any]:
        token = bot_token(env)
        if not token:
            return {"state": "off", "code": "tg_no_token"}
        me = tg_call(token, "getMe")
        hook = tg_call(token, "getWebhookInfo")
        bot = me.get("username", "")
        if hook.get("url") and hook_owner(str(hook["url"])) == "amocrm":
            return {"state": "ok", "code": "tg_in_amocrm", "bot": bot}  # its customers come through amoCRM's chats
        if hook.get("url"):
            return {"state": "bad", "code": "tg_webhook_set", "bot": bot}
        if int(hook.get("pending_update_count") or 0) > 20:
            return {"state": "warn", "code": "tg_backlog", "bot": bot, "pending": hook.get("pending_update_count")}
        return {"state": "ok", "code": "tg_ok", "bot": bot}
    return _cached(f"tg:{hashlib.sha256(bot_token(env).encode()).hexdigest()[:12]}", 60, check)


def webhook_health(env: Mapping[str, str], url: str) -> Dict[str, Any]:
    """Meta must reach the webhook from the internet: a wrong verify token must get our 403."""
    def check() -> Dict[str, Any]:
        if not url:
            return {"state": "off", "code": "ig_no_public_url"}
        probe = url + "?" + urlencode({"hub.mode": "subscribe", "hub.verify_token": "seller-desk-check",
                                       "hub.challenge": "1"})
        try:
            with _client(8) as c:
                resp = c.get(probe)
        except httpx.HTTPError as exc:
            return {"state": "bad", "code": "ig_webhook_unreachable", "detail": type(exc).__name__}
        if resp.status_code == 403:
            return {"state": "ok", "code": "ig_webhook_ok"}
        return {"state": "bad", "code": "ig_webhook_wrong", "detail": f"HTTP {resp.status_code}"}
    return _cached(f"hook:{url}", 300, check)


def subscription_health(env: Mapping[str, str], account: Dict[str, str]) -> Dict[str, Any]:
    """Whether Meta sends this account's messages to the company's app (the page's or account's subscribed fields)."""
    def check() -> Dict[str, Any]:
        base, token = _sender(env, account)
        if account["token"].startswith("IG"):
            data = _meta(env, "GET", f"{base}/subscribed_apps", token, {"fields": "subscribed_fields"})
        else:
            data = _meta(env, "GET", f"{base}/subscribed_apps", token)
        fields = sorted({f for app in data.get("data") or [] for f in app.get("subscribed_fields") or []})
        if "messages" not in fields:
            return {"state": "bad", "code": "ig_not_subscribed", "fields": fields}
        return {"state": "ok", "code": "ig_subscribed", "fields": fields}
    return _cached(f"sub:{account['brand']}:{account['ig_user_id']}", 600, check)


def amocrm_health(env: Mapping[str, str]) -> Dict[str, Any]:
    """amoCRM's chats: off until the webhook's key is given; then every key it needs (nothing is asked of amoCRM
    here: it is the one that calls)."""
    if not str(env.get("AMOCRM_HOOK_KEY") or "").strip():
        return {"state": "off", "code": "amo_off"}
    missing = amo_missing(env)
    if missing:
        return {"state": "bad", "code": "amo_keys_missing", "keys": missing}
    return {"state": "ok", "code": "amo_ready"}
