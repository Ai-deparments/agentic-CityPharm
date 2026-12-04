"""A company's Telegram account (a person's account, not a bot) answered by the company's agents.

Telethon signs in to the account through Telegram's own client API (MTProto; the app's api_id and api_hash come from
my.telegram.org). Every private message someone writes to the account is asked through one of the company's HTTP API
fronts (docs/fronts.md → The HTTP API), one conversation per person (`tg-<their Telegram id>`), and the answer goes
back from the account. The platform is not changed: the front's entry, reach and the company's budget decide who
answers and how.

With the company's OPENROUTER_API_KEY, voice messages are heard (written down word for word) and pictures are
described in words by Google's Gemini through OpenRouter (the same key and model the platform's voice messages use),
and with ffmpeg videos and round videos are watched (a few frames and their sound); the agents get that text.
Without the key they are left to a person, as are stickers and files. What a person
sends one message after another (an album, a photo and then its question) is asked as one question (TG_GATHER_SEC).

    python bridge.py login     once, in a terminal: the account's owner types the phone number, Telegram's code and
                               the two-step password; the session file it writes opens the account: keep it secret
    python bridge.py           answers until stopped
    python bridge.py logout    ends the session in Telegram and deletes the file

Never logs what people wrote or what was answered: chat ids, message ids and outcomes only.
"""
from __future__ import annotations

import asyncio
import base64
import hmac
import html
import io
import logging
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx
from telethon import TelegramClient, errors, events, functions, types
from telethon.tl.types import User

log = logging.getLogger("telegram-account")

SERVICE_IDS = {777000, 42777}          # Telegram's own notifications (login codes) and its service account
MAX_TEXT = 8000                        # what an API front takes in one question


COMPANY_KEYS = {                       # read from the company's own .env (COMPANY_ENV) when not set here
    "TG_API_ID": "TELEGRAM_APP_ID",
    "TG_API_HASH": "TELEGRAM_APP_HASH",
    "AGENTCO_API_KEY": "TELEGRAM_ACCOUNT_API_KEY",     # the key of the API front `telegram-account`
    "OPENROUTER_API_KEY": "OPENROUTER_API_KEY",        # the company's key for voice messages: hearing and seeing
    "TELEGRAM_ACCOUNT_SECRET": "TELEGRAM_ACCOUNT_SECRET",   # shared with the seller desk (TG_DESK_URL)
}


def _company_env() -> Dict[str, str]:
    """Only the names above from the company's .env (the platform's format: agentco/envfile.py), so no other
    key of the company ever enters this process."""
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


_COMPANY = _company_env()


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name) or (_COMPANY.get(COMPANY_KEYS[name], "") if name in COMPANY_KEYS else "")
    return (value or default).strip()


def _need(name: str) -> str:
    value = _env(name)
    if not value:
        also = f" or {COMPANY_KEYS[name]} in COMPANY_ENV" if name in COMPANY_KEYS else ""
        sys.exit(f"{name} is not set{also} (see env.example)")
    return value


class Settings:
    def __init__(self) -> None:
        try:
            self.api_id = int(_need("TG_API_ID"))
        except ValueError:
            sys.exit("TG_API_ID is a number (my.telegram.org → API development tools)")
        self.api_hash = _need("TG_API_HASH")
        self.session = _env("TG_SESSION", "/data/account")
        self.api_url = _env("AGENTCO_API_URL", "http://127.0.0.1:8300").rstrip("/")
        # the seller desk instead of an API front: the account is one of its channels (TG_DESK_URL)
        self.desk_url = _env("TG_DESK_URL")
        self.secret = _env("TELEGRAM_ACCOUNT_SECRET")
        self.door_port = int(_env("TG_ACCOUNT_PORT", "8395"))
        self.api_key = _env("AGENTCO_API_KEY")
        self.agent = _env("AGENTCO_AGENT") or None
        self.skip_contacts = _env("TG_SKIP_CONTACTS", "0") == "1"
        self.ignore = {int(x) for x in re.split(r"[,\s]+", _env("TG_IGNORE")) if x.isdigit()}
        # only these people are answered (usernames or ids), e.g. while testing; empty = everyone
        self.only = {x.lstrip("@").lower() for x in re.split(r"[,\s]+", _env("TG_ONLY")) if x.lstrip("@")}
        self.pause = timedelta(minutes=float(_env("TG_PAUSE_AFTER_HUMAN_MIN", "30")))
        self.max_age = timedelta(minutes=float(_env("TG_MAX_AGE_MIN", "60")))
        self.concurrency = max(1, int(_env("TG_CONCURRENCY", "4")))
        self.timeout = float(_env("AGENTCO_TIMEOUT", "600"))
        # what someone sends one message after another, within this many seconds, is asked as one question
        self.gather = max(0.0, float(_env("TG_GATHER_SEC", "5")))
        self.senses_key = _env("OPENROUTER_API_KEY")
        self.senses_model = _env("OPENROUTER_MEDIA_MODEL", SENSES_MODEL)
        self.senses_lang = _env("MEDIA_LANGUAGE", "uz").lower()
        self.voice_max = timedelta(seconds=float(_env("TG_VOICE_MAX_SEC", "300")))
        self.video_max = timedelta(seconds=float(_env("TG_VIDEO_MAX_SEC", "180")))

    @property
    def session_file(self) -> str:
        return self.session if self.session.endswith(".session") else self.session + ".session"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- the same formatting as the platform's own bots
# Copied from agentco/runtime/telegram.py (tg_html, _chunks) so this image needs nothing of the platform.

def _inline(s: str) -> str:
    s = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![*\w])\*(?=[^\s*])([^*]+?)(?<=[^\s*])\*(?![*\w])", r"<i>\1</i>", s)
    return re.sub(r"\[([^\]]+)\]\((https?://[^\s)\"]+)\)", r'<a href="\2">\1</a>', s)


def tg_html(text: str) -> str:
    """Claude writes Markdown; the usual parts become Telegram HTML, everything else is escaped."""
    lines = []
    for line in text.split("\n"):
        if re.match(r"^\s*```", line):
            continue
        line = html.escape(line, quote=False)
        heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)(?:\s+#+)?\s*$", line)
        if heading:
            lines.append("<b>" + heading.group(1).replace("**", "") + "</b>")
            continue
        line = re.sub(r"^(\s*)[-*+]\s+", r"\1• ", line)
        parts = re.split(r"`([^`]+)`", line)
        line = "".join(f"<code>{part}</code>" if i % 2 else _inline(part) for i, part in enumerate(parts))
        lines.append(re.sub(r"\*\*(<code>[^<]*</code>)\*\*", r"\1", line))
    return "\n".join(lines)


def chunks(text: str, limit: int = 3900) -> List[str]:
    """Pieces under Telegram's message limit, cut between lines."""
    pieces: List[str] = []
    cur: List[str] = []
    size = 0
    for line in text.split("\n"):
        while len(line) > limit:
            if cur:
                pieces.append("\n".join(cur))
                cur, size = [], 0
            pieces.append(line[:limit])
            line = line[limit:]
        if cur and size + 1 + len(line) > limit:
            pieces.append("\n".join(cur))
            cur, size = [], 0
        size = size + 1 + len(line) if cur else len(line)
        cur.append(line)
    if cur:
        pieces.append("\n".join(cur))
    return [p for p in pieces if p.strip()]


# ---------------------------------------------------------------- hearing voice messages, seeing pictures
# Google's Gemini through OpenRouter's official API (a chat completion with an audio or an image part), with the
# company's own OPENROUTER_API_KEY: the key and model of its voice messages (marketplace/connectors/openrouter). The same
# block is in services/instagram-direct/bridge.py. Nothing of what is heard or seen is logged or kept.

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
SENSES_MODEL = "google/gemini-3.8-flash"
MAX_MEDIA_BYTES = 20 << 20
MEDIA_REF = re.compile(r"(demo|[A-Za-z0-9_-]{20,40})/[\w.\- ()]{1,120}")   # an answer's media `ref`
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

    async def front(self) -> Dict[str, Any]:
        """This front (id, company, entry): waits while the company is not up yet; stops on a wrong key."""
        warned = False
        while True:
            try:
                r = await self.http.get("/v1/front")
            except httpx.TransportError as exc:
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

    async def media(self, ref: str) -> Optional[bytes]:
        """A picture or video the company made, by the `ref` its answer gave (GET /v1/media/<ref>); None when it
        is gone or too big."""
        if not MEDIA_REF.fullmatch(ref or ""):
            return None
        try:
            r = await self.http.get(f"/v1/media/{ref}")
        except httpx.TransportError as exc:
            log.warning("a made file could not be fetched (%s)", type(exc).__name__)
            return None
        if r.status_code != 200 or not r.content or len(r.content) > MAX_MEDIA_BYTES:
            log.warning("a made file could not be fetched (%s %s)", r.status_code, _error(r) if r.status_code != 200 else "")
            return None
        return r.content


# ---------------------------------------------------------------- the account

GATHER_AT_MOST = 30.0                  # seconds: a person who keeps writing is answered after this at the latest


class Bridge:
    def __init__(self, s: Settings, client: TelegramClient, company: Company, senses: Optional[Senses] = None) -> None:
        self.s, self.client, self.company = s, client, company
        self.senses = senses or Senses("")
        self.slots = asyncio.Semaphore(s.concurrency)
        self.quiet_until: Dict[int, datetime] = {}        # a person answers in this chat: the agents keep quiet
        self.ours: Set[int] = set()                       # ids of the messages this bridge sent
        self.sending: Set[int] = set()                    # chats it is sending to right now
        self.tasks: Set[asyncio.Task] = set()
        self.inbox: Dict[int, List[Any]] = {}             # a chat's messages not asked yet, in order
        self.arrived: Dict[int, Tuple[float, float]] = {} # chat → (first, last) arrival of what is in its inbox
        self.working: Set[int] = set()                    # chats with a worker: their messages are answered in order

    async def incoming(self, event: events.NewMessage.Event) -> None:
        """Taken at once; asked when the person stops writing for TG_GATHER_SEC (a long answer never holds up others)."""
        chat, now = event.chat_id, asyncio.get_running_loop().time()
        if not self.inbox.get(chat):
            self.arrived[chat] = (now, now)
        else:
            self.arrived[chat] = (self.arrived[chat][0], now)
        self.inbox.setdefault(chat, []).append(event)
        if chat not in self.working:
            self.working.add(chat)                        # before the task starts: an eager task may finish at once
            task = asyncio.create_task(self._work(chat))
            if not task.done():
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)

    async def _work(self, chat: int) -> None:
        loop = asyncio.get_running_loop()
        try:
            while self.inbox.get(chat):
                while True:
                    first, last = self.arrived[chat]
                    wait = min(last + self.s.gather, first + max(GATHER_AT_MOST, self.s.gather)) - loop.time()
                    if wait <= 0 or self.s.gather <= 0:
                        break
                    await asyncio.sleep(wait)
                batch = list(self.inbox[chat]) if self.s.gather > 0 else self.inbox[chat][:1]
                del self.inbox[chat][:len(batch)]
                now = loop.time()
                self.arrived[chat] = (now, now)
                try:
                    await self._answer(chat, batch)
                except Exception as exc:                  # one question's failure never stops the account
                    log.error("chat %s: message(s) %s not answered (%s)", chat, ",".join(str(e.id) for e in batch),
                              type(exc).__name__)
        finally:
            self.working.discard(chat)
            self.tasks.discard(asyncio.current_task())    # at once, not only through its done callback
            if not self.inbox.get(chat):
                self.inbox.pop(chat, None)
                self.arrived.pop(chat, None)

    async def outgoing(self, event: events.NewMessage.Event) -> None:
        """A message sent from the account that this bridge did not send: someone (the owner's phone) answers here."""
        chat = event.chat_id
        if event.id in self.ours or chat in self.sending:
            return
        self.quiet_until[chat] = _now() + self.s.pause
        log.info("chat %s: a person wrote from the account; the agents keep quiet here for %s min", chat,
                 int(self.s.pause.total_seconds() // 60))

    def _quiet(self, chat: int) -> bool:
        until = self.quiet_until.get(chat)
        return until is not None and until > _now()

    def _answerable(self, sender: Any) -> bool:
        return answerable(self.s, sender)

    async def _answer(self, chat: int, batch: List[Any]) -> None:
        """One question from what a person sent one after another: their words, what their voice messages say and what
        their pictures show, in the order they were sent."""
        sender = await batch[-1].get_sender()
        if not self._answerable(sender):
            return
        ids = ",".join(str(e.id) for e in batch)
        fresh = [e for e in batch if _now() - e.date <= self.s.max_age]
        if not fresh:
            log.info("chat %s: message(s) %s older than %s min, left to a person", chat, ids,
                     int(self.s.max_age.total_seconds() // 60))
            return
        if self._quiet(chat):
            log.info("chat %s: message(s) %s left to the person answering here", chat, ids)
            return
        peer = await fresh[-1].get_input_chat()
        parts, readable = [], False
        async with self.slots:
            for e in fresh:
                part, ok = await self._read(chat, e)
                if part:
                    parts.append(part)
                readable = readable or ok
        if not readable:
            log.info("chat %s: message(s) %s have nothing the agents can read, left to a person", chat, ids)
            return
        last = fresh[-1]
        async with self.slots:
            async with self.client.action(peer, "typing"):
                reply = await self.company.ask("\n".join(parts), f"tg-{sender.id}", f"tg-{chat}-{last.id}")
        if reply is None:
            return
        if self._quiet(chat):
            log.info("chat %s: a person answered while the agents worked; their answer is not sent", chat)
            return
        await self._send(peer, chat, reply.get("answer") or "", reply.get("media") or [])
        await self.client.send_read_acknowledge(peer, max_id=last.id)
        log.info("chat %s: message(s) %s answered by %s%s", chat, ",".join(str(e.id) for e in fresh),
                 reply.get("agent"), " (replayed)" if reply.get("replayed") else "")

    async def _read(self, chat: int, e: Any) -> Tuple[str, bool]:
        """(the text this message adds to the question, whether the agents can answer it). Voice messages and pictures
        become words when the company has the key; what cannot be read is named, so the agents can say a person will
        look at it, but alone it is left to a person."""
        text = (e.raw_text or "").strip()
        senses, size = self.senses, getattr(e.file, "size", None) or 0

        def joined(*pieces: str) -> str:
            return "\n".join(p for p in pieces if p)

        if e.sticker:
            return text, bool(text)
        seconds = getattr(e.file, "duration", None) or 0
        if e.video or e.video_note or e.gif:
            if not senses.can_watch:
                return joined(senses.other("video"), text), bool(text)
            if seconds > self.s.video_max.total_seconds() or size > MAX_MEDIA_BYTES:
                return joined(senses.label("unseen"), text), True
            data = await e.download_media(file=bytes)
            seen = await senses.watch(data, getattr(e.file, "ext", None) or ".mp4", text) if data else None
            log.info("chat %s: video %s %s", chat, e.id, "watched" if seen else "not watched")
            return joined(f"{senses.label('video')}: {seen}" if seen else senses.label("unseen"), text), True
        if e.voice or e.audio:
            if not senses.on:
                return joined(senses.other("voice"), text), bool(text)
            if seconds > self.s.voice_max.total_seconds() or size > MAX_MEDIA_BYTES:
                return joined(senses.label("deaf"), text), True
            data = await e.download_media(file=bytes)
            said = await senses.hear(data, getattr(e.file, "ext", None) or ".ogg") if data else None
            log.info("chat %s: voice message %s %s", chat, e.id, "heard" if said else "not heard")
            return joined(f"{senses.label('voice')}: {said}" if said else senses.label("deaf"), text), True
        mime = str(getattr(e.file, "mime_type", "") or "")
        if e.photo or (e.document and mime.startswith("image/") and not e.gif):
            if not senses.on:
                return joined(senses.other("photo"), text), bool(text)
            if size > MAX_MEDIA_BYTES:
                return joined(senses.label("blind"), text), True
            data = await e.download_media(file=bytes)
            seen = await senses.see(data, mime if mime.startswith("image/") else "image/jpeg", text) if data else None
            log.info("chat %s: picture %s %s", chat, e.id, "seen" if seen else "not seen")
            return joined(f"{senses.label('image')}: {seen}" if seen else senses.label("blind"), text), True
        if e.geo:
            return joined(senses.other("location"), text), bool(text)
        if e.document:
            return joined(senses.other("file"), text), bool(text)
        return text, bool(text)

    async def _send(self, peer: Any, chat: int, text: str, media: List[Dict[str, str]]) -> None:
        self.sending.add(chat)
        try:
            for piece in [p for para in re.split(r"\n\s*\n", text) for p in chunks(para)]:   # a blank line: a new message
                try:
                    msg = await self.client.send_message(peer, tg_html(piece), parse_mode="html", link_preview=False)
                except errors.BadRequestError:            # markup Telegram refused: plain text
                    msg = await self.client.send_message(peer, piece, parse_mode=None, link_preview=False)
                self.ours.add(msg.id)
            for item in media:
                if item.get("ref"):                       # a file the company made (an image service's bytes)
                    msg = await self._send_made(peer, item)
                    if msg is not None:
                        self.ours.add(msg.id)
                    continue
                url = item.get("url") or ""
                if not url.startswith("https://"):
                    continue
                try:
                    msg = await self.client.send_file(peer, url)
                except (errors.RPCError, ValueError):     # Telegram could not fetch it: the link instead
                    msg = await self.client.send_message(peer, url, parse_mode=None)
                self.ours.add(msg.id)
            if len(self.ours) > 10000:
                self.ours = set(sorted(self.ours)[-1000:])
        finally:
            self.sending.discard(chat)


    async def _send_made(self, peer: Any, item: Dict[str, str]) -> Any:
        """A picture or video the company made, fetched from its API and sent as one (a picture, not a file); None
        when it could not be fetched or Telegram refused it (the answer's text has gone already)."""
        ref = str(item.get("ref") or "")
        data = await self.company.media(ref) if MEDIA_REF.fullmatch(ref) else None
        kind = made_kind(data) if data else None
        if kind is None:
            return None
        f = io.BytesIO(data)
        f.name = ("video" if kind[0] == "video" else "picture") + kind[1]   # Telethon reads the kind from the name
        try:
            return await self.client.send_file(peer, f, supports_streaming=kind[0] == "video")
        except (errors.RPCError, ValueError) as exc:
            log.warning("a made %s was not sent (%s)", kind[0], type(exc).__name__)
            return None


def made_kind(data: bytes) -> Optional[Tuple[str, str]]:
    """("photo" | "video", suffix) from a file's first bytes; None for anything else (never trusted by its name)."""
    head = bytes(data[:16])
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "video", ".mp4"
    if head[:3] == b"\xff\xd8\xff":
        return "photo", ".jpg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "photo", ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "photo", ".webp"
    return None


# ---------------------------------------------------------------- the seller desk (TG_DESK_URL): the desk answers
# With TG_DESK_URL the account is a channel of the company's seller desk (docs/seller-desk.md → The Telegram account):
# every private message a person may get an answer to is handed to the desk in the Bot API's shape (its files named
# "<chat>:<message id>"), and so is a message someone writes from the account by hand; the desk decides who answers
# (its AI switch, staff taking a customer, test mode) and sends through this bridge's door on 127.0.0.1
# (TG_ACCOUNT_PORT): /send, /photo, /typing, /file, /health, behind the shared TELEGRAM_ACCOUNT_SECRET.

MEDIA_KEYS = ("photo", "voice", "audio", "video", "video_note", "document", "sticker", "animation")
MAX_HANDOVER_TRIES = 40                # about 20 minutes of the desk not answering, then the message stays unread


def bot_shape(e: Any, sender: Any, chat: int) -> Dict[str, Any]:
    """A Telethon message as the Bot API's Message the desk reads (desk.telegram/tg_line): its text or caption, its
    file named "<chat>:<id>" (fetched from /file when the desk needs it), a contact's phone, a location."""
    ref = f"{chat}:{e.id}"
    who = {"id": sender.id, "is_bot": False, "first_name": sender.first_name or "", "last_name": sender.last_name or "",
           "username": sender.username or ""}
    if getattr(sender, "lang_code", None):
        who["language_code"] = sender.lang_code
    m: Dict[str, Any] = {"message_id": e.id, "date": int(e.date.timestamp()), "chat": {"id": chat, "type": "private"},
                         "from": who}
    f = e.file
    size = int(getattr(f, "size", 0) or 0)
    seconds = int(getattr(f, "duration", 0) or 0)
    mime = str(getattr(f, "mime_type", "") or "")
    if e.photo or (e.document and mime.startswith("image/") and not e.gif and not e.sticker):
        m["photo"] = [{"file_id": ref, "file_size": size}]
    elif e.voice:
        m["voice"] = {"file_id": ref, "duration": seconds, "mime_type": mime}
    elif e.video_note:
        m["video_note"] = {"file_id": ref, "duration": seconds}
    elif e.audio:
        m["audio"] = {"file_id": ref, "duration": seconds, "mime_type": mime}
    elif e.video or e.gif:
        m["video" if e.video else "animation"] = {"file_id": ref, "duration": seconds}
    elif e.sticker:
        m["sticker"] = {"file_id": ref}
    elif e.document:
        m["document"] = {"file_id": ref, "file_size": size, "mime_type": mime}
    contact = getattr(e, "contact", None)
    if contact is not None and getattr(contact, "phone_number", None):
        m["contact"] = {"phone_number": str(contact.phone_number)}
    if getattr(e, "geo", None) is not None:
        m["location"] = {"latitude": 0, "longitude": 0}                # that one came, never where (not kept)
    text = e.raw_text or ""
    if text:
        m["caption" if any(k in m for k in ("photo", "voice", "video_note", "audio", "video", "animation",
                                            "document")) else "text"] = text
    return m


def answerable(s: Settings, sender: Any) -> bool:
    """A person this account's private chats are answered for: never a bot, Telegram's own accounts, the account
    itself, TG_IGNORE (or, with TG_SKIP_CONTACTS=1, the account's contacts); only TG_ONLY when it is set."""
    if not isinstance(sender, User):
        return False
    if sender.bot or sender.is_self or sender.support or sender.deleted or sender.id in SERVICE_IDS:
        return False
    if sender.id in s.ignore:
        return False
    if s.only:
        names = {str(sender.id)} | {u.lower() for u in [sender.username] + [x.username for x in sender.usernames or []] if u}
        if not names & s.only:
            return False
    return not (s.skip_contacts and sender.contact)


SEND_ERRORS = {"UserIsBlockedError": "blocked", "YouBlockedUserError": "blocked", "PeerIdInvalidError": "not_found",
               "InputUserDeactivatedError": "not_found", "UserDeactivatedError": "not_found",
               "UserDeactivatedBanError": "not_found", "FloodWaitError": "limit", "SlowModeWaitError": "limit",
               "PeerFloodError": "limit"}


class DeskLink:
    """The account as one channel of the seller desk: what comes in is handed over, what the desk says goes out."""

    def __init__(self, s: Settings, client: TelegramClient, http: Optional[httpx.AsyncClient] = None) -> None:
        self.s, self.client = s, client
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10),
                                              headers={"Authorization": f"Bearer {s.secret}"})
        self.ours: Set[int] = set()                       # ids of the messages the desk sent through here
        self.last_in: Dict[int, int] = {}                 # chat → the newest message handed over (read once answered)
        self.me: Any = None

    # ---- in: the desk hears everything first
    async def incoming(self, event: Any) -> None:
        chat = event.chat_id
        sender = await event.get_sender()
        if not answerable(self.s, sender):
            return
        if _now() - event.date > self.s.max_age:
            log.info("chat %s: message %s older than %s min, left to a person", chat, event.id,
                     int(self.s.max_age.total_seconds() // 60))
            return
        if await self.hand_over({"message": bot_shape(event, sender, chat)}, f"chat {chat}: message {event.id}"):
            self.last_in[chat] = max(self.last_in.get(chat, 0), int(event.id))

    async def outgoing(self, event: Any) -> None:
        """Someone wrote from the account by hand (the owner's phone): the desk keeps the seller quiet there. Never a
        chat with a bot (pressing Start in the company's bots from the account is no customer: 2026-11-21)."""
        if event.id in self.ours:
            return
        get_chat = getattr(event, "get_chat", None)
        if get_chat is not None:
            try:
                chat = await get_chat()
            except Exception:  # noqa: BLE001 — not known: handed over as before
                chat = None
            if getattr(chat, "bot", False):
                return
        out: Dict[str, Any] = {"chat": event.chat_id, "message_id": event.id, "text": (event.raw_text or "")[:4000]}
        if getattr(event, "file", None) is not None:          # a voice message, picture, sticker or file sent by hand
            try:
                shape = bot_shape(event, await event.get_sender(), event.chat_id)
                out["media"] = {k: shape[k] for k in MEDIA_KEYS if k in shape}
            except Exception:  # noqa: BLE001 — the words alone then
                pass
        await self.hand_over({"outgoing": out}, f"chat {event.chat_id}: a message written by hand")

    async def hand_over(self, body: Dict[str, Any], what: str) -> bool:
        """POST to the desk until it keeps it (200). 400 = not one of its shapes: dropped; 401 = another secret: the
        bridge stops (it would only lose messages); else tried again for a while, then left unread for a person."""
        delay = 2.0
        for _ in range(MAX_HANDOVER_TRIES):
            try:
                r = await self.http.post(self.s.desk_url, json=body)
            except httpx.TransportError as exc:
                log.warning("%s: the desk does not answer (%s), trying again", what, type(exc).__name__)
            else:
                if r.status_code == 200:
                    return True
                if r.status_code == 400:
                    log.warning("%s: the desk did not take it (400)", what)
                    return False
                if r.status_code == 401:
                    log.error("the desk refused TELEGRAM_ACCOUNT_SECRET: it must be the same in the company's .env")
                    raise SystemExit(2)
                log.warning("%s: the desk answered %s, trying again", what, r.status_code)
            await asyncio.sleep(delay)
            delay = min(delay * 1.5, 60.0)
        log.error("%s: not handed to the desk; left unread for a person", what)
        return False

    # ---- out: the desk's door (127.0.0.1 only, the shared secret)
    def allowed(self, authorization: str) -> bool:
        given = (authorization or "").encode("utf-8")
        return bool(self.s.secret) and hmac.compare_digest(given, f"Bearer {self.s.secret}".encode("utf-8"))

    async def _peer(self, chat: Any) -> Any:
        if not str(chat or "").lstrip("-").isdigit():
            raise LookupError("not_found")
        return await self.client.get_input_entity(int(chat))

    async def answer(self, method: str, path: str, query: Dict[str, str], body: Dict[str, Any],
                     authorization: str) -> Tuple[int, Any, str]:
        """(status, JSON or bytes, content type) for one call to the door."""
        if not self.allowed(authorization):
            return 401, {"error": "secret"}, "application/json"
        try:
            if (method, path) == ("GET", "/health"):
                me = self.me or await self.client.get_me()
                return 200, {"signed_in": me is not None, "username": getattr(me, "username", "") or "",
                             "name": " ".join(x for x in (getattr(me, "first_name", ""), getattr(me, "last_name", ""))
                                              if x), "only": bool(self.s.only)}, "application/json"
            if (method, path) == ("POST", "/send"):
                return 200, await self.send(body), "application/json"
            if (method, path) == ("POST", "/photo"):
                return 200, await self.photo(body), "application/json"
            if (method, path) == ("POST", "/typing"):
                peer = await self._peer(body.get("chat"))
                await self.client(functions.messages.SetTypingRequest(peer=peer, action=types.SendMessageTypingAction()))
                return 200, {"ok": True}, "application/json"
            if (method, path) == ("GET", "/file"):
                data, mime = await self.file(query.get("ref", ""))
                return 200, data, mime
            return 404, {"error": "not_found"}, "application/json"
        except LookupError as exc:
            return 404, {"error": str(exc) or "not_found"}, "application/json"
        except ValueError:                                    # Telethon: an entity it does not know
            return 404, {"error": "not_found"}, "application/json"
        except errors.RPCError as exc:
            code = SEND_ERRORS.get(type(exc).__name__, "refused")
            return (429 if code == "limit" else 400), {"error": code, "detail": type(exc).__name__}, "application/json"

    async def send(self, body: Dict[str, Any]) -> Dict[str, Any]:
        chat, text = body.get("chat"), str(body.get("text") or "")
        if not text.strip():
            raise LookupError("empty")
        peer = await self._peer(chat)
        ids = []
        for piece in chunks(text):
            msg = await self.client.send_message(peer, piece, parse_mode=None, link_preview=False)
            self.ours.add(msg.id)
            ids.append(msg.id)
        await self.read(int(chat), peer)
        return {"ids": ids}

    async def photo(self, body: Dict[str, Any]) -> Dict[str, Any]:
        peer = await self._peer(body.get("chat"))
        if body.get("data"):
            data = base64.b64decode(str(body["data"]), validate=True)
            kind = made_kind(data)
            if kind is None or kind[0] != "photo" or len(data) > MAX_MEDIA_BYTES:
                raise LookupError("not_a_picture")
            f = io.BytesIO(data)
            f.name = "picture" + kind[1]
            msg = await self.client.send_file(peer, f)
        elif str(body.get("url") or "").startswith("https://"):
            msg = await self.client.send_file(peer, str(body["url"]))
        else:
            raise LookupError("not_a_picture")
        self.ours.add(msg.id)
        await self.read(int(body["chat"]), peer)
        return {"ids": [msg.id]}

    async def file(self, ref: str) -> Tuple[bytes, str]:
        chat, _, mid = str(ref or "").partition(":")
        if not mid.isdigit():
            raise LookupError("expired")
        peer = await self._peer(chat)
        msg = await self.client.get_messages(peer, ids=int(mid))
        if msg is None or not msg.media:
            raise LookupError("expired")
        size = int(getattr(msg.file, "size", 0) or 0)
        if size > MAX_MEDIA_BYTES:
            raise LookupError("too_big")
        mime = str(getattr(msg.file, "mime_type", "") or "application/octet-stream")
        if getattr(msg, "sticker", None) and mime in ("application/x-tgsticker", "video/webm"):   # an animated sticker:
            try:                                                                # its picture, a page shows it
                thumb = await msg.download_media(file=bytes, thumb=-1)
            except Exception:  # noqa: BLE001
                thumb = None
            if thumb:
                return thumb, "image/jpeg" if thumb[:3] == b"\xff\xd8\xff" else "image/webp"
        data = await msg.download_media(file=bytes)
        if not data or len(data) > MAX_MEDIA_BYTES:
            raise LookupError("too_big")
        return data, mime

    async def read(self, chat: int, peer: Any) -> None:
        """Marked read once the desk answered there: what it leaves (AI off, staff) stays unread for a person."""
        last = self.last_in.get(chat)
        if last:
            try:
                await self.client.send_read_acknowledge(peer, max_id=last)
            except errors.RPCError:
                pass

    async def serve(self) -> Any:
        """The door on 127.0.0.1:TG_ACCOUNT_PORT (aiohttp)."""
        from aiohttp import web

        async def handle(request: Any) -> Any:
            body: Dict[str, Any] = {}
            if request.method == "POST":
                if (request.content_length or 0) > 3 * MAX_MEDIA_BYTES:
                    return web.json_response({"error": "too_big"}, status=413)
                try:
                    body = await request.json()
                except ValueError:
                    return web.json_response({"error": "bad_json"}, status=400)
                if not isinstance(body, dict):
                    return web.json_response({"error": "bad_json"}, status=400)
            status, out, mime = await self.answer(request.method, request.path, dict(request.query), body,
                                                  request.headers.get("Authorization", ""))
            if isinstance(out, bytes):
                return web.Response(body=out, status=status, content_type=mime.split(";")[0])
            return web.json_response(out, status=status)

        app = web.Application(client_max_size=3 * MAX_MEDIA_BYTES)
        app.router.add_route("*", "/{tail:.*}", handle)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", self.s.door_port)
        await site.start()
        return runner


def _client(s: Settings, **extra: Any) -> TelegramClient:
    return TelegramClient(s.session, s.api_id, s.api_hash, device_model="Agent Company", system_version="Linux",
                          app_version="telegram-account 1", **extra)


async def run(s: Settings) -> None:
    if s.desk_url:
        return await run_desk(s)
    if not s.api_key:
        sys.exit("AGENTCO_API_KEY is not set (see env.example)")
    if not os.path.exists(s.session_file):
        sys.exit("not signed in yet: docker compose run --rm telegram-account login")
    client = _client(s, catch_up=True)                    # messages that came while it was down are answered too
    await client.connect()
    if not await client.is_user_authorized():
        sys.exit("the session no longer opens the account: docker compose run --rm telegram-account login")
    company = Company(s)
    front = await company.front()
    me = await client.get_me()
    senses = Senses(s.senses_key, s.senses_model, s.senses_lang)
    bridge = Bridge(s, client, company, senses)
    client.add_event_handler(bridge.incoming, events.NewMessage(incoming=True, func=lambda e: e.is_private))
    client.add_event_handler(bridge.outgoing, events.NewMessage(outgoing=True, func=lambda e: e.is_private))
    log.info("account id %s answers private messages through the front %s of %s (entry %s%s); voice messages and "
             "pictures: %s", me.id, front.get("id"), front.get("company"), front.get("entry"),
             f", agent {s.agent}" if s.agent else "",
             f"heard and seen by {senses.model}" + ("" if senses.can_watch else " (no ffmpeg: videos "
                                                     "are left to a person)") if senses.on
             else "left to a person (no OPENROUTER_API_KEY)")
    try:
        await client.run_until_disconnected()
    finally:
        await company.http.aclose()
        await senses.close()


async def run_desk(s: Settings) -> None:
    """The account as a channel of the company's seller desk (TG_DESK_URL): no API front, no agents asked here."""
    if not s.secret:
        sys.exit("TELEGRAM_ACCOUNT_SECRET is not set: the same value in the company's .env and here (see env.example)")
    if not os.path.exists(s.session_file):
        sys.exit("not signed in yet: docker compose run --rm telegram-account login")
    client = _client(s, catch_up=True)                    # messages that came while it was down are handed over too
    await client.connect()
    if not await client.is_user_authorized():
        sys.exit("the session no longer opens the account: docker compose run --rm telegram-account login")
    link = DeskLink(s, client)
    link.me = await client.get_me()
    runner = await link.serve()
    client.add_event_handler(link.incoming, events.NewMessage(incoming=True, func=lambda e: e.is_private))
    client.add_event_handler(link.outgoing, events.NewMessage(outgoing=True, func=lambda e: e.is_private))
    log.info("account id %s is a channel of the seller desk at %s; the desk sends through 127.0.0.1:%s%s",
             link.me.id, s.desk_url, s.door_port, " (TG_ONLY: only some people)" if s.only else "")
    try:
        await client.run_until_disconnected()
    finally:
        await runner.cleanup()
        await link.http.aclose()


async def login(s: Settings) -> None:
    client = _client(s)
    await client.start()                                  # asks the phone, the code and the password right here
    me = await client.get_me()
    os.chmod(s.session_file, 0o600)
    print(f"Signed in as id {me.id}. The session is {s.session_file}: it opens the account, keep it secret.")
    await client.disconnect()


async def logout(s: Settings) -> None:
    client = _client(s)
    await client.connect()
    if await client.is_user_authorized():
        await client.log_out()
    print("Signed out.")


def main(argv: List[str]) -> None:
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for noisy in ("telethon", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    command = argv[1] if len(argv) > 1 else "run"
    work = {"run": run, "login": login, "logout": logout}.get(command)
    if work is None:
        sys.exit("usage: bridge.py [run|login|logout]")
    asyncio.run(work(Settings()))


if __name__ == "__main__":
    main(sys.argv)
