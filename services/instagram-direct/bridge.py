"""A company's Instagram Direct answered by the company's agents, through Meta's official API.

Instagram API with Instagram Login (graph.instagram.com, an "IG…" token) or with Facebook Login (graph.facebook.com, a
Facebook token "EAA…": a system user's from Business settings, with the Instagram account's id in IG_USER_ID; Meta's
newer apps offer only this "Unified Login"; a person's username is then read with the token of the Page linked to the
account, IG_PAGE_ID or found among the token's Pages): Meta sends every message someone writes to the company's
professional account to this service's webhook (HTTPS through Caddy, signed with the app's secret); it is asked through
one of the company's HTTP API fronts (docs/fronts.md → The HTTP API), one conversation per person (`ig-<their
Instagram-scoped id>`), and the answer goes back through the Send API. The platform is not changed: the front's entry,
reach and the company's budget decide who answers and how.

With the company's OPENROUTER_API_KEY, voice messages are heard (written down word for word) and pictures are
described in words by Google's Gemini through OpenRouter (the same key and model the platform's voice messages use),
and with ffmpeg videos and shared reels are watched (a few frames and their sound); the agents get that text.
Without the key they are left to a person, as are files and shared posts. What a
person sends one message after another (several photos, a photo and then its question) is asked as one question
(IG_GATHER_SEC).

    python bridge.py check     the account, its webhook subscription and the company's front, checked once
    python bridge.py           answers until stopped

Never logs what people wrote or what was answered, nor a token: ids and outcomes only.
"""
from __future__ import annotations

import asyncio
import base64
import functools
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple
from urllib.parse import urlsplit

import httpx
from aiohttp import web

log = logging.getLogger("instagram-direct")

GRAPH = "https://graph.instagram.com"
GRAPH_FACEBOOK = "https://graph.facebook.com"   # Instagram API with Facebook Login: the account by its id
MAX_TEXT = 8000                        # what an API front takes in one question
MAX_BYTES = 1000                       # Instagram: "Message text must be UTF-8 and be 1000 bytes or less"
MAX_BODY = 1 << 20                     # a webhook delivery larger than this is refused (413)
REFRESH_EVERY = timedelta(days=7)      # a long-lived token lasts 60 days from its last refresh
REFRESH_RETRY = 6 * 3600               # seconds between attempts while a refresh fails
OWN_ECHO_WINDOW = 20                   # seconds after sending in which an echo without a known id is taken as ours

COMPANY_KEYS = {                       # read from the company's own .env (COMPANY_ENV) when not set here
    "AGENTCO_API_KEY": "INSTAGRAM_DIRECT_API_KEY",     # the key of the API front `instagram-direct`
    "IG_ACCESS_TOKEN": "INSTAGRAM_DIRECT_TOKEN",
    "IG_APP_SECRET": "INSTAGRAM_DIRECT_APP_SECRET",
    "IG_VERIFY_TOKEN": "INSTAGRAM_DIRECT_VERIFY_TOKEN",
    "IG_USER_ID": "META_IG_USER_ID",                   # the Instagram account's id (only with a Facebook token)
    "IG_PAGE_ID": "META_PAGE_ID",                      # the Facebook Page linked to it (only with a Facebook token)
    "OPENROUTER_API_KEY": "OPENROUTER_API_KEY",        # the company's key for voice messages: hearing and seeing
}
PAGE_RETRY = 600                       # seconds before the Page's token is looked for again after it was not found
MEDIA_HOSTS = (".fbsbx.com", ".fbcdn.net", ".cdninstagram.com", ".facebook.com", ".instagram.com")   # Meta's own
ATTACHMENT_KINDS = {"image": "photo", "audio": "voice", "video": "video", "file": "file", "share": "share",
                    "ig_reel": "video", "reel": "video", "story_mention": "share", "ig_post": "share"}


@functools.lru_cache(maxsize=1)
def _company_env() -> Dict[str, str]:
    """Only the names above from the company's .env (the platform's format: agentco/envfile.py), so no other key of
    the company ever enters this process."""
    path = os.environ.get("COMPANY_ENV")
    if not path:
        return {}
    wanted, out = set(COMPANY_KEYS.values()), {}
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError as exc:
        sys.exit(f"COMPANY_ENV: cannot read {path} ({type(exc).__name__})")
    for raw in lines:
        m = re.match(r"^\s*([A-Z_][A-Z0-9_]*)\s*=(.*)$", raw)
        if not m or m.group(1) not in wanted:
            continue
        value = m.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        out[m.group(1)] = value
    return out


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name) or (_company_env().get(COMPANY_KEYS[name], "") if name in COMPANY_KEYS else "")
    return (value or default).strip()


def _split(value: str) -> List[str]:
    return [x for x in re.split(r"[,\s]+", value) if x]


class Settings:
    """`get(name, default)` reads one setting: this process's environment, then COMPANY_ENV (tests pass their own)."""

    def __init__(self, get: Callable[[str, str], str] = _env) -> None:
        self.token = get("IG_ACCESS_TOKEN", "")
        self.app_secrets = _split(get("IG_APP_SECRET", ""))      # one, or both of the app's secrets
        self.verify_token = get("IG_VERIFY_TOKEN", "")
        self.api_url = get("AGENTCO_API_URL", "http://127.0.0.1:8300").rstrip("/")
        self.api_key = get("AGENTCO_API_KEY", "")
        self.agent = get("AGENTCO_AGENT", "") or None
        # which of Meta's two Instagram APIs: a Facebook token ("EAA…") is Facebook Login, reaching the account by its
        # id (IG_USER_ID); any other is Instagram Login, where the account is the token's own (/me)
        self.api = (get("IG_API", "") or ("facebook" if self.token.startswith("EAA") else "instagram")).lower()
        self.ig_user = get("IG_USER_ID", "")
        # the Page linked to the account (optional): with a Facebook token a person's username is read with the Page's
        # own token, which is found among the Pages the token reaches when this is not set
        self.page_id = get("IG_PAGE_ID", "")
        self.version = get("IG_GRAPH_VERSION", "v25.0" if self.api == "facebook" else "v27.0")
        self.listen = get("IG_LISTEN", "127.0.0.1:8350")
        self.path = "/" + get("IG_WEBHOOK_PATH", "/webhook").strip("/")
        self.state = Path(get("IG_STATE", "/data"))
        self.ignore: Set[str] = {x for x in _split(get("IG_IGNORE", "")) if x.isdigit()}
        # only these people are answered (usernames or ids), e.g. while testing; empty = everyone
        self.only: Set[str] = {x.lstrip("@").lower() for x in _split(get("IG_ONLY", "")) if x.lstrip("@")}
        self.pause = timedelta(minutes=float(get("IG_PAUSE_AFTER_HUMAN_MIN", "30")))
        self.max_age = timedelta(minutes=float(get("IG_MAX_AGE_MIN", "60")))
        self.concurrency = max(1, int(get("IG_CONCURRENCY", "4")))
        self.timeout = float(get("AGENTCO_TIMEOUT", "600"))
        # what someone sends one message after another, within this many seconds, is asked as one question
        self.gather = max(0.0, float(get("IG_GATHER_SEC", "5")))
        self.senses_key = get("OPENROUTER_API_KEY", "")
        self.senses_model = get("OPENROUTER_MEDIA_MODEL", "") or SENSES_MODEL
        self.senses_lang = get("MEDIA_LANGUAGE", "uz").lower()
        # this bridge's own https address (the webhook's domain): a picture the company made is handed to Instagram
        # from https://<it>/media/<random name> for a few minutes, as Instagram takes pictures only by a public link
        self.public_url = get("IG_PUBLIC_URL", "").rstrip("/")

    def need(self, *names: str) -> None:
        values = {"IG_ACCESS_TOKEN": self.token, "IG_APP_SECRET": self.app_secrets, "IG_VERIFY_TOKEN": self.verify_token,
                  "AGENTCO_API_KEY": self.api_key}
        for name in names:
            if not values[name]:
                also = f" or {COMPANY_KEYS[name]} in COMPANY_ENV" if name in COMPANY_KEYS else ""
                sys.exit(f"{name} is not set{also} (see env.example)")
        if self.api not in ("facebook", "instagram"):
            sys.exit("IG_API is facebook or instagram")
        if self.api == "facebook" and not self.ig_user.isdigit():
            sys.exit("IG_USER_ID (the Instagram account's id, 1784…; or META_IG_USER_ID in COMPANY_ENV) is needed "
                     "with a Facebook token")

    def address(self) -> tuple:
        host, _, port = self.listen.rpartition(":")
        host = host.strip("[]") or "127.0.0.1"
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if not loopback:
            sys.exit("IG_LISTEN must be on 127.0.0.1: the internet reaches the webhook only through Caddy's HTTPS")
        if not port.isdigit():
            sys.exit("IG_LISTEN is host:port, e.g. 127.0.0.1:8350")
        return host, int(port)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _digest(value: str, n: int = 40) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:n]


# ---------------------------------------------------------------- what Instagram shows: plain text, 1000 bytes a message

def plain(text: str) -> str:
    """Claude writes Markdown; Instagram shows text as typed, so the marks go and the words stay."""
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"^\s*```", line):
            continue
        heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)(?:\s+#+)?\s*$", line)
        if heading:
            line = heading.group(1)
        line = re.sub(r"^(\s*)[-*+]\s+", r"\1• ", line)
        line = re.sub(r"\[([^\]]+)\]\((https?://[^\s)\"]+)\)", r"\1 (\2)", line)
        line = re.sub(r"`([^`]+)`", r"\1", line)
        line = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"\1", line)
        line = re.sub(r"(?<![*\w])\*(?=[^\s*])([^*]+?)(?<=[^\s*])\*(?![*\w])", r"\1", line)
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _size(s: str) -> int:
    return len(s.encode("utf-8"))


def _cut(word: str, limit: int) -> Iterator[str]:
    """A word longer than a message, cut between characters (never inside one)."""
    piece = ""
    for ch in word:
        if _size(piece + ch) > limit:
            yield piece
            piece = ""
        piece += ch
    if piece:
        yield piece


def chunks(text: str, limit: int = MAX_BYTES) -> List[str]:
    """Pieces of at most `limit` UTF-8 bytes, cut between lines, else between words."""
    pieces: List[str] = []
    cur = ""

    def add(part: str, sep: str) -> None:
        nonlocal cur
        if not cur:
            cur = part
        elif _size(cur + sep + part) <= limit:
            cur = cur + sep + part
        else:
            pieces.append(cur)
            cur = part

    for line in text.split("\n"):
        if _size(line) <= limit:
            add(line, "\n")
            continue
        first = True
        for word in line.split(" "):
            for part in ([word] if _size(word) <= limit else list(_cut(word, limit))):
                add(part, "\n" if first else " ")
                first = False
    if cur:
        pieces.append(cur)
    return [p.strip() for p in pieces if p.strip()]


# ---------------------------------------------------------------- Meta's webhook: signed by the app's secret

def signed(body: bytes, header: str, secrets: List[str]) -> bool:
    """X-Hub-Signature-256 is `sha256=` + the HMAC-SHA256 of the body under the app's secret."""
    if not header.startswith("sha256="):
        return False
    got = header[len("sha256="):].strip().lower()
    return any(hmac.compare_digest(hmac.new(s.encode("utf-8"), body, hashlib.sha256).hexdigest(), got)
               for s in secrets)


def messaging(payload: Any) -> Iterator[Dict[str, Any]]:
    """Every `messaging` item of a delivery (Meta sends an object; its examples sometimes wrap it in a list)."""
    for part in payload if isinstance(payload, list) else [payload]:
        if not isinstance(part, dict) or part.get("object") not in (None, "instagram"):
            continue
        for entry in part.get("entry") or []:
            for item in (entry.get("messaging") or []) if isinstance(entry, dict) else []:
                if isinstance(item, dict):
                    yield item


# ---------------------------------------------------------------- the token: refreshed before its 60 days run out

class TokenStore:
    """The token in use. A long-lived token is refreshed every week and the new one kept in IG_STATE/token.json (mode
    600). A token put in the settings that differs from the one the file came from wins: it starts again from it."""

    def __init__(self, path: Path, given: str) -> None:
        self.path = path
        self.source = _digest(given, 16)
        data = self._read()
        if data.get("source") == self.source and data.get("token"):
            self.token = str(data["token"])
            self.refreshed = self._time(data.get("refreshed"))
        else:
            self.token, self.refreshed = given, None
            self._write()

    @staticmethod
    def _time(value: Any) -> Optional[datetime]:
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None

    def _read(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self) -> None:
        data = {"source": self.source, "token": self.token,
                "refreshed": self.refreshed.isoformat() if self.refreshed else None}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, self.path)
        except OSError as exc:
            log.warning("cannot keep the token in %s (%s): a refreshed token is lost at the next start", self.path,
                        type(exc).__name__)

    def due(self) -> bool:
        return self.refreshed is None or _now() - self.refreshed >= REFRESH_EVERY

    def update(self, token: str) -> None:
        self.token, self.refreshed = token, _now()
        self._write()


# ---------------------------------------------------------------- Instagram's Graph API

class GraphError(Exception):
    def __init__(self, status: int, code: Any = None, subcode: Any = None, message: str = "") -> None:
        super().__init__(f"{status} {code}")
        self.status, self.code, self.subcode, self.message = status, code, subcode, message

    @property
    def token_bad(self) -> bool:
        return self.code == 190

    def short(self) -> str:
        sub = f"/{self.subcode}" if self.subcode else ""
        return f"HTTP {self.status}, error {self.code}{sub}: {self.message[:160]}"


class Graph:
    RETRY_CODES = {1, 2, 4, 17, 32, 613}   # Meta's "try again" and rate limits

    def __init__(self, s: Settings, store: TokenStore) -> None:
        self.store = store
        self.facebook = s.api == "facebook"
        self.account = f"/{s.ig_user}" if self.facebook else "/me"    # Facebook Login: the account by its id
        self.ig_user, self.page_id = s.ig_user, s.page_id
        self._page_token: Optional[str] = None            # in memory only, never written or logged
        self._page_looked = -1e9                          # when it was last looked for in vain (monotonic seconds)
        base = GRAPH_FACEBOOK if self.facebook else GRAPH
        self.http = httpx.AsyncClient(base_url=f"{base}/{s.version}", timeout=httpx.Timeout(30, connect=10))

    async def call(self, method: str, path: str, *, params: Optional[Dict[str, str]] = None,
                   body: Optional[Dict[str, Any]] = None, tries: int = 4, token: Optional[str] = None) -> Dict[str, Any]:
        """The answer, or GraphError. Meta's error messages are logged; a URL never is (it may carry a token).
        `token` is another token for this call (the Page's); by default the account's."""
        last = GraphError(0, None, None, "no answer")
        for attempt in range(tries):
            if attempt:
                await asyncio.sleep(min(30, 2 ** attempt * 2))
            try:
                r = await self.http.request(method, path, params=params, json=body,
                                            headers={"Authorization": f"Bearer {token or self.store.token}"})
            except httpx.TransportError as exc:
                last = GraphError(0, None, None, type(exc).__name__)
                continue
            try:
                data = r.json()
            except ValueError:
                data = {}
            if not isinstance(data, dict):
                data = {}
            err = data.get("error") if isinstance(data.get("error"), dict) else None
            if r.status_code == 200 and err is None:
                return data
            err = err or {}
            last = GraphError(r.status_code, err.get("code"), err.get("error_subcode"), str(err.get("message") or ""))
            if r.status_code >= 500 or err.get("code") in self.RETRY_CODES or err.get("is_transient"):
                continue
            raise last
        raise last

    async def me(self) -> Dict[str, Any]:
        return await self.call("GET", self.account, params={"fields": "id,username" if self.facebook else "user_id,username"})

    async def subscribe(self) -> Dict[str, Any]:
        return await self.call("POST", f"{self.account}/subscribed_apps", params={"subscribed_fields": "messages"})

    async def page_token(self) -> Optional[str]:
        """Facebook Login: the token of the Page linked to the account, which alone reads a person's username (with the
        system user's token Meta answers "(#100) The page is not linked to an Instagram account"). The Page is
        IG_PAGE_ID, else the one among the token's Pages whose Instagram account is this one. None with Instagram Login,
        or while it is not found (looked for again after PAGE_RETRY seconds)."""
        if not self.facebook:
            return None
        if self._page_token or time.monotonic() - self._page_looked < PAGE_RETRY:
            return self._page_token
        try:
            if self.page_id:
                data = await self.call("GET", f"/{self.page_id}", params={"fields": "access_token"}, tries=2)
                self._page_token = str(data.get("access_token") or "") or None
            else:
                data = await self.call("GET", "/me/accounts", tries=2, params={
                    "fields": "id,access_token,instagram_business_account{id}", "limit": "100"})
                for page in data.get("data") or []:
                    if isinstance(page, dict) and \
                            str((page.get("instagram_business_account") or {}).get("id") or "") == self.ig_user:
                        self._page_token = str(page.get("access_token") or "") or None
                        break
        except GraphError as exc:
            log.warning("the Page linked to the account did not answer (%s): usernames are not read", exc.short())
        else:
            if not self._page_token:
                log.warning("no Page linked to the account was found with this token: usernames are not read (give the "
                            "system user the Page, or set IG_PAGE_ID)")
        if not self._page_token:
            self._page_looked = time.monotonic()
        return self._page_token

    async def username(self, igsid: str) -> Optional[str]:
        token = await self.page_token()
        try:
            data = await self.call("GET", f"/{igsid}", params={"fields": "username"}, tries=2, token=token)
        except GraphError as exc:
            if token and exc.token_bad:                   # the Page's token no longer works: look for it again
                self._page_token, self._page_looked = None, -1e9
            raise
        return data.get("username")

    async def send_text(self, to: str, text: str) -> Dict[str, Any]:
        return await self.call("POST", f"{self.account}/messages", body={"recipient": {"id": to}, "message": {"text": text}})

    async def send_media(self, to: str, kind: str, url: str) -> Dict[str, Any]:
        return await self.call("POST", f"{self.account}/messages", body={
            "recipient": {"id": to}, "message": {"attachment": {"type": kind, "payload": {"url": url}}}}, tries=2)

    async def refresh(self) -> Dict[str, Any]:
        """A long-lived token at least 24 hours old, valid for 60 days again (GET graph.instagram.com/refresh_access_token)."""
        try:
            r = await self.http.get(f"{GRAPH}/refresh_access_token",
                                    params={"grant_type": "ig_refresh_token", "access_token": self.store.token})
        except httpx.TransportError as exc:
            raise GraphError(0, None, None, type(exc).__name__)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 200 and isinstance(data, dict) and data.get("access_token"):
            return data
        err = (data.get("error") if isinstance(data, dict) else None) or {}
        raise GraphError(r.status_code, err.get("code"), err.get("error_subcode"), str(err.get("message") or ""))


# ---------------------------------------------------------------- hearing voice messages, seeing pictures
# Google's Gemini through OpenRouter's official API (a chat completion with an audio or an image part), with the
# company's own OPENROUTER_API_KEY: the key and model of its voice messages (marketplace/connectors/openrouter). The same
# block is in services/telegram-account/bridge.py. Nothing of what is heard or seen is logged or kept.

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
SENSES_MODEL = "google/gemini-3.8-flash"
MAX_MEDIA_BYTES = 20 << 20
MEDIA_REF = re.compile(r"(demo|[A-Za-z0-9_-]{20,40})/[\w.\- ()]{1,120}")   # an answer's media `ref` (GET /v1/media/<ref>)
MEDIA_PATH = "/media"                  # where a made picture waits for Instagram to fetch it: <public url>/media/<name>
MADE_NAME = re.compile(r"[A-Za-z0-9_-]{32}\.(jpg|png|webp|mp4)")
MADE_TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".mp4": "video/mp4"}
MADE_TTL = 15 * 60                     # seconds a made picture stays there (Meta fetches it while sending)
MADE_KEEP = 20                         # made pictures kept at once, the oldest dropped first


def made_kind(data: bytes) -> Optional[Tuple[str, str]]:
    """("image" | "video", suffix) from a file's first bytes; None for anything else (never trusted by its name)."""
    head = bytes(data[:16])
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "video", ".mp4"
    if head[:3] == b"\xff\xd8\xff":
        return "image", ".jpg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image", ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", ".webp"
    return None
HEAR = ("You transcribe a voice message a customer sent to a company's chat, word for word. Write exactly what is "
        "said, in the language it is said in: Uzbek in the Latin alphabet, Russian in Cyrillic, English as it is; when "
        "the speaker mixes languages, keep the mix. Do not translate, summarize, correct, answer or add anything, and "
        "leave out filler sounds. Return only the words. If nothing can be understood, return nothing.")
SEE = ("A customer sent this picture to a company's chat. The company's assistant cannot see it: describe it for them in "
       "{lang}, in at most 8 short lines. Say what it is (a building's facade, a wall, a shop sign, a logo, a sketch or "
       "drawing, a product, an example found online, a screenshot, a document or receipt, a person, something else); "
       "copy every text that can be read exactly as written; name colours, materials, lighting and style; give sizes "
       "or numbers only when they are written in the picture. Never guess what cannot be seen and never estimate "
       "measurements. Do not copy personal identifiers (card, passport or phone numbers) and do not describe faces: "
       "only say that the picture shows one.")
WATCH = ("A customer sent a short video to a company's chat. You get frames from it in time order, and its sound when it "
         "has any. The company's assistant cannot watch it: describe it for them in {lang}, in at most 8 short lines. Say "
         "what it shows (a shop sign or letters, whether they light up, blink or are partly dark; a facade; a product; "
         "an example found online; something else) and what changes over time; copy every text that can be read exactly "
         "as written; then what is said in it, briefly and in the words used. Never guess what cannot be seen and never "
         "estimate measurements. Do not copy personal identifiers and do not describe faces.")
FRAMES = 4                             # pictures taken from a video, evenly over its length
LANGS = {"uz": "Uzbek (Latin script)", "ru": "Russian", "en": "English"}
LABELS = {
    "uz": {"voice": "[Ovozli xabar, matnga aylantirildi]", "deaf": "[Ovozli xabar: matnga aylantirib bo'lmadi]",
           "image": "[Mijoz rasm yubordi. Rasmda (avtomatik tavsif)]", "blind": "[Rasm: ko'rib bo'lmadi]",
           "video": "[Mijoz video yubordi. Videoda (avtomatik tavsif)]", "unseen": "[Video: ko'rib bo'lmadi]",
           "other": "[Mijoz {what} yubordi: uni menejer ko'radi]"},
    "ru": {"voice": "[Голосовое сообщение, расшифровка]", "deaf": "[Голосовое сообщение: не удалось расшифровать]",
           "image": "[Клиент прислал фото. На фото (автоматическое описание)]", "blind": "[Фото: не удалось посмотреть]",
           "video": "[Клиент прислал видео. На видео (автоматическое описание)]",
           "unseen": "[Видео: не удалось посмотреть]", "other": "[Клиент прислал {what}: его посмотрит менеджер]"},
    "en": {"voice": "[Voice message, transcribed]", "deaf": "[Voice message: could not be transcribed]",
           "image": "[The customer sent a picture. It shows (automatic description)]",
           "blind": "[Picture: could not be seen]",
           "video": "[The customer sent a video. It shows (automatic description)]",
           "unseen": "[Video: could not be seen]", "other": "[The customer sent {what}: a person will look at it]"},
}
OTHER = {"uz": {"video": "video", "file": "fayl", "share": "post yoki reel", "location": "lokatsiya", "photo": "rasm",
                "voice": "ovozli xabar"},
         "ru": {"video": "видео", "file": "файл", "share": "пост или reels", "location": "локацию", "photo": "фото",
                "voice": "голосовое сообщение"},
         "en": {"video": "a video", "file": "a file", "share": "a post or reel", "location": "a location",
                "photo": "a picture", "voice": "a voice message"}}


async def as_mp3(data: bytes, suffix: str) -> Tuple[bytes, str]:
    """(audio, OpenRouter's format name): MP3 made by ffmpeg when the server has it (any recording, a video's sound
    too), else the recording as it is. The temporary files live in a private folder and are gone right after."""
    fmt = {".ogg": "ogg", ".oga": "ogg", ".opus": "ogg", ".mp3": "mp3", ".wav": "wav", ".m4a": "m4a", ".mp4": "m4a",
           ".aac": "aac", ".flac": "flac"}.get(suffix.lower(), "")
    if not shutil.which("ffmpeg"):
        return data, fmt
    with tempfile.TemporaryDirectory(prefix="senses-") as folder:
        src, out = Path(folder) / f"in{suffix or '.bin'}", Path(folder) / "out.mp3"
        src.write_bytes(data)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
            "-b:a", "32k", str(out), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(proc.wait(), 120)
        except asyncio.TimeoutError:
            proc.kill()
            return data, fmt
        if proc.returncode == 0 and out.exists() and out.stat().st_size:
            return out.read_bytes(), "mp3"
    return data, fmt


async def _quietly(*args: str, timeout: float = 120) -> Tuple[int, bytes]:
    """Runs ffmpeg or ffprobe: (exit code, what it printed); -1 when it took too long."""
    proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return -1, b""
    return proc.returncode or 0, out or b""


async def video_parts(data: bytes, suffix: str, frames: int = FRAMES) -> Tuple[List[bytes], Optional[bytes]]:
    """([JPEG frames evenly over the video], its sound as MP3 or None), by ffmpeg in a private folder that is gone
    right after. No ffmpeg, or a file it cannot read: ([], None)."""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return [], None
    with tempfile.TemporaryDirectory(prefix="senses-") as folder:
        src = Path(folder) / f"in{suffix or '.mp4'}"
        src.write_bytes(data)
        code, out = await _quietly("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                   "default=noprint_wrappers=1:nokey=1", str(src), timeout=30)
        try:
            seconds = float(out.decode().strip()) if code == 0 else 0.0
        except ValueError:
            seconds = 0.0
        rate = f"{frames}/{seconds:.3f}" if seconds > 0.5 else "1"
        await _quietly("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf",
                       f"fps={rate},scale='min(640,iw)':-2", "-frames:v", str(frames), "-q:v", "5",
                       str(Path(folder) / "f%02d.jpg"))
        pictures = [f.read_bytes() for f in sorted(Path(folder).glob("f*.jpg")) if f.stat().st_size]
        sound = Path(folder) / "sound.mp3"
        code, _ = await _quietly("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "1",
                                 "-ar", "16000", "-b:a", "32k", str(sound))
        audio = sound.read_bytes() if code == 0 and sound.exists() and sound.stat().st_size > 1000 else None
        return pictures, audio


class Senses:
    """Hearing and seeing for the agents, or neither without a key."""

    def __init__(self, key: str, model: str = SENSES_MODEL, lang: str = "uz", timeout: float = 120.0) -> None:
        self.key, self.model = key, model or SENSES_MODEL
        self.lang = lang if lang in LABELS else "uz"
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10)) if key else None

    @property
    def on(self) -> bool:
        return bool(self.key)

    @property
    def can_watch(self) -> bool:
        """Videos need ffmpeg (and ffprobe) to take frames and sound from them."""
        return self.on and bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

    def label(self, key: str, **values: str) -> str:
        return LABELS[self.lang][key].format(**values)

    def other(self, kind: str) -> str:
        return self.label("other", what=OTHER[self.lang].get(kind, kind))

    async def _ask(self, system: str, parts: List[Dict[str, Any]]) -> Optional[str]:
        if not self.http:
            return None
        body = {"model": self.model, "temperature": 0, "max_tokens": 4000,
                "reasoning": {"effort": "minimal", "exclude": True},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": parts}]}
        try:
            r = await self.http.post(OPENROUTER_URL, json=body,
                                     headers={"Authorization": f"Bearer {self.key}", "X-Title": "Agent Company"})
        except httpx.TransportError as exc:
            log.warning("OpenRouter did not answer (%s)", type(exc).__name__)
            return None
        if r.status_code != 200:
            log.warning("OpenRouter answered %s", r.status_code)
            return None
        try:
            data = r.json()
        except ValueError:
            return None
        if data.get("error"):
            log.warning("OpenRouter refused the request")
            return None
        content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        if isinstance(content, list):
            content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
        return str(content).strip() or None

    async def hear(self, data: bytes, suffix: str) -> Optional[str]:
        audio, fmt = await as_mp3(data, suffix)
        if not fmt:
            return None
        return await self._ask(HEAR, [
            {"type": "text", "text": "Transcribe this voice message."},
            {"type": "input_audio", "input_audio": {"data": base64.b64encode(audio).decode(), "format": fmt}}])

    async def see(self, data: bytes, mime: str, caption: str = "") -> Optional[str]:
        ask = "Describe this picture."
        if caption:
            ask += f" The customer wrote with it: {caption[:500]}"
        url = f"data:{mime or 'image/jpeg'};base64,{base64.b64encode(data).decode()}"
        return await self._ask(SEE.format(lang=LANGS[self.lang]), [
            {"type": "text", "text": ask}, {"type": "image_url", "image_url": {"url": url}}])

    async def watch(self, data: bytes, suffix: str, caption: str = "") -> Optional[str]:
        pictures, audio = await video_parts(data, suffix)
        if not pictures:
            return None
        ask = f"These are {len(pictures)} frames of the video in time order" + (", then its sound." if audio else ".")
        if caption:
            ask += f" The customer wrote with it: {caption[:500]}"
        parts: List[Dict[str, Any]] = [{"type": "text", "text": ask}]
        parts += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(p).decode()}}
                  for p in pictures]
        if audio:
            parts.append({"type": "input_audio", "input_audio": {"data": base64.b64encode(audio).decode(),
                                                                 "format": "mp3"}})
        return await self._ask(WATCH.format(lang=LANGS[self.lang]), parts)

    async def close(self) -> None:
        if self.http:
            await self.http.aclose()


# ---------------------------------------------------------------- the company's HTTP API front

def _error(r: httpx.Response) -> str:
    try:
        return str(r.json().get("error") or "")
    except ValueError:
        return ""


def _retry_after(r: httpx.Response, default: float) -> float:
    try:
        return float(r.headers.get("Retry-After") or default)
    except ValueError:
        return default


class Company:
    def __init__(self, s: Settings) -> None:
        self.s = s
        self.http = httpx.AsyncClient(base_url=s.api_url, headers={"Authorization": f"Bearer {s.api_key}"},
                                      timeout=httpx.Timeout(s.timeout, connect=10))

    async def front(self, wait: bool = True) -> Dict[str, Any]:
        """This front (id, company, entry): waits while the company is not up yet; stops on a wrong key."""
        warned = False
        while True:
            try:
                r = await self.http.get("/v1/front")
            except httpx.TransportError as exc:
                if not wait:
                    sys.exit(f"the company's API at {self.s.api_url} does not answer ({type(exc).__name__})")
                if not warned:
                    log.warning("the company's API at %s does not answer yet (%s): waiting", self.s.api_url,
                                type(exc).__name__)
                    warned = True
                await asyncio.sleep(10)
                continue
            if r.status_code == 401:
                sys.exit("AGENTCO_API_KEY is not this front's key (the company's .env: <FRONT>_API_KEY)")
            if r.status_code == 200:
                return r.json()
            if not wait:
                sys.exit(f"the company's API answered {r.status_code} {_error(r)}")
            log.warning("the company's API answered %s %s: waiting", r.status_code, _error(r))
            await asyncio.sleep(10)

    async def ask(self, text: str, conversation: str, key: str) -> Optional[Dict[str, Any]]:
        """The answer, or None (refused, or the company could not answer). A retry sends the same Idempotency-Key, so
        a question is never paid for twice; a question that failed is tried once more with a new key."""
        body: Dict[str, Any] = {"text": text[:MAX_TEXT], "conversation": conversation}
        if self.s.agent:
            body["agent"] = self.s.agent
        fresh = False
        for _ in range(15):
            try:
                r = await self.http.post("/v1/ask", json=body, headers={"Idempotency-Key": key})
            except httpx.TransportError as exc:           # down, or the answer took longer than the timeout
                log.warning("%s: no answer from the API (%s), asking again", conversation, type(exc).__name__)
                await asyncio.sleep(10)
                continue
            if r.status_code == 200:
                return r.json()
            code = _error(r)
            if r.status_code == 409 and code == "in_progress":
                await asyncio.sleep(10)
                continue
            if r.status_code == 429 and code == "busy":
                await asyncio.sleep(min(60.0, _retry_after(r, 5)))
                continue
            if (r.status_code >= 500 or code == "failed_before") and not fresh:
                fresh, key = True, key + ":again"
                log.warning("%s: the company could not answer (%s %s), trying once more", conversation,
                            r.status_code, code)
                await asyncio.sleep(15)
                continue
            log.warning("%s: refused by the API (%s %s), not answered", conversation, r.status_code, code)
            return None
        log.warning("%s: no answer after many tries, not answered", conversation)
        return None

    async def made(self, ref: str) -> Optional[bytes]:
        """A picture or video the company made, by the `ref` its answer gave (GET /v1/media/<ref>, this front's key);
        None when it is gone, too big or the ref is not one."""
        if not MEDIA_REF.fullmatch(ref or ""):
            return None
        try:
            r = await self.http.get(f"/v1/media/{ref}")
        except httpx.TransportError as exc:
            log.warning("a made file could not be fetched (%s)", type(exc).__name__)
            return None
        if r.status_code != 200 or not r.content or len(r.content) > MAX_MEDIA_BYTES:
            log.warning("a made file could not be fetched (%s %s)", r.status_code,
                        _error(r) if r.status_code != 200 else "empty or too big")
            return None
        return r.content


# ---------------------------------------------------------------- the account's Direct

class _Recent:
    """A bounded set that forgets its oldest entries."""

    def __init__(self, size: int) -> None:
        self.size, self.items = size, OrderedDict()

    def __contains__(self, key: Any) -> bool:
        return key in self.items

    def add(self, key: Any) -> None:
        self.items[key] = True
        self.items.move_to_end(key)
        while len(self.items) > self.size:
            self.items.popitem(last=False)


GATHER_AT_MOST = 30.0                  # seconds: a person who keeps writing is answered after this at the latest
AUDIO_SUFFIX = {"audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".aac", "audio/mpeg": ".mp3",
                "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav", "video/mp4": ".mp4"}


def _suffix(url: str, mime: str) -> str:
    """The file ending a voice message's bytes are read by: from its type, else its address; Instagram sends MP4."""
    if mime in AUDIO_SUFFIX:
        return AUDIO_SUFFIX[mime]
    ext = os.path.splitext(urlsplit(url).path)[1].lower()
    return ext if ext in (".m4a", ".mp4", ".aac", ".mp3", ".ogg", ".oga", ".wav") else ".mp4"


class Bridge:
    def __init__(self, s: Settings, graph: Any, company: Any, account_id: Optional[str] = None,
                 senses: Optional[Senses] = None, fetch: Optional[Callable[[str], Any]] = None) -> None:
        self.s, self.graph, self.company, self.account_id = s, graph, company, account_id
        self.senses = senses or Senses("")
        self.fetch = fetch or self._fetch                 # an attachment's bytes and type (tests pass their own)
        self.inbox: Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any], str]]] = {}   # not asked yet, in order
        self.arrived: Dict[str, Tuple[float, float]] = {}   # chat → (first, last) arrival of what is in its inbox
        self.working: Set[str] = set()                    # chats with a worker: their messages are answered in order
        self.slots = asyncio.Semaphore(s.concurrency)
        self.quiet_until: Dict[str, datetime] = {}        # a person answers in this chat: the agents keep quiet
        self.seen = _Recent(5000)                         # message ids already taken (Meta may deliver twice)
        self.ours = _Recent(5000)                         # ids of the messages this bridge sent
        self.our_texts = _Recent(2000)                    # (chat, digest of a piece) this bridge sent
        self.sending: Set[str] = set()                    # chats it is sending to right now
        self.last_sent: Dict[str, float] = {}             # chat → when this bridge last sent there (monotonic)
        self.names: Dict[str, Optional[str]] = {}         # IGSID → username, for IG_ONLY
        self.tasks: Set[asyncio.Task] = set()
        # made pictures waiting for Instagram to fetch them: name → (bytes, type, until), in memory only
        self.made_files: "OrderedDict[str, Tuple[bytes, str, float]]" = OrderedDict()
        self.warned_public = False

    def made_file(self, name: str) -> Optional[Tuple[bytes, str]]:
        """A made picture by its random name while it is kept (MADE_TTL), for Instagram's fetch; else None."""
        self._drop_old_made()
        if not MADE_NAME.fullmatch(name or ""):
            return None
        kept = self.made_files.get(name)
        return (kept[0], kept[1]) if kept else None

    def _drop_old_made(self) -> None:
        now = time.monotonic()
        for name in [n for n, (_, _, until) in self.made_files.items() if until <= now]:
            self.made_files.pop(name, None)
        while len(self.made_files) > MADE_KEEP:
            self.made_files.popitem(last=False)

    async def _made_url(self, item: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        """(kind, public link) for a picture or video the company made: its bytes fetched from the company's API,
        checked by their first bytes, kept under a random name. None without IG_PUBLIC_URL or for anything else."""
        if not self.s.public_url.startswith("https://"):
            if not self.warned_public:
                self.warned_public = True
                log.warning("a picture the company made was not sent: IG_PUBLIC_URL (this bridge's https address, "
                            "e.g. https://ig.example.uz) is not set")
            return None
        made = getattr(self.company, "made", None)
        data = await made(str(item.get("ref") or "")) if made else None
        kind = made_kind(data) if data else None
        if kind is None:
            log.warning("a made file was not sent: not a picture or a video")
            return None
        name = secrets.token_urlsafe(24) + kind[1]       # 32 characters: never guessed, never the server's path
        self.made_files[name] = (data, MADE_TYPES[kind[1]], time.monotonic() + MADE_TTL)
        self._drop_old_made()
        return kind[0], f"{self.s.public_url}{MEDIA_PATH}/{name}"

    # -- a delivery from Meta: taken at once, answered in the background
    def handle(self, payload: Any) -> int:
        started = 0
        for item in messaging(payload):
            msg = item.get("message")
            if not isinstance(msg, dict):                 # reactions, reads, postbacks …: not questions
                continue
            mid = str(msg.get("mid") or "")
            if not mid or mid in self.seen:
                continue
            self.seen.add(mid)
            if msg.get("is_echo"):
                self._echo(item, msg, mid)
                continue
            task = asyncio.get_running_loop().create_task(self._answer(item, msg, mid))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
            started += 1
        return started

    def _echo(self, item: Dict[str, Any], msg: Dict[str, Any], mid: str) -> None:
        """A message sent from the account. Not one of ours: someone (the owner's phone) answers in this chat."""
        chat = str((item.get("recipient") or {}).get("id") or "")
        if not chat or msg.get("is_self") or mid in self.ours or chat in self.sending:
            return
        text = (msg.get("text") or "").strip()
        if text and (chat, _digest(text)) in self.our_texts:
            return
        if time.monotonic() - self.last_sent.get(chat, -1e9) < OWN_ECHO_WINDOW:
            return
        self.quiet_until[chat] = _now() + self.s.pause
        log.info("chat %s: a person wrote from the account; the agents keep quiet here for %s min", chat,
                 int(self.s.pause.total_seconds() // 60))

    def _quiet(self, chat: str) -> bool:
        until = self.quiet_until.get(chat)
        return until is not None and until > _now()

    async def _listed(self, sender: str) -> bool:
        if sender in self.s.only:
            return True
        if all(x.isdigit() for x in self.s.only):
            return False
        if sender not in self.names:
            try:
                self.names[sender] = await self.graph.username(sender)
            except GraphError as exc:
                log.warning("chat %s: username not found (%s)", sender, exc.short())
                self.names[sender] = None
        name = self.names[sender]
        return bool(name) and name.lower() in self.s.only

    async def _answer(self, item: Dict[str, Any], msg: Dict[str, Any], mid: str) -> None:
        chat = str((item.get("sender") or {}).get("id") or "?")
        try:
            await self._take(item, msg, mid)
        except GraphError as exc:
            self._refused(chat, exc)
        except Exception as exc:                          # one message's failure never stops the account
            log.error("chat %s: a message was not answered (%s)", chat, type(exc).__name__)

    @staticmethod
    def _refused(chat: str, exc: "GraphError") -> None:
        if exc.token_bad:
            log.error("chat %s: not answered: the token no longer works (%s); make a new one (README → token)",
                      chat, exc.short())
        else:
            log.error("chat %s: not answered: Instagram refused (%s)", chat, exc.short())

    async def _take(self, item: Dict[str, Any], msg: Dict[str, Any], mid: str) -> None:
        """A message the agents may answer goes into its chat's inbox; it is asked when the person stops writing for
        IG_GATHER_SEC, together with what they sent just before or after it."""
        sender = str((item.get("sender") or {}).get("id") or "")
        if not sender.isdigit() or sender == self.account_id or msg.get("is_self") or sender in self.s.ignore:
            return
        stamp = item.get("timestamp")
        if isinstance(stamp, (int, float)) and stamp > 0:
            when = datetime.fromtimestamp(stamp / 1000 if stamp > 1e11 else stamp, timezone.utc)
            if _now() - when > self.s.max_age:
                log.info("chat %s: a message older than %s min, left to a person", sender,
                         int(self.s.max_age.total_seconds() // 60))
                return
        text = (msg.get("text") or "").strip()
        if msg.get("is_deleted") or msg.get("is_unsupported") or not (text or msg.get("attachments")):
            log.info("chat %s: a message without text, left to a person", sender)
            return
        if self.s.only and not await self._listed(sender):
            log.info("chat %s: not in IG_ONLY, left to a person", sender)
            return
        now = asyncio.get_running_loop().time()
        self.arrived[sender] = (self.arrived[sender][0] if self.inbox.get(sender) else now, now)
        self.inbox.setdefault(sender, []).append((item, msg, mid))
        if sender not in self.working:
            self.working.add(sender)                      # before the task starts: an eager task may finish at once
            task = asyncio.get_running_loop().create_task(self._work(sender))
            if not task.done():
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)

    async def _work(self, chat: str) -> None:
        loop = asyncio.get_running_loop()
        try:
            while self.inbox.get(chat):
                while self.s.gather > 0:
                    first, last = self.arrived[chat]
                    wait = min(last + self.s.gather, first + max(GATHER_AT_MOST, self.s.gather)) - loop.time()
                    if wait <= 0:
                        break
                    await asyncio.sleep(wait)
                batch = list(self.inbox[chat]) if self.s.gather > 0 else self.inbox[chat][:1]
                del self.inbox[chat][:len(batch)]
                now = loop.time()
                self.arrived[chat] = (now, now)
                try:
                    await self._ask(chat, batch)
                except GraphError as exc:
                    self._refused(chat, exc)
                except Exception as exc:                  # one question's failure never stops the account
                    log.error("chat %s: %s message(s) not answered (%s)", chat, len(batch), type(exc).__name__)
        finally:
            self.working.discard(chat)
            self.tasks.discard(asyncio.current_task())    # at once, not only through its done callback
            if not self.inbox.get(chat):
                self.inbox.pop(chat, None)
                self.arrived.pop(chat, None)

    async def _ask(self, chat: str, batch: List[Tuple[Dict[str, Any], Dict[str, Any], str]]) -> None:
        """One question from what a person sent one after another: their words, what their voice messages say and what
        their pictures show, in the order they were sent."""
        if self._quiet(chat):
            log.info("chat %s: %s message(s) left to the person answering here", chat, len(batch))
            return
        parts, readable = [], False
        async with self.slots:
            for _, msg, _ in batch:
                part, ok = await self._read(chat, msg)
                if part:
                    parts.append(part)
                readable = readable or ok
        if not readable:
            log.info("chat %s: %s message(s) with nothing the agents can read, left to a person", chat, len(batch))
            return
        async with self.slots:
            reply = await self.company.ask("\n".join(parts), f"ig-{chat}", f"ig-{_digest(batch[-1][2])}")
        if reply is None:
            return
        if self._quiet(chat):
            log.info("chat %s: a person answered while the agents worked; their answer is not sent", chat)
            return
        sent = await self._send(chat, reply.get("answer") or "", reply.get("media") or [])
        log.info("chat %s: %s message(s) answered by %s in %s message(s)%s", chat, len(batch), reply.get("agent"), sent,
                 " (replayed)" if reply.get("replayed") else "")

    async def _read(self, chat: str, msg: Dict[str, Any]) -> Tuple[str, bool]:
        """(the text this message adds to the question, whether the agents can answer it). Voice messages and pictures
        become words when the company has the key; what cannot be read is named, so the agents can say a person will
        look at it, but alone it is left to a person."""
        senses, text = self.senses, (msg.get("text") or "").strip()
        parts, readable = [], bool(text)
        for att in msg.get("attachments") or []:
            if not isinstance(att, dict):
                continue
            kind = ATTACHMENT_KINDS.get(str(att.get("type") or ""), "file")
            url = str((att.get("payload") or {}).get("url") or "")
            if kind not in ("photo", "voice", "video") or not senses.on or (kind == "video" and not senses.can_watch):
                parts.append(senses.other(kind))
                continue
            got = await self.fetch(url)
            data, mime = got if got else (None, "")
            if kind == "video":
                seen = await senses.watch(data, _suffix(url, mime) if mime.startswith("video/") else ".mp4", text)                     if data else None
                log.info("chat %s: video %s", chat, "watched" if seen else "not watched")
                parts.append(f"{senses.label('video')}: {seen}" if seen else senses.label("unseen"))
            elif kind == "voice":
                said = await senses.hear(data, _suffix(url, mime)) if data else None
                log.info("chat %s: voice message %s", chat, "heard" if said else "not heard")
                parts.append(f"{senses.label('voice')}: {said}" if said else senses.label("deaf"))
            else:
                seen = await senses.see(data, mime if mime.startswith("image/") else "image/jpeg", text) if data else None
                log.info("chat %s: picture %s", chat, "seen" if seen else "not seen")
                parts.append(f"{senses.label('image')}: {seen}" if seen else senses.label("blind"))
            readable = True
        return "\n".join(p for p in parts + [text] if p), readable

    async def _fetch(self, url: str) -> Optional[Tuple[bytes, str]]:
        """An attachment from Meta's own servers (HTTPS, at most MAX_MEDIA_BYTES), or None."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not any(host.endswith(h) or host == h[1:] for h in MEDIA_HOSTS):
            log.warning("an attachment on %s was not fetched: not one of Meta's hosts", host or "?")
            return None
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10), follow_redirects=False) as http:
                async with http.stream("GET", url) as r:
                    if r.status_code != 200:
                        log.warning("an attachment could not be fetched (HTTP %s)", r.status_code)
                        return None
                    data = bytearray()
                    async for chunk in r.aiter_bytes():
                        data += chunk
                        if len(data) > MAX_MEDIA_BYTES:
                            log.warning("an attachment larger than %s MB was not read", MAX_MEDIA_BYTES >> 20)
                            return None
                    return bytes(data), r.headers.get("content-type", "").split(";")[0].strip().lower()
        except httpx.HTTPError as exc:
            log.warning("an attachment could not be fetched (%s)", type(exc).__name__)
            return None

    async def _send(self, chat: str, text: str, media: List[Dict[str, Any]]) -> int:
        self.sending.add(chat)
        sent = 0
        try:
            for piece in [p for para in re.split(r"\n\s*\n", plain(text)) for p in chunks(para)]:   # blank line: new message
                self.our_texts.add((chat, _digest(piece)))
                res = await self.graph.send_text(chat, piece)
                self.ours.add(str(res.get("message_id") or ""))
                sent += 1
            for item in media:
                if item.get("ref"):                       # a file the company made (an image service's bytes)
                    made = await self._made_url(item)
                    if made is None:
                        continue
                    try:
                        res = await self.graph.send_media(chat, made[0], made[1])
                    except GraphError as exc:             # never the link instead: it lasts minutes only
                        log.warning("chat %s: a made %s was not sent (%s)", chat, made[0], exc.short())
                        continue
                    self.ours.add(str(res.get("message_id") or ""))
                    sent += 1
                    continue
                url = str(item.get("url") or "")
                if not url.startswith("https://"):
                    continue
                kind = "video" if item.get("kind") == "video" else "image"
                try:
                    res = await self.graph.send_media(chat, kind, url)
                except GraphError:                        # Instagram could not take it: the link instead
                    self.our_texts.add((chat, _digest(url)))
                    res = await self.graph.send_text(chat, url)
                self.ours.add(str(res.get("message_id") or ""))
                sent += 1
        finally:
            self.last_sent[chat] = time.monotonic()
            self.sending.discard(chat)
        return sent


# ---------------------------------------------------------------- the webhook

def make_app(s: Settings, bridge: Bridge) -> web.Application:
    app = web.Application(client_max_size=MAX_BODY)
    refused = {"last": 0.0}

    async def verify(request: web.Request) -> web.Response:
        """Meta checks the address once: hub.verify_token must be ours, and hub.challenge goes back."""
        q = request.query
        token = q.get("hub.verify_token", "")
        challenge = q.get("hub.challenge", "")
        if (q.get("hub.mode") == "subscribe" and s.verify_token
                and hmac.compare_digest(token.encode("utf-8"), s.verify_token.encode("utf-8"))
                and re.fullmatch(r"[A-Za-z0-9_-]{1,200}", challenge)):
            log.info("Meta checked the webhook address: verified")
            return web.Response(text=challenge)
        log.warning("a webhook check was refused (hub.verify_token is not IG_VERIFY_TOKEN)")
        return web.Response(status=403, text="forbidden")

    async def receive(request: web.Request) -> web.Response:
        body = await request.read()                       # over MAX_BODY: aiohttp answers 413 itself
        if not signed(body, request.headers.get("X-Hub-Signature-256", ""), s.app_secrets):
            if time.monotonic() - refused["last"] > 60:
                refused["last"] = time.monotonic()
                log.warning("a delivery with a wrong signature was refused (IG_APP_SECRET is not the app's secret?)")
            return web.Response(status=403, text="forbidden")
        try:
            payload = json.loads(body)
        except ValueError:
            return web.Response(status=400, text="bad request")
        bridge.handle(payload)                            # 200 at once: Meta wants it before any slow work
        return web.Response(text="ok")

    async def made(request: web.Request) -> web.Response:
        """A picture the company made, for Instagram to fetch while it is sent; 404 for any other name or later."""
        kept = bridge.made_file(request.match_info.get("name", ""))
        if kept is None:
            return web.Response(status=404, text="not found")
        return web.Response(body=kept[0], content_type=kept[1],
                            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    app.router.add_get(s.path, verify)
    app.router.add_post(s.path, receive)
    app.router.add_get(MEDIA_PATH + "/{name}", made)
    return app


async def keep_token(graph: Graph, store: TokenStore) -> None:
    while True:
        if store.due():
            try:
                data = await graph.refresh()
                store.update(str(data["access_token"]))
                days = int(data.get("expires_in") or 0) // 86400
                log.info("the token was refreshed%s", f": valid for {days} days" if days else "")
            except GraphError as exc:                     # never refreshed yet: most likely under 24 hours old
                level = log.info if store.refreshed is None else log.warning
                level("the token was not refreshed (%s); trying again in %s h (Meta refreshes a token at least "
                      "24 hours old)", exc.short(), REFRESH_RETRY // 3600)
        await asyncio.sleep(REFRESH_RETRY)


async def _account(graph: Graph) -> Dict[str, Any]:
    try:
        return await graph.me()
    except GraphError as exc:
        if exc.token_bad:
            sys.exit(f"the token does not open the account ({exc.short()}): make a new one (README → token)")
        sys.exit(f"Instagram did not answer about the account ({exc.short()})")


async def run(s: Settings) -> None:
    s.need("IG_ACCESS_TOKEN", "IG_APP_SECRET", "IG_VERIFY_TOKEN", "AGENTCO_API_KEY")
    host, port = s.address()
    store = TokenStore(s.state / "token.json", s.token)
    graph = Graph(s, store)
    me = await _account(graph)
    account_id = str(me.get("user_id") or me.get("id") or "")
    try:
        await graph.subscribe()
    except GraphError as exc:
        log.warning("the account was not subscribed to the app's webhook (%s): messages may not arrive", exc.short())
    company = Company(s)
    front = await company.front()
    senses = Senses(s.senses_key, s.senses_model, s.senses_lang)
    bridge = Bridge(s, graph, company, account_id, senses)
    runner = web.AppRunner(make_app(s, bridge), access_log=None)   # no access log: queries carry hub.verify_token
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    log.info("@%s (id %s) answers Instagram Direct through the front %s of %s (entry %s%s; Instagram API with %s "
             "Login); webhook on http://%s:%s%s; voice messages and pictures: %s", me.get("username"), account_id,
             front.get("id"), front.get("company"), front.get("entry"), f", agent {s.agent}" if s.agent else "",
             s.api.capitalize(), host, port, s.path,
             (f"heard and seen by {senses.model}" + ("" if senses.can_watch else " (no ffmpeg: videos are left to a "
                                                                  "person)")) if senses.on
             else "left to a person (no OPENROUTER_API_KEY)")
    # an Instagram Login token lasts 60 days and is refreshed; a Facebook system user's token does not expire
    refresher = asyncio.create_task(keep_token(graph, store)) if s.api == "instagram" else None
    try:
        await asyncio.Event().wait()
    finally:
        if refresher:
            refresher.cancel()
        await runner.cleanup()
        await company.http.aclose()
        await graph.http.aclose()
        await senses.close()


async def check(s: Settings) -> None:
    """What `run` needs, checked once and told plainly; never shows a secret."""
    s.need("IG_ACCESS_TOKEN")
    store = TokenStore(s.state / "token.json", s.token)
    graph = Graph(s, store)
    me = await _account(graph)
    print(f"account:   @{me.get('username')} (id {me.get('user_id') or me.get('id')}), Instagram API with "
          f"{s.api.capitalize()} Login")
    try:
        await graph.subscribe()
        print("webhook:   the account is subscribed to the app's `messages` webhook")
    except GraphError as exc:
        print(f"webhook:   NOT subscribed ({exc.short()})")
    if s.api == "facebook":
        print("token:     a Facebook token (a system user's does not expire): never refreshed here")
        where = f"Page {s.page_id}" if s.page_id else "found among the token's Pages"
        print("usernames: " + (f"read with the Page's token ({where})" if await graph.page_token() else
                               "NOT read: no Page linked to the account (give the system user the Page, or set "
                               "IG_PAGE_ID)"))
    else:
        print("token:     " + (f"refreshed {store.refreshed:%Y-%m-%d}" if store.refreshed else "not refreshed yet") +
              f", kept in {store.path}")
    print("secrets:   IG_APP_SECRET " + ("set" if s.app_secrets else "MISSING") +
          ", IG_VERIFY_TOKEN " + ("set" if s.verify_token else "MISSING"))
    if s.api_key:
        company = Company(s)
        front = await company.front(wait=False)
        print(f"company:   front {front.get('id')} of {front.get('company')}, entry {front.get('entry')}")
        await company.http.aclose()
    else:
        print("company:   AGENTCO_API_KEY MISSING")
    host, port = s.address()
    print(f"listens:   http://{host}:{port}{s.path} (Meta reaches it through Caddy: https://<domain>{s.path})")
    print("pictures:  " + (f"the ones the company makes go to Instagram from {s.public_url}{MEDIA_PATH}/<random name>"
                           if s.public_url.startswith("https://") else
                           "the ones the company makes are NOT sent: IG_PUBLIC_URL (https://<domain>) is not set"))
    await graph.http.aclose()


def main(argv: List[str]) -> None:
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for noisy in ("httpx", "httpcore", "aiohttp.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    command = argv[1] if len(argv) > 1 else "run"
    work = {"run": run, "check": check}.get(command)
    if work is None:
        sys.exit("usage: bridge.py [run|check]")
    try:
        asyncio.run(work(Settings()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main(sys.argv)
