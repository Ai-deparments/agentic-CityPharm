"""Telegram front: a company bot (the main one, or one per department, the CEO, …), working in private chats and groups.

Routing (who may write and who can be reached come from the front's settings, via runtime/api.py)
- Groups (docs/fronts.md → Groups): the bot answers only in a group the company approved (company.yaml `groups:`, the
  Groups page, or a group linked in the setup), and there only that group's department: its head, or the agent it was
  given, and nobody outside the department for anyone, the owner included (a polite refusal names what the group is
  for). A group the company has not seen (the bot was just added, or it writes for the first time) is listed as
  pending: the bot says so once in the group and tells the owner, with a button per department and Block. Pending,
  blocked and left groups get nothing; the bot leaves a blocked one. Updates include `my_chat_member` for this.
- A private chat → the front's entry: the COO on the main bot, the HR head on an HR bot, the CEO on a CEO bot. A message
  nobody was named in goes to the agent whose work it is among those this person may ask (runtime/routing.py: one short
  model call; a follow-up stays with the agent that answered the chat last); unsure, it goes to the entry. In a group
  given a whole department, the same within the department; a group given one agent always gets that agent.
- In groups the bot answers only when mentioned, replied to, or called with /ask; it never reacts to other bots.
- "/yuridik question" (a department, a persona or an agent id; also "/agent yuridik question") goes straight to that
  department's head or that agent, in private chats and groups. /start and /help explain this; `register_commands()`
  puts the departments into Telegram's "/" menu.
- A bare "/ceo" (what the "/" menu sends) switches a private chat to that agent: what follows goes to it, typed or
  spoken, until another is picked or the chat has been quiet for 30 minutes.
- Voice messages go to the agents company.yaml `voice:` lists (docs/voice.md): addressed like text (a caption, the
  switched-to agent, the group's agent), otherwise to the first of them this person may ask. The audio is turned into
  text through CompanyAPI.hear and never kept; the answer starts with what was heard (voice.show_transcript). With
  voice.answer: voice the text is sent first, then the same answer as a voice message (CompanyAPI.speak).
- While the AI works: "typing…" all along and, in a private chat, a live draft of what the agents are doing (Progress:
  Telegram's sendRichMessageDraft — an animated "thinking" block with a live icon, which agent works, which tool it
  uses; else the plain sendMessageDraft text; HRAPP_RICH_DRAFT=off keeps the plain one), replaced by the answer; in a
  group, where drafts do not exist, a ⏳ message.
- A package's chat command (/davomat …) and its buttons (`pkg:<package>:<command>[:arg]`) go through
  CompanyAPI.chat_command: in an approved group only where its `features:` switch the package's feature on, in a private
  chat only for people who may use the bot when the package allows it (and, for someone who holds roles, only when a
  role gives its feature); the reply (with its buttons) is sent here.
- A location shared in a private chat — one-time, or live and then each of its updates (`edited_message`) — goes
  through CompanyAPI.location to the packages that take positions (the attendance check-in), never to an agent; the
  journal keeps no position (`_journaled`) and a live location's updates are not journaled at all. In groups a
  location is ignored.
- Someone whose roles reach no agent (company.yaml `roles:`, e.g. only "Xodim": staff who check in) may use the bot for
  what their roles give: any question to an agent gets a short note of what they can use (CompanyAPI.no_agents_note),
  and /help and their "/" menu list only that.
Identity is per SENDER (people in company.yaml by telegram_id), not per chat, so a group has many known people.
Approvals: the request comes with Approve / Reject buttons (a press is read as "/approve 12" or "/reject 12" typed by
whoever pressed it, with the same checks); typing them works too. It goes to the person who asked when they may decide
it, else to the department's own approvers, each privately (CompanyAPI.approval_audience); only they, "*" and the owner
decide.
Conversations (docs/conversations.md): every question and answer is kept in the chat's conversation with the agent,
which sees the recent ones; /new starts a fresh context. Only the company deletes messages, on the server (/forget
answers so, unless company.yaml lets everyone delete). A request refused because of whom it asked is kept too (status refused), for the
company's flagged_messages view.
Every update is journaled (Inbox) before it is answered: a restart answers what it had not started, tells chats
whose question it was answering, and a repeated delivery is answered once. Not a live location's updates (edited
messages: harmless to lose or repeat), and never a position.
"""

from __future__ import annotations

import html
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Deque, Dict, Iterator, List, Optional

import httpx

from ..files import DOCUMENT_TYPES
from ..setup_text import MESSAGES
from . import attachments

API = "https://api.telegram.org/bot{token}/{method}"
FILE_URL = "https://api.telegram.org/file/bot{token}/{path}"
RESERVED = ("ask", "start", "help", "approve", "reject", "agent", "agents", "to", "invite", "people", "new",
            "forget", "group_approve", "group_block")                    # commands that name nobody
INTERRUPTED_MINUTES = 60        # questions a restart cut off this recently are told to the chat
TYPING_EVERY = 3.0             # "typing…" again this often: Telegram shows it for 5 seconds or less, and a call takes time
SWITCH_SECONDS = 30 * 60        # a chat switched with a bare "/ceo" goes back to its usual entry after this much quiet


BUTTON = re.compile(r"(approve|reject):(\d+)|lang:(uz|ru|en)|grp:(ok|no):(-\d{1,20})(?::([a-z0-9_-]{1,32}))?"
                    r"|pkg:([a-z0-9_-]{1,32}):([a-z0-9_]{1,32})(?::([A-Za-z0-9_.-]{1,24}))?")
LANGUAGE_BUTTONS = {"inline_keyboard": [[{"text": "🇺🇿 O'zbekcha", "callback_data": "lang:uz"},
                                         {"text": "🇷🇺 Русский", "callback_data": "lang:ru"},
                                         {"text": "🇬🇧 English", "callback_data": "lang:en"}]]}
GROUP_DECISION = re.compile(r"^/group_(approve|block)(?:@\w+)?\s+(-\d{1,20})(?:\s+([a-z0-9_-]{1,32}))?\s*$")


def _message_of(update: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The message an update brings. A press on a button is read as the command typed by the person who pressed it,
    in the chat of the button's message: /approve N or /reject N, /til uz|ru|en, /group_approve CHAT DEPT or
    /group_block CHAT, or a package's chat command (`pkg:<package>:<command>[:arg]` → /command arg, with `package`).
    The bot added to a chat or removed from it (`my_chat_member`) comes as a message with `member_change`: {old, new}
    (Telegram's member statuses). An edited message counts only when it is a live location's new position (Telegram
    sends each update of a live location as an edit): it comes with `edited`; any other edit is nothing."""
    if update.get("message"):
        return update["message"]
    edited = update.get("edited_message") or {}
    if edited.get("chat"):
        return {**edited, "edited": True} if isinstance(edited.get("location"), dict) else None
    member = update.get("my_chat_member") or {}
    if member.get("chat"):
        return {"chat": member["chat"], "from": member.get("from") or {}, "date": member.get("date"),
                "member_change": {"old": (member.get("old_chat_member") or {}).get("status"),
                                  "new": (member.get("new_chat_member") or {}).get("status")}}
    press = update.get("callback_query") or {}
    m, shown = BUTTON.fullmatch(str(press.get("data") or "")), press.get("message") or {}
    if not m or not shown.get("chat"):
        return None
    extra: Dict[str, Any] = {}
    if m.group(7):                                                # a package's button: its command, for its package
        command = f"/{m.group(8)}" + (f" {m.group(9)}" if m.group(9) else "")
        extra["package"] = m.group(7)
    elif m.group(4):
        if (m.group(4) == "ok") != bool(m.group(6)):              # approve names a department; block names none
            return None
        command = f"/group_approve {m.group(5)} {m.group(6)}" if m.group(6) else f"/group_block {m.group(5)}"
    else:
        command = f"/til {m.group(3)}" if m.group(3) else f"/{m.group(1)} {m.group(2)}"
    return {"message_id": shown.get("message_id"), "chat": shown["chat"], "from": press.get("from") or {},
            "date": shown.get("date"), "text": command, "button_message": shown.get("message_id"), **extra}


def _journaled(value: Any) -> Any:
    """What the Inbox keeps of an update: all of it but a position. A shared location keeps no latitude or longitude
    and a venue is left out, wherever they are in it (a reply to a location too): the attendance check reads a
    position from memory and records only a distance (docs/attendance.md), so nobody's whereabouts are ever stored."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "venue":
                continue
            if k == "location" and isinstance(v, dict):
                out[k] = {x: y for x, y in v.items() if x not in ("latitude", "longitude")}
            else:
                out[k] = _journaled(v)
        return out
    if isinstance(value, list):
        return [_journaled(v) for v in value]
    return value


class TelegramError(RuntimeError):
    def __init__(self, method: str, description: str, code: Optional[int] = None):
        super().__init__(f"Telegram {method}: {description}")
        self.method, self.description, self.code = method, description, code


RETRIES = 3                     # a call Telegram refused for now (429 Too Many Requests) or that never reached it
RETRY_WAIT_MAX = 30
# Calls that change nothing at Telegram: one whose connection broke on the way (dropped, timed out) is tried again too.
# Not getUpdates: the polling loop waits and asks again by itself.
READ_ONLY = frozenset({"getFile", "getMe", "getChat"})
# A connection that never opened: Telegram certainly got nothing, so any call is tried again. A handshake gets
# CONNECT_WAIT seconds (a usual one takes 0.3 s): on a flaky line it stalls instead of failing (16 s measured from the
# office Mac, 2026-11-06; with 5 s a stalled one still cost an answer 6 s).
NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
CONNECT_WAIT = 2.5
POLL_WAIT = 10                  # getUpdates' long-poll: a connection that died in it is noticed after POLL_WAIT + 5 s
_client: Optional[httpx.Client] = None
_client_lock = threading.Lock()


def _post(url: str, json: Dict[str, Any], timeout: float) -> httpx.Response:
    """One Bot API request over the process's kept connections (every bot of the company shares them): 0.11 s a call
    instead of 0.34 s with a new TLS connection each time (measured 2026-11-06). An idle connection is let go after 20 s,
    before Telegram would close it under a request."""
    global _client
    with _client_lock:
        if _client is None:
            _client = httpx.Client(limits=httpx.Limits(max_connections=50, max_keepalive_connections=20, keepalive_expiry=20))
    return _client.post(url, json=json, timeout=httpx.Timeout(timeout, connect=min(CONNECT_WAIT, timeout)))


def tg_call(token: str, method: str, http_timeout: Optional[float] = None, **params) -> Any:
    """One Bot API call; `params` go to Telegram as they are (getUpdates' own `timeout` is Telegram's long-poll wait,
    so the HTTP wait is that plus a margin). Raises TelegramError for API errors, httpx errors for network problems.

    Retried only when Telegram certainly did nothing: a 429 (after the retry_after it asks for, up to 30 s), a
    connection that never opened, and any broken connection of a READ_ONLY call. Never otherwise after a timeout or a
    5xx: the message may have gone out, and a person would get it twice."""
    wait = http_timeout if http_timeout is not None else float(params.get("timeout") or 0) + 15
    for attempt in range(RETRIES + 1):
        try:
            r = _post(API.format(token=token, method=method), json=params, timeout=wait)
        except httpx.TransportError as exc:
            if attempt == RETRIES or not (isinstance(exc, NEVER_SENT) or method in READ_ONLY):
                raise
            time.sleep(0.5 * 2 ** attempt)
            continue
        try:
            data = r.json()
        except ValueError:
            raise TelegramError(method, f"HTTP {r.status_code}", r.status_code) from None
        if data.get("ok"):
            return data["result"]
        retry_after = (data.get("parameters") or {}).get("retry_after")
        if data.get("error_code") == 429 and attempt < RETRIES and retry_after is not None and retry_after <= RETRY_WAIT_MAX:
            time.sleep(float(retry_after) + 0.2)
            continue
        raise TelegramError(method, data.get("description") or "", data.get("error_code"))
    raise TelegramError(method, "no answer", None)


def tg_upload(token: str, method: str, fields: Dict[str, Any], files: Dict[str, Any], http_timeout: float = 180) -> Any:
    """A Bot API call carrying a file (multipart): for a picture or video Telegram could not fetch from its link."""
    data = {k: (json.dumps(v) if isinstance(v, (dict, list)) else str(v).lower() if isinstance(v, bool) else str(v))
            for k, v in fields.items() if v is not None}
    r = httpx.post(API.format(token=token, method=method), data=data, files=files, timeout=http_timeout)
    try:
        answer = r.json()
    except ValueError:
        raise TelegramError(method, f"HTTP {r.status_code}", r.status_code) from None
    if not answer.get("ok"):
        raise TelegramError(method, answer.get("description") or "", answer.get("error_code"))
    return answer["result"]


def fetch_media(url: str, limit: int) -> bytes:
    """The file behind a picture or video link, at most `limit` bytes (what a bot may upload)."""
    with httpx.stream("GET", url, timeout=120, follow_redirects=True) as r:
        r.raise_for_status()
        if int(r.headers.get("content-length") or 0) > limit:
            raise ValueError(f"larger than {limit // (1024 * 1024)} MB")
        out = bytearray()
        for chunk in r.iter_bytes():
            out += chunk
            if len(out) > limit:
                raise ValueError(f"larger than {limit // (1024 * 1024)} MB")
    return bytes(out)


def _inline(s: str) -> str:
    s = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![*\w])\*(?=[^\s*])([^*]+?)(?<=[^\s*])\*(?![*\w])", r"<i>\1</i>", s)
    return re.sub(r"\[([^\]]+)\]\((https?://[^\s)\"]+)\)", r'<a href="\2">\1</a>', s)


def tg_html(text: str) -> str:
    """Claude writes Markdown, which Telegram would show as literal ** and #. The usual parts become Telegram HTML (bold,
    italics, code, links, headings, bullets); everything else is escaped, so no answer can break the markup."""
    lines = []
    for line in text.split("\n"):
        if re.match(r"^\s*```", line):                  # code fences go, their content stays
            continue
        line = html.escape(line, quote=False)
        heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)(?:\s+#+)?\s*$", line)
        if heading:
            lines.append("<b>" + heading.group(1).replace("**", "") + "</b>")
            continue
        line = re.sub(r"^(\s*)[-*+]\s+", r"\1• ", line)
        parts = re.split(r"`([^`]+)`", line)             # odd parts are `code`: nothing inside them is formatted
        line = "".join(f"<code>{part}</code>" if i % 2 else _inline(part) for i, part in enumerate(parts))
        lines.append(re.sub(r"\*\*(<code>[^<]*</code>)\*\*", r"\1", line))    # Telegram's bold cannot hold code
    return "\n".join(lines)


def _paper(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The file of a message: its document, or the largest size of its photo. None without one."""
    doc = msg.get("document")
    if isinstance(doc, dict) and doc.get("file_id"):
        return {"file_id": doc["file_id"], "name": str(doc.get("file_name") or "file"), "size": doc.get("file_size")}
    sizes = msg.get("photo")
    if isinstance(sizes, list) and sizes and isinstance(sizes[-1], dict) and sizes[-1].get("file_id"):
        return {"file_id": sizes[-1]["file_id"], "name": "photo.jpg", "size": sizes[-1].get("file_size")}
    return None


def _clip(text: str, limit: int = 700) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _chunks(text: str, limit: int = 3900) -> List[str]:
    """Pieces under Telegram's message limit, cut between lines so no piece ends inside a line's markup."""
    pieces: List[str] = []
    cur: List[str] = []
    size = 0
    for line in text.split("\n"):
        while len(line) > limit:                          # one very long line: cut it anyway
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


# The animated "thinking" draft (the same as in our personal-assistant template): Telegram's sendRichMessageDraft (Bot API 10.1+)
# with a <tg-thinking> block — Telegram itself draws the shimmer and the seconds — holding a live icon of the
# t.me/addemoji/AIActions set, chosen by the emoji the step starts with, and the step's words. HRAPP_RICH_DRAFT=off
# goes back to the plain draft text.
GEAR = "5535458420653555733"
AI_ACTIONS = {
    "⚙": GEAR, "🧠": "5535039193190760468", "🔎": "5537511986251694100", "🔍": "5537511986251694100",
    "🌐": "5535365052359507996", "💻": "5535251334510411788", "🛠": "5535251334510411788",
    "🎬": "5535138071927848968", "🎙": "5537709120955613220", "🎧": "5537709120955613220", "🎤": "5537709120955613220",
    "📄": "5537207975581581325", "📊": "5537207975581581325", "📝": "5537207975581581325",
    "📖": "5537207975581581325", "📋": "5537207975581581325", "🗄": "5537207975581581325",
    "🖼": "5537707720796274698", "📸": "5537707720796274698", "💬": "5535034915403333642",
}
_LEADING_EMOJI = re.compile(r"^([^\w\s'‘’ʻ«(\"]+)\s*")
STEP_LIMIT = 300      # characters of a step inside the block


def rich_drafts() -> bool:
    return os.environ.get("HRAPP_RICH_DRAFT", "on").strip().lower() not in ("off", "0", "no", "false")


def thinking_html(step: str) -> str:
    """"🧠 Hamza savolingizni ko'rib chiqyapti…" → <tg-thinking><tg-emoji emoji-id="…">🧠</tg-emoji> Hamza …</tg-thinking>.
    The step's words are escaped: an agent's name or a tool can never become markup."""
    step = " ".join(step.split()).rstrip("…. ")
    m = _LEADING_EMOJI.match(step)
    emoji, words = (m.group(1), step[m.end():]) if m else ("⚙️", step)
    icon = next((v for k, v in AI_ACTIONS.items() if emoji.startswith(k)), GEAR)
    if len(words) > STEP_LIMIT:
        words = words[:STEP_LIMIT].rstrip() + "…"
    return (f'<tg-thinking><tg-emoji emoji-id="{icon}">{html.escape(emoji, quote=False)}</tg-emoji> '
            f"{html.escape(words or '…', quote=False)}</tg-thinking>")


class Progress:
    """What the agents are doing, live, in a private chat while they work. With rich drafts (Telegram's
    sendRichMessageDraft, see thinking_html) a "thinking" block with a live icon and the latest step — which agent works,
    which tool it uses; if Telegram refuses it, the plain sendMessageDraft: first an empty draft, which Telegram shows as
    "Thinking…", then the latest steps as text. A draft is a preview Telegram keeps about 30 seconds, so it is sent again
    before that; the answer, sent as an ordinary message, takes its place. Only steps, never words of an answer: the
    answer is shown once it is checked (decisions/014, grounding's answer check)."""

    KEEP = 20.0           # seconds between sends while nothing changes
    GAP = 1.0             # at most one send a second
    LINES = 4             # the latest steps shown

    def __init__(self, gateway: "TelegramGateway", chat_id: str):
        self.gateway = gateway
        self.chat_id = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id    # drafts take the number
        self.draft_id = secrets.randbelow(2 ** 31 - 2) + 1          # non-zero; the same id animates the changes
        self.lines: List[str] = []
        self.sent_at = 0.0
        self.changed = False
        self.on = True
        self.lock = threading.Lock()
        self.rich = rich_drafts()                                   # off for good once Telegram refuses a rich draft
        self.idle = "⚙️"
        if self.rich:
            try:                                                    # before the first step: "Thinking", in their language
                self.idle = gateway.api.say("step_thinking")
            except Exception:  # noqa: BLE001
                pass

    def start(self) -> bool:
        """The "Thinking…" draft; False when Telegram refuses drafts, so the caller shows the ⏳ instead."""
        return self._send(quiet=False)

    def add(self, line: str) -> None:
        with self.lock:
            if not self.lines or self.lines[-1] != line:
                self.lines = (self.lines + [line])[-self.LINES:]
                self.changed = True

    def tick(self) -> None:
        now = time.monotonic()
        with self.lock:
            due = self.on and ((self.changed and now - self.sent_at >= self.GAP) or now - self.sent_at >= self.KEEP)
        if due:
            self._send()

    def stop(self) -> None:
        with self.lock:
            self.on = False

    def _send(self, quiet: bool = True) -> bool:
        with self.lock:
            if not self.on:
                return False
            text, self.changed, self.sent_at = "\n".join(self.lines), False, time.monotonic()
            step = self.lines[-1] if self.lines else self.idle
        if self.rich:
            try:
                self.gateway.call("sendRichMessageDraft", chat_id=self.chat_id, draft_id=self.draft_id,
                                  rich_message={"html": thinking_html(step)})
                return True
            except Exception:  # noqa: BLE001 — an older Telegram, or the markup refused: the plain draft from now on
                self.rich = False
        try:
            self.gateway.call("sendMessageDraft", chat_id=self.chat_id, draft_id=self.draft_id, text=text)
            return True
        except Exception:  # noqa: BLE001 — a missing preview must never break the answer
            return quiet


def _tool_label(name: str) -> str:
    """A tool as people read it in the progress: "pos__sales_summary" → "sales summary"."""
    return name.split("__")[-1].replace("_", " ")


class TelegramGateway:
    """One Telegram bot = one front (the main bot is the front "main"; an HR or CEO bot is another). Who may write,
    who answers and who can be reached come from CompanyAPI; this class only speaks Telegram: long polling, the ⏳,
    "typing…", the "/" menu and the formatting."""

    def __init__(self, engine, token: str, owner_chat: Optional[str] = None, company_dir: Optional[Path] = None,
                 front: str = "main", api=None):
        from .api import CompanyAPI
        self.engine, self.token, self.owner_chat = engine, token, owner_chat
        self.api = api or CompanyAPI(engine, company_dir, owner_chat)
        self.company_dir = self.api.company_dir
        self.front = front
        self.api.front(front)                        # an unknown front fails here, not on the first message
        self.offset = 0
        self.me: Optional[Dict[str, Any]] = None
        self._menus: Dict[int, Any] = {}             # telegram id → the per-person menu last set (None = the bot's own)
        self._current: Dict[str, tuple] = {}         # private chat → (agent, last used): who a bare "/ceo" switched it to
        self._pool = ThreadPoolExecutor(max_workers=self.WORKERS or self.api.concurrency(front), thread_name_prefix=f"tg-{front}")
        self._chats_lock = threading.Lock()
        self._waiting: Dict[str, Deque[Dict[str, Any]]] = {}    # chat → messages not answered yet
        self._answering: set = set()                             # chats a worker is on right now
        self._inbox = None
        self._said = threading.local()                           # the voice answer a worker made for its message
        self.progress: Dict[str, Progress] = {}                  # trace of a question being worked on → its live draft
        hub = getattr(engine, "hub", None)                       # the engine's steps (see Engine.trace) feed the drafts
        for kind in ("turn_start", "tool_call") if hub is not None else ():
            hub.subscribe(kind, lambda _k=kind, **e: self._step(_k, e), owner=f"front:{front}")
        self.last_poll: Optional[float] = None                   # when getUpdates last answered (health)
        self.candidates = None                                   # HR's job interview for strangers (front `candidates`)
        self._candidate_pool: Optional[ThreadPoolExecutor] = None

    # -------------------------------------------------------------- strangers → HR's job interview
    _JOINING = re.compile(r"^/start(?:@\w+)?\s+[A-Za-z0-9_-]{6,64}\s*$")

    def take_candidates(self, bot) -> None:
        """Serve strangers with HR's interview (yollash/runner.shared_bot): this front still polls Telegram alone (one
        getUpdates per token) and hands their updates to `bot`, one at a time."""
        self.candidates = bot
        self._candidate_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"tg-{self.front}-hr")

    def _for_candidates(self, update: Dict[str, Any]) -> bool:
        """With `candidates` on (schema.Front): a private message or button press from someone the company does not
        know — not in `people:`, not bound to anyone on the staff list — goes to HR's interview (the candidate bot's
        code: never an agent, never this front's journal, so /stop there deletes what they left). People, staff, a
        Staff page link (/start emp_…) and an invite stay this front's, as before."""
        if self.candidates is None:
            return False
        query = update.get("callback_query")
        msg = (query.get("message") if query else update.get("message")) or {}
        if not isinstance(msg, dict):
            return False
        sender = ((query or msg).get("from")) or {}
        if (msg.get("chat") or {}).get("type") != "private" or sender.get("is_bot") or sender.get("id") is None:
            return False
        if not query and self._JOINING.match(str(msg.get("text") or "").strip()):
            return False
        try:
            return self.api.person(telegram_id=sender["id"]) is None and self.api._employee(sender["id"]) is None
        except Exception:  # noqa: BLE001 — not known to be a stranger: the front's usual way
            return False

    def _candidate(self, update: Dict[str, Any]) -> None:
        try:
            take = getattr(self.candidates, "take", None)
            if take is not None and take(update):
                return                                  # answered at a recruiter's pace (yollash/human.py)
            with self.candidates.turn, self.engine.store.using():
                self.candidates.handle(update)
        except Exception as exc:  # noqa: BLE001 — one bad update never stops the bot; the log keeps no words
            print(f"telegram {self.front}: job interview: {type(exc).__name__}", flush=True)

    @property
    def chat_to_agent(self) -> Dict[str, str]:
        """Chats bound to one agent on this bot, as company.yaml says now: the private chats and groups linked in the
        setup (a department's group → its head), then the groups approved in `groups:` (blocked or not approved: none),
        each → who answers there (CompanyAPI.group_agent)."""
        out = {chat: link["agent"] or self.engine.head_of(link["department"])
               for chat, link in self.api._linked(self.front).items()}
        for g in self.api.groups():
            if g["front"] == self.front:
                agent = self.api.group_agent(self.front, g["chat"])
                if agent:
                    out[g["chat"]] = agent
                else:
                    out.pop(g["chat"], None)
        return {chat: agent for chat, agent in out.items() if agent}

    @property
    def inbox(self):
        """The journal of this front's updates (conversations.Inbox)."""
        if self._inbox is None:
            from .conversations import Inbox
            self._inbox = Inbox(self.engine.store)
        return self._inbox

    def _accept_invite(self, sender: Dict[str, Any], code: str, person: Optional[Dict[str, Any]]) -> Optional[str]:
        from .api import FrontError
        if person and self.api.may_use(self.front, person):
            return self.api.say("already_member")
        try:
            joined = self.api.join(self.front, code, sender["id"])
        except FrontError as exc:
            return str(exc)
        who = "@" + sender["username"] if sender.get("username") else sender.get("first_name", str(sender["id"]))
        if self.owner_chat:
            try:
                self.send(str(self.owner_chat), self.api.say("invite_joined", name=joined["name"], who=who))
            except Exception:  # noqa: BLE001
                pass
        try:
            self.sync_menu(joined)
        except Exception:  # noqa: BLE001
            pass
        scope = self.api.principal(self.front, joined)
        return (self.api.say("invite_welcome", name=joined["name"], company=self.engine.org["company"]["name"]) + "\n\n"
                + self.help_text(scope, joined))

    def _invite(self, person: Optional[Dict[str, Any]], args: str) -> Optional[str]:
        """/invite First Last, role, who they can ask ("hr taminot", "/hr", "all"): the link already carries it."""
        from .api import FrontError
        if not person:
            return None
        name, _, rest = args.partition(",")
        role, _, access = rest.partition(",")
        try:
            if not person.get("owner"):
                raise FrontError(self.api.say("invite_owner_only"), "owner_only")
            if not name.strip():
                raise FrontError(self.api.say("invite_usage"), "invite")
            can_ask = self.api.access_items(self.front, access)
            code = self.api.invite(self.front, person, name, role, can_ask=can_ask)
        except FrontError as exc:
            return str(exc)
        link = f"https://t.me/{(self.me or {}).get('username', 'bot')}?start={code}"
        scope = None if self.api.everyone(can_ask) else self.api.expand(can_ask)
        return (self.api.say("invite_link", name=name.strip(), link=link, days=7) + "\n"
                + self.api.say("invite_access", name=name.strip(), access=self.api.describe(scope)))

    def _people_text(self) -> str:
        rows = [self.api.say("people_list")]
        for p in self.api.users(self.front):
            rows.append(f"• {p.get('name')}" + (f" — {p['role']}" if p.get("role") else "") + (" ★" if p.get("owner") else "")
                        + f" · {self.api.describe(self.api.can_ask(p))}")
        return "\n".join(rows)

    def _waiting_text(self, person: Optional[Dict[str, Any]]) -> str:
        """The approvals this person may decide, each with its number and the two commands."""
        waiting = self.api.pending(self.front, person) if person else []
        if not waiting:
            return self.api.say("approvals_none")
        rows = [self.api.say("approvals_waiting")]
        for a in waiting[:15]:
            who = self.engine.agents.get(a.get("agent"), {})
            said = " ".join(str(a.get("reason") or a.get("action") or "").split())
            rows.append(f"\n#{a['id']} · {who.get('persona') or who.get('name') or a.get('agent')}: "
                        f"{said if len(said) <= 160 else said[:159] + '…'}\n/approve {a['id']} · /reject {a['id']}")
        return "\n".join(rows)

    def _agents_text(self, scope: Optional[set]) -> str:
        """Whom this person may ask, by department: name, persona and the id that /invite takes ("hr.recruiter")."""
        org, rows = self.engine.org, [self.api.say("agents_head")]
        for dept_id, dept in org["departments"].items():
            ids = [a for a in dept.get("agents") or [] if self.api.can_reach(self.front, a) and (scope is None or a in scope)]
            if ids:
                rows.append(f"\n**{dept['name']}** · /{dept_id}")
                rows += [f"• {(org['agents'][a].get('persona') + ' · ') if org['agents'][a].get('persona') else ''}"
                         f"{org['agents'][a]['name']} — `{a}`" for a in ids]
        return "\n".join(rows)

    # -------------------------------------------------------------- Bot API
    def call(self, method: str, **params) -> Any:
        return tg_call(self.token, method, **params)

    def send(self, chat_id: str, text: str, reply_to: Optional[int] = None, buttons: Optional[Dict[str, Any]] = None) -> None:
        """`buttons`: an inline keyboard, under the last piece (approvals: Approve / Reject)."""
        pieces = _chunks(text)
        for i, piece in enumerate(pieces):
            extra = {"reply_parameters": {"message_id": reply_to, "allow_sending_without_reply": True}} if reply_to and i == 0 else {}
            if buttons and i == len(pieces) - 1:
                extra["reply_markup"] = buttons
            try:
                self.call("sendMessage", chat_id=chat_id, text=tg_html(piece), parse_mode="HTML", **extra)
            except TelegramError as exc:
                if exc.code != 400:
                    raise
                self.call("sendMessage", chat_id=chat_id, text=piece, **extra)      # markup Telegram refused: plain text

    def bubbles_on(self) -> bool:
        """An agent's answer in a private chat comes as several short messages (runtime/bubbles.py), unless the front
        says `bubbles: false` or the tests switched it off (HRAPP_BUBBLES=off)."""
        from . import bubbles
        try:
            front = self.api.front(self.front)
        except Exception:  # noqa: BLE001 — no such front in the plan: the default
            front = {}
        return bubbles.enabled() and (front or {}).get("bubbles", True) is not False

    def send_bubbles(self, chat_id: str, text: str, buttons: Optional[Dict[str, Any]] = None) -> None:
        """`text` as chat bubbles, in order, "typing…" and a short pause between them; `buttons` under the last."""
        from . import bubbles
        parts = bubbles.split(text) or [text]
        for i, part in enumerate(parts):
            if i:
                try:
                    self.call("sendChatAction", chat_id=chat_id, action="typing")
                except Exception:  # noqa: BLE001 — a missing "typing…" never stops the answer
                    pass
                self.sleep(bubbles.pause(part))
            self.send(chat_id, part, buttons=buttons if i == len(parts) - 1 else None)

    sleep = staticmethod(time.sleep)

    MEDIA_LIMIT = 50 * 1024 * 1024                # what a bot may upload
    DOC_TIMEOUT = 45                              # seconds for a made file's upload (an .xlsx of a list: a few kB; seen
                                                  # 2026-11-05: a stalled connection held one answer 4 minutes at 180 s)

    def send_media(self, chat_id: str, media: List[Dict[str, str]], reply_to: Optional[int] = None,
                   caption: Optional[str] = None) -> bool:
        """Pictures, videos and files the agents made; `caption` (the answer, when short) goes on the first one, so a
        post arrives as one message: the file and its text. Pictures go as files, in full quality (a photo would be
        recompressed), several as one album; a package's pictures for a person to see (`as_photo`: a product's photo)
        go as photos; Telegram fetches files from links only for GIF, PDF and ZIP, so they are
        fetched here and uploaded. Videos go as playable videos. A file a tool made (an .xlsx of a list) goes as a
        document. True when the caption went out with a file."""
        extra = {"reply_parameters": {"message_id": reply_to, "allow_sending_without_reply": True}} if reply_to else {}
        pending = caption
        files = []
        for m in [m for m in media if m.get("kind") == "photo"][:10]:
            try:
                files.append(self._file(m))
            except Exception as exc:  # noqa: BLE001 — the others still go
                self.engine.store.audit("telegram", "media_failed", {"kind": "photo", "url": str(m.get("url"))[:200],
                                                                     "error": str(exc)[:200]})
        # a package's pictures for a person to see (a product's photo: `as_photo`) go as photos; pictures a generation
        # tool made go as files, so they keep their full quality
        seen = all(m.get("as_photo") for m in media if m.get("kind") == "photo")
        if files:
            def send(cap: Optional[Dict[str, str]]) -> None:
                if len(files) > 1:
                    items = [{"type": "photo" if seen else "document", "media": f"attach://f{i}", **(cap if i == 0 and cap else {})}
                             for i in range(len(files))]
                    tg_upload(self.token, "sendMediaGroup", {"chat_id": chat_id, "media": items, **extra},
                              {f"f{i}": f for i, f in enumerate(files)})
                elif seen:
                    tg_upload(self.token, "sendPhoto", {"chat_id": chat_id, **(cap or {}), **extra}, {"photo": files[0]})
                else:
                    tg_upload(self.token, "sendDocument", {"chat_id": chat_id, **(cap or {}), **extra}, {"document": files[0]})
            if self._with_caption(send, pending, "photo"):
                pending = None
        for m in [m for m in media if m.get("kind") == "video"][:5]:
            def send(cap: Optional[Dict[str, str]], m=m) -> None:
                try:
                    self.call("sendVideo", chat_id=chat_id, video=m["url"], supports_streaming=True, http_timeout=120,
                              **(cap or {}), **extra)
                except Exception:  # noqa: BLE001 — Telegram could not fetch it: fetch it here and upload it
                    tg_upload(self.token, "sendVideo", {"chat_id": chat_id, "supports_streaming": True, **(cap or {}),
                                                         **extra}, {"video": self._file(m)})
            if self._with_caption(send, pending, "video"):
                pending = None
        for m in [m for m in media if m.get("kind") == "document"][:5]:      # a file a tool made (media.keep_file)
            def send(cap: Optional[Dict[str, str]], m=m) -> None:            # a few kB: a stalled upload is tried again
                tg_upload(self.token, "sendDocument", {"chat_id": chat_id, **(cap or {}), **extra},  # after DOC_TIMEOUT, not
                          {"document": self._file(m)}, http_timeout=self.DOC_TIMEOUT)          # after a video's 180 s
            if self._with_caption(send, pending, "document"):
                pending = None
        return bool(caption) and pending is None

    def send_voice(self, chat_id: str, spoken: Dict[str, Any], text: Optional[str], reply_to: Optional[int] = None) -> None:
        """A voice answer (CompanyAPI.speak). The bot sends the text first and then this, without `text`; with `text`, it
        goes as the caption when it fits, else after the voice message. When Telegram refuses the voice message (a
        person's privacy settings can forbid voice messages), only the text (if any) goes."""
        extra = {"reply_parameters": {"message_id": reply_to, "allow_sending_without_reply": True}} if reply_to else {}
        caption = text if text and len(text) <= 1000 else None
        tries = ([{"caption": tg_html(caption)[:1024], "parse_mode": "HTML"}, {"caption": caption[:1024]}] if caption else []) + [{}]
        sent = None
        try:
            path = Path(spoken["path"])
            fields: Dict[str, Any] = {"chat_id": chat_id, **extra}
            if spoken.get("seconds"):
                fields["duration"] = max(1, int(round(float(spoken["seconds"]))))
            upload = {"voice": (path.name, path.read_bytes(), "audio/ogg" if path.suffix == ".ogg" else "audio/mpeg")}
            for cap in tries:
                try:
                    tg_upload(self.token, "sendVoice", {**fields, **cap}, upload)
                    sent = cap
                    break
                except TelegramError as exc:
                    self._audit("voice_answer_unsent", {"error": str(exc)[:200]})
                    if exc.code != 400 or "VOICE_MESSAGES_FORBIDDEN" in str(exc):
                        break                             # not the caption's fault: no other way will work
        except Exception as exc:  # noqa: BLE001 — the network or the file: the text still goes
            self._audit("voice_answer_unsent", {"error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        if text and not (sent and sent.get("caption")):
            self.send(chat_id, text, reply_to)

    def _with_caption(self, send, caption: Optional[str], kind: str) -> bool:
        """Send with the caption formatted, else as plain text, else without it. True when the caption went out."""
        tries = ([{"caption": tg_html(caption)[:1024], "parse_mode": "HTML"}, {"caption": caption[:1024]}] if caption else []) + [None]
        for cap in tries:
            try:
                send(cap)
                return cap is not None
            except Exception as exc:  # noqa: BLE001 — the next way, then the link in the answer
                last = exc
        self.engine.store.audit("telegram", "media_failed", {"kind": kind, "error": str(last)[:200]})
        return False

    def _file(self, item: Dict[str, str]) -> tuple:
        """(file name, bytes) for upload: a placeholder or a file the platform made (only from its own folders, never
        another path on this server), or the link's file."""
        from .media import is_sendable
        path = item.get("path")
        if path:
            if not is_sendable(path):
                raise ValueError("not a file the platform made")
            return Path(path).name, Path(path).read_bytes()
        url = str(item.get("url") or "")
        name = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or ("video.mp4" if item.get("kind") == "video" else "image.png")
        return name, fetch_media(url, self.MEDIA_LIMIT)

    def notify_approval(self, target: str, approval_id: int, who: str, what: str) -> None:
        """An approval for a person to decide, in their language, with Approve / Reject buttons under it: a press is the
        same as typing /approve N or /reject N (the same checks, the same answer), and the buttons then go away."""
        chat = self._chat_for(target)
        reader = self.api.person(telegram_id=chat) if chat and re.fullmatch(r"\d+", str(chat)) else None
        with self.engine.reading(self.api.language_of(reader) if reader else None):
            self.notify(target, self.api.say("approval_request", id=approval_id, who=who, what=what),
                        buttons={"inline_keyboard": [[
                            {"text": self.api.say("approve_button"), "callback_data": f"approve:{approval_id}"},
                            {"text": self.api.say("reject_button"), "callback_data": f"reject:{approval_id}"}]]})

    def _chat_for(self, target: str) -> Optional[str]:
        """The chat a notice for `target` goes to: chat id, agent id (its group, else the owner) or 'owner'."""
        if target == "owner":
            return self.owner_chat
        if target in self.engine.agents:
            return self.engine.agents[target].get("telegram_chat") or self.owner_chat
        return str(target) if re.fullmatch(r"-?\d+", str(target)) else None

    @staticmethod
    def keyboard(rows: Optional[List[List[Dict[str, str]]]]) -> Optional[Dict[str, Any]]:
        """A package's buttons ([[{"text", "data"}]], packages.PackageHub.buttons) as Telegram's inline keyboard."""
        rows = [[{"text": b["text"], "web_app": {"url": b["web_app"]}} if b.get("web_app")      # a Mini App
                 else {"text": b["text"], "callback_data": b["data"]}
                 for b in row if b.get("web_app") or BUTTON.fullmatch(b.get("data") or "")]
                for row in rows or []]
        rows = [row for row in rows if row]
        return {"inline_keyboard": rows} if rows else None

    def menu_button(self, chat_id: str, text: str, url: Optional[str]) -> None:
        """One private chat's menu button: a Mini App (packages.App.menu_button checked the person and the url), or
        the bot's default when url is None."""
        if url:
            self.call("setChatMenuButton", chat_id=int(chat_id),
                      menu_button={"type": "web_app", "text": text or "Ilova", "web_app": {"url": url}})
        else:
            self.call("setChatMenuButton", chat_id=int(chat_id), menu_button={"type": "default"})

    def post(self, target: str, text: str, buttons: Optional[List[List[Dict[str, str]]]] = None,
             card: Optional[bytes] = None, rich: Optional[str] = None) -> None:
        """A package's message (packages.App.post, which checked the chat): target = an approved group's chat id or
        'owner'; `rich`: a Telegram rich message (packages.rich_markdown), else `card`: a PNG picture
        (packages.card_png) with the text as its caption, else the text."""
        chat = self._chat_for(target) if (card or rich) else None
        if chat and rich and self.send_rich(str(chat), rich, card, buttons=self.keyboard(buttons)):
            return
        if chat and card and self.send_card(str(chat), card, text, buttons=self.keyboard(buttons)):
            return
        self.notify(target, text, buttons=self.keyboard(buttons))

    def send_rich(self, chat_id: str, markdown: str, card: Optional[bytes] = None, reply_to: Optional[int] = None,
                  buttons: Optional[Dict[str, Any]] = None) -> bool:
        """A package's answer as a Telegram rich message (Bot API 10.1 sendRichMessage, rich Markdown: headings, tables,
        details, the card as a photo block through `tg://photo?id=card`). False when Telegram refused it (an older Bot
        API, a formatting it would not take): the caller sends the card and the text instead; the refusal is audited."""
        rich: Dict[str, Any] = {"markdown": markdown}
        fields: Dict[str, Any] = {"chat_id": chat_id}
        if reply_to:
            fields["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        if buttons:
            fields["reply_markup"] = buttons
        try:
            if card and "tg://photo?id=card" in markdown:
                rich["media"] = [{"id": "card", "media": {"type": "photo", "media": "attach://card"}}]
                tg_upload(self.token, "sendRichMessage", {**fields, "rich_message": rich},
                          {"card": ("card.png", card, "image/png")})
            else:
                self.call("sendRichMessage", **fields, rich_message=rich)
            return True
        except Exception as exc:  # noqa: BLE001 — the card and the text go instead
            self.engine.store.audit("telegram", "rich_unsent", {"chat": chat_id, "error": str(exc)[:200]})
            return False

    def send_card(self, chat_id: str, card: bytes, caption: str, reply_to: Optional[int] = None,
                  buttons: Optional[Dict[str, Any]] = None) -> bool:
        """A package's picture (a report card) shown in the chat as a photo, its text as the caption; a text longer
        than a caption may be goes after the picture. False when Telegram took no picture: the caller sends the text."""
        extra: Dict[str, Any] = {"reply_parameters": {"message_id": reply_to, "allow_sending_without_reply": True}} if reply_to else {}
        fits = bool(caption) and len(caption) <= 1000
        if buttons and fits:
            extra["reply_markup"] = buttons
        upload = {"photo": ("card.png", card, "image/png")}
        tries = ([{"caption": tg_html(caption)[:1024], "parse_mode": "HTML"}, {"caption": caption[:1024]}] if fits else []) + [{}]
        for cap in tries:
            try:
                tg_upload(self.token, "sendPhoto", {"chat_id": chat_id, **extra, **cap}, upload)
                if caption and not cap:
                    self.send(chat_id, caption, buttons=buttons)          # too long for a caption: the text after it
                return True
            except Exception as exc:  # noqa: BLE001 — the next way; at the end the text alone
                last = exc
        self.engine.store.audit("telegram", "card_unsent", {"chat": chat_id, "error": str(last)[:200]})
        return False

    def notify(self, target: str, text: str, buttons: Optional[Dict[str, Any]] = None) -> None:
        """Used by the engine: target = chat id, agent id or 'owner'."""
        chat = self._chat_for(target)
        if chat:
            self.send(str(chat), text, buttons=buttons)
        else:
            self.engine.store.audit("telegram", "undeliverable", {"target": target, "text": text})

    # -------------------------------------------------------------- routing
    def route(self, msg: Dict[str, Any]) -> Optional[str]:
        """Return the reply text for one incoming message, or None to stay silent."""
        from .api import FrontError
        sender = msg.get("from") or {}
        if msg.get("member_change") is not None:          # the bot added to a chat or removed from it
            return self._member_changed(msg)
        if sender.get("is_bot"):
            return None
        chat = msg["chat"]
        chat_id = str(chat["id"])
        private = chat.get("type") == "private"
        edited = bool(msg.get("edited"))                  # a live location's new position
        if edited and not private:
            return None
        if not private and not self._group_open(msg):     # a group not approved: nothing reaches an agent
            return None
        sound = msg.get("voice") or msg.get("audio")      # a voice message, or an audio file sent to the bot
        text = (msg.get("text") or msg.get("caption") or "").strip()
        place = msg.get("location") if isinstance(msg.get("location"), dict) else None
        paper = _paper(msg)                               # a document or a photo sent to the bot
        if not text and not sound and not paper and place is None:
            return None
        person = self.api.person_on(self.front, sender["id"]) if sender.get("id") is not None else None
        allowed_here = self.api.may_use(self.front, person)    # staff bound here reach its staff agent (person_on)
        if private and not edited:
            self.api.saw(self.front, sender)              # who writes to this bot (the Bot users page), never what
        joining = re.match(r"^/start\s+([A-Za-z0-9_-]{6,64})\s*$", text)
        if private and joining and not sound and joining.group(1).startswith("emp_"):   # a Staff page link: their account
            return self.api.register_employee(self.front, joining.group(1)[4:], sender)   # bound, no access by itself
        if private and joining and not sound:
            return self._accept_invite(sender, joining.group(1), person)
        if private and not allowed_here and person is None and not edited and self.api.customer_agent(self.front):
            return self._customer(msg, text) if text and not sound and not paper and place is None else None
        if private and not allowed_here:                  # nothing reaches an agent; a stranger hears, once a day,
            return self.api.waiting_note(sender) if person is None and not edited else None   # that it reached us
        if place is not None:                             # a location: only for the packages that take one
            return self._located(msg, place, person) if private else None
        who = person if allowed_here else None
        if text.startswith("/") and not sound and not paper:   # a package's command (/davomat …), where it is switched on
            done = self._package_command(msg, text, person if (allowed_here or not private) else None, private)
            if done is not False:
                return done
        chat_ref, sender_ref = self._refs(msg, person)
        group_agent = None if private else self.api.group_agent(self.front, chat_id)
        if private:
            scope = self.api.principal(self.front, who, app=False) if who else set()
        else:                                             # the group's department, the same for everyone there
            try:
                scope = self.api.group_scope(self.front, chat_id)
            except FrontError:
                return None
        if private and who:
            self.sync_menu(who)
        if private and who is not None and scope is not None and not scope and (sound or paper or not re.match(
                r"^/(start|help|til|lang|language|approve|reject|forget)(@\w+)?(\s|$)", text, re.I)):
            return self.api.no_agents_note(self.front, who)     # their roles reach no agent: what they can use instead
        if sound:
            return self._voice(msg, sound, text, private, who, scope, group_agent, None if private else chat_id)
        if paper:
            return self._paper_message(msg, paper, text, private, who, scope, group_agent, None if private else chat_id)
        invite = re.match(r"^/invite(?:@\w+)?(?:\s+(.*))?$", text, re.S)
        if invite:                                        # private chat only: a link posted in a group could be used by anyone there
            return self._invite(person, invite.group(1) or "") if private else None
        freeze = re.match(r"^/(freeze|unfreeze)(@\w+)?\s*$", text)
        if freeze:                                        # the owner stops every action at once; agents still answer
            if not (private and person and person.get("owner")):
                return None
            try:
                return self.api.freeze(self.front, person, freeze.group(1) == "freeze")
            except FrontError as exc:
                return str(exc)
        if re.match(r"^/people(@\w+)?\s*$", text):
            return self._people_text() if private and person and person.get("owner") else None
        if re.match(r"^/agents(@\w+)?\s*$", text):
            return self._agents_text(scope) if private and who else None

        if re.match(r"^/(approve|reject)(@\w+)?(\s+\D.*)?\s*$", text, re.S):     # no number ("/approve N"): what waits
            return self._waiting_text(person) if allowed_here else None
        language = re.match(r"^/(til|lang|language)(@\w+)?(?:\s+(uz|ru|en))?\s*$", text, re.I)
        if language and who:
            if not language.group(3):
                self.send(chat_id, self.api.say("lang_choose"), buttons=LANGUAGE_BUTTONS)
                return None
            choice = language.group(3).lower()
            try:
                changed = self.api.set_language(self.front, person, choice)
            except FrontError as exc:
                return str(exc)
            if msg.get("button_message"):
                try:
                    self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=msg["button_message"],
                              reply_markup={"inline_keyboard": []})
                except Exception:  # noqa: BLE001
                    pass
            try:
                self.sync_menu(changed, force=True)       # the "/" menu in the new language
            except Exception:  # noqa: BLE001 - a menu never stops the answer
                pass
            with self.engine.reading(choice):
                return self.api.say("lang_set")
        m = re.match(r"^/(approve|reject)\s+(\d+)", text)
        if m:
            try:
                said = self.api.decide(self.front, person, int(m.group(2)), m.group(1) == "approve",
                                       chat=chat_ref, sender=sender_ref)
            except FrontError as exc:
                return str(exc)
            if msg.get("button_message"):                 # decided with a button: that message's buttons go away
                try:
                    self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=msg["button_message"],
                              reply_markup={"inline_keyboard": []})
                except Exception:  # noqa: BLE001 - the decision stands; a button left behind only answers "decided"
                    pass
            return said
        decision = GROUP_DECISION.match(text)               # the owner's button under a new group's notice
        if decision:
            return self._decide_group(msg, person, decision) if private else None
        if re.match(r"^/(start|help)(@\w+)?\s*$", text):
            self._current.pop(chat_id, None)
            return self.help_text(scope, who) if (allowed_here or not private) else None
        if re.match(r"^/new(@\w+)?\s*$", text):            # a fresh context with whoever this chat talks to
            last = self.api.last_agent(self.front, chat_id)          # the agent a plain question last went to
            if private:
                agent = self._private_agent(chat_id, scope, person) or (last if last and (scope is None or last in scope)
                                                                        else self._chat_agent(chat_id, scope, person))
            else:
                agent = last if last and self.api.group_routes(self.front, chat_id) and last in scope else group_agent
            if not who or not agent:
                return None
            self.api.new_conversation(chat_ref, agent)
            return self.api.say("conv_new", name=self._agent_name(agent))
        forget = re.match(r"^/forget(@\w+)?(?:\s+(\S+))?\s*$", text)
        if forget:                                        # a private chat's messages deleted, after a confirmation
            if not who:
                return None
            if not self.api.may_delete(who):                # the company keeps its people's messages
                return self.api.say("forget_not_allowed")
            if not private:
                return self.api.say("forget_private")
            if (forget.group(2) or "").lower() not in ("yes", "ha", "да"):
                return self.api.say("forget_confirm")
            self._current.pop(chat_id, None)
            return self.api.say("forget_done", n=self.api.forget_chat(chat_ref))
        if private:
            switched = self._switch(chat_id, text, scope,     # a bare "/ceo": this chat talks to the CEO from now on
                                    lambda agent, why: self.api.refused(self.front, chat_ref, who, agent, text, why, sender_ref,
                                                                        str(msg.get("message_id") or "")))
            if switched:
                return switched
        direct = self._addressed(text, scope)                # "/yuridik …", "/jamshid …": straight to that department / person
        if direct and direct[0] is None:                     # a real name, but not for this bot, this person or this group
            self.api.refused(self.front, chat_ref, who, direct[3], text, direct[2], sender_ref, str(msg.get("message_id") or ""))
            if not private:                                  # a group works with its department only, for everyone
                return self._group_only(chat_id)
            key = "out_of_reach" if direct[2] == "reach" else "forbidden"
            return self.api.say(key, examples=self._examples(scope))

        if not private:
            username = (self.me or {}).get("username", "")
            mentioned = username and f"@{username}".lower() in text.lower()
            replied = (msg.get("reply_to_message") or {}).get("from", {}).get("username") == username
            listens = self._listens(msg, chat_id, username)
            if not (mentioned or replied or text.startswith("/ask") or direct or listens):
                return None
            text = re.sub(r"^/ask(@\w+)?\s*", "", text).replace(f"@{username}", "").strip()
            direct = direct or self._addressed(text, scope)
            if direct and direct[0] is None:
                self.api.refused(self.front, chat_ref, who, direct[3], text, direct[2], sender_ref,
                                 str(msg.get("message_id") or ""))
                return self._group_only(chat_id)
            agent = direct[0] if direct else group_agent
            if not agent:
                return None
        else:
            agent = direct[0] if direct else self._private_agent(chat_id, scope, person)
        routed = not direct and (agent is None if private else self.api.group_routes(self.front, chat_id))
        if direct:
            text = direct[1]
        elif not edited:                                  # a usual question in a few words: its package command, at once
            quick = self.api.quick_command(text)
            if quick:
                done = self._package_command(msg, quick, person if (allowed_here or not private) else None, private,
                                             quiet=True, lang=self.api.quick_lang(text))
                if done is not False:
                    return done
        try:
            trace = f"tg-{secrets.token_hex(8)}"
            with self.working(chat_id, None if private else msg.get("message_id"), private, trace):
                turn = self.api.ask(self.front, text, person=who, agent=agent, where="private chat" if private else "the group",
                                    anonymous=not private, display=sender.get("first_name", "someone"),
                                    group=None if private else chat_id,
                                    chat=chat_ref, sender=sender_ref, message_id=str(msg.get("message_id") or "") or None,
                                    trace=trace, route=routed)
        except FrontError as exc:
            if exc.code == "no_agents":                       # CompanyAPI refused: their roles reach no agent
                return str(exc)
            if exc.code in ("forbidden", "reach"):
                self.api.refused(self.front, chat_ref, who, exc.agent, text, exc.code, sender_ref,
                                 str(msg.get("message_id") or ""))
            if exc.code in ("forbidden", "reach") and not private:
                return self._group_only(chat_id)
            if exc.code == "forbidden" and (private or who):
                return self.api.say("forbidden", examples=self._examples(scope))
            if exc.code == "license" and who:                 # the company is stopped: its people are told why
                return str(exc)
            return None                                       # e.g. an owner-only bot added to a group: stay silent
        return turn.text or None

    @contextmanager
    def working(self, chat_id: str, reply_to: Optional[int] = None, private: bool = False,
                trace: Optional[str] = None) -> Iterator[Optional[Progress]]:
        """While the AI works, "typing…" in the chat and: in a private chat, a live draft of what the agents are doing
        (Progress; the steps of the run `trace` feed it); in a group, where Telegram has no drafts, or when it refuses
        one, a ⏳ message deleted when the work ends, answer or error. Yields the draft (None for the ⏳)."""
        placeholder = None
        progress: Optional[Progress] = Progress(self, chat_id) if private else None
        if progress is not None and not progress.start():
            progress = None
        if progress is None:
            try:
                extra = {"reply_parameters": {"message_id": reply_to, "allow_sending_without_reply": True}} if reply_to else {}
                placeholder = (self.call("sendMessage", chat_id=chat_id, text="⏳", **extra) or {}).get("message_id")
            except Exception:  # noqa: BLE001 — the answer matters, the hourglass does not
                pass
        if progress is not None and trace:
            self.progress[trace] = progress
        try:
            with self.typing(chat_id, progress):
                yield progress
        finally:
            if trace:
                self.progress.pop(trace, None)
            if placeholder:
                try:
                    self.call("deleteMessage", chat_id=chat_id, message_id=placeholder)
                except Exception:  # noqa: BLE001
                    pass

    def _addressed(self, text: str, scope: Optional[set] = None, bare: bool = False) -> Optional[tuple]:
        """("/yuridik shartnomani ko'rib chiq") → (yuridik head, "shartnomani ko'rib chiq", None, yuridik head);
        (None, …, "reach" | "forbidden", the agent that was named) when the name is real but this bot cannot reach it
        or this person may not ask it; None when the text is not addressed to anyone. `bare`: a command alone counts
        too (the caption of a voice message)."""
        from .api import FrontError
        rest = r"(?:\s+(.+))?" if bare else r"\s+(.+)"
        m = re.match(r"^/(?:(?:agent|to)(?:@\w+)?\s+)?([\w'’.-]+)(?:@\w+)?" + rest + "$", text, re.S)
        if not m or m.group(1).lower() in RESERVED:
            return None
        said = (m.group(2) or "").strip()
        try:
            agent = self.api.resolve(self.front, m.group(1), scope)
            return agent, said, None, agent
        except FrontError as exc:
            return (None, said, exc.code, exc.agent) if exc.code in ("reach", "forbidden") else None

    def _agent_name(self, agent_id: str) -> str:
        """The persona, then the role ("Saffon · Ijrochi AI (COO)"), as `hrapp front` shows agents."""
        a = self.engine.agents.get(agent_id, {})
        persona, name = a.get("persona"), a.get("name") or agent_id
        return f"{persona} · {name}" if persona and persona != name else name

    def _switch(self, chat_id: str, text: str, scope: Optional[set], refused=None) -> Optional[str]:
        """A bare "/ceo" (the "/" menu sends a command without a question): this private chat talks to that agent from
        now on, typed or spoken, until another is picked or it has been quiet for SWITCH_SECONDS. `refused(agent,
        reason)` is told when the name is real but off limits."""
        from .api import FrontError
        m = re.match(r"^/([\w'’.-]+)(?:@\w+)?\s*$", text)
        if not m or m.group(1).lower() in RESERVED:
            return None
        try:
            agent = self.api.resolve(self.front, m.group(1), scope)
        except FrontError as exc:
            if exc.code in ("reach", "forbidden"):
                if refused is not None:
                    refused(exc.agent, exc.code)
                return self.api.say("out_of_reach" if exc.code == "reach" else "forbidden", examples=self._examples(scope))
            return None                                       # not a name: an ordinary message
        self._current[chat_id] = (agent, time.time())
        return self.api.say("talking_to_voice" if self.api.takes_voice(agent) else "talking_to", name=self._agent_name(agent))

    def _private_agent(self, chat_id: str, scope: Optional[set], person: Optional[Dict[str, Any]]) -> Optional[str]:
        """Who a private message nobody was named in goes to: the agent a bare command switched this chat to (while
        recent and still allowed), else the agent the chat is bound to; None = the front's entry for this person."""
        agent, since = self._current.get(chat_id, (None, 0.0))
        if agent and time.time() - since <= SWITCH_SECONDS and self.api.can_reach(self.front, agent) \
                and (scope is None or agent in scope):
            self._current[chat_id] = (agent, time.time())
            return agent
        self._current.pop(chat_id, None)
        bound = self.chat_to_agent.get(chat_id)          # a private chat bound to one agent
        return bound if bound and (scope is None or bound in scope) and not (person or {}).get("owner") else None

    def _chat_agent(self, chat_id: str, scope: Optional[set], person: Optional[Dict[str, Any]]) -> Optional[str]:
        """Who a private chat is talking to right now: the switched-to or bound agent, else this person's entry."""
        from .api import FrontError
        agent = self._private_agent(chat_id, scope, person)
        if agent:
            return agent
        try:
            return self.api.entry_for(self.front, scope)
        except FrontError:
            return None

    def _customer(self, msg: Dict[str, Any], text: str) -> Optional[str]:
        """Someone who is not the company's, writing in a private chat on a front with `customers`: the customer agent
        alone answers them (CompanyAPI.ask(customer=True)), with the conversation kept like anyone's. /start is their
        hello. Commands, voice, files and locations are for the company's own people."""
        from .api import FrontError
        sender = msg.get("from") or {}
        if text.startswith("/") and not re.match(r"^/start(@\w+)?(\s|$)", text):
            return None
        question = "Assalomu alaykum" if text.startswith("/start") else text
        chat_ref, sender_ref = self._refs(msg, None)
        try:
            turn = self.api.ask(self.front, question, customer=True, where="a private chat with the company's bot",
                                display=sender.get("first_name") or sender.get("username") or "customer", chat=chat_ref,
                                sender=sender_ref, message_id=str(msg.get("message_id") or "") or None)
        except FrontError:
            return None
        return (turn.text or "").strip() or None

    def _refs(self, msg: Dict[str, Any], person: Optional[Dict[str, Any]]):
        """The chat and the account behind a message, as the conversation keeps them."""
        from .conversations import ChatRef, SenderRef
        chat, sender = msg["chat"], msg.get("from") or {}
        private = chat.get("type") == "private"
        title = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or None
        name = (person or {}).get("name") or sender.get("first_name") or sender.get("username") or str(sender.get("id"))
        return (ChatRef(self.front, str(chat["id"]), "private" if private else "group", title),
                SenderRef("telegram", str(sender.get("id")), str(name), sender.get("username"),
                          member_name=str(person["name"]) if person else None))

    # -------------------------------------------------------------- packages' chat commands (runtime/packages.py)
    def _package_command(self, msg: Dict[str, Any], text: str, person: Optional[Dict[str, Any]], private: bool,
                         quiet: bool = False, lang: Optional[str] = None) -> Any:
        """A package's command typed (or pressed as its button) here, through CompanyAPI.chat_command: False when it
        is not one (the message goes on as usual); else the reply is sent here — with its buttons, in a group in reply
        to the typed command — and None is returned, or the refusal's text. `quiet` (a quick phrase, not a typed
        command): a refusal is False too, so the question goes to the agent as before."""
        from .api import FrontError
        to = re.match(r"^/\w+@(\w+)", text)
        if to and to.group(1).lower() != str((self.me or {}).get("username") or "").lower():
            return False                                  # /davomat@another_bot: not for this bot
        chat_id = str(msg["chat"]["id"])
        try:
            reply = self.api.chat_command(self.front, text, msg.get("from") or {}, person, chat_id, private,
                                          package=msg.get("package"), button=bool(msg.get("button_message")), lang=lang)
        except FrontError as exc:
            return False if quiet else str(exc)
        if reply is None:                                  # not a package's command (a stale button: nothing)
            return False if msg.get("package") is None else None
        if not reply["text"].strip() and not reply["buttons"] and not reply.get("card"):
            return None
        reply_to = None if private or msg.get("button_message") else msg.get("message_id")
        if reply.get("rich") and self.send_rich(chat_id, reply["rich"], reply.get("card"), reply_to,
                                                buttons=self.keyboard(reply["buttons"])):
            return None
        if reply.get("card") and self.send_card(chat_id, reply["card"], reply["text"], reply_to,
                                                 buttons=self.keyboard(reply["buttons"])):
            return None
        if reply.get("replace") and msg.get("button_message") and self._replace(chat_id, msg["button_message"], reply):
            return None
        self.send(chat_id, reply["text"] or "…", reply_to, buttons=self.keyboard(reply["buttons"]))
        return None

    def _replace(self, chat_id: str, message_id: Any, reply: Dict[str, Any]) -> bool:
        """A package's step put in place of the message whose button was pressed (packages.reply "replace"): one
        message that changes, not a new one per press. False (send it as new) when Telegram will not edit it."""
        text = str(reply.get("text") or "…")
        if len(text) > 4000:
            return False
        markup = self.keyboard(reply.get("buttons")) or {"inline_keyboard": []}
        for fields in ({"text": tg_html(text), "parse_mode": "HTML"}, {"text": text}):
            try:
                self.call("editMessageText", chat_id=chat_id, message_id=message_id, reply_markup=markup, **fields)
                return True
            except TelegramError as exc:
                if "not modified" in str(getattr(exc, "description", "") or exc).lower():
                    return True
                if exc.code != 400:
                    return False
            except Exception:  # noqa: BLE001 — not editable: a new message
                return False
        return False

    def _located(self, msg: Dict[str, Any], place: Dict[str, Any], person: Optional[Dict[str, Any]]) -> None:
        """A location shared in a private chat (or a live location's update), through CompanyAPI.location to the
        packages that take positions (the attendance check); their reply is sent here. The position goes nowhere else:
        not to an agent, not to the journal (`_journaled`), not to a log."""
        from .api import FrontError
        chat_id = str(msg["chat"]["id"])
        if chat_id != str((msg.get("from") or {}).get("id")):     # a private chat is its sender's own, nobody else's
            return None
        forwarded = any(msg.get(k) for k in ("forward_origin", "forward_date", "forward_from", "forward_sender_name"))
        try:
            reply = self.api.location(self.front, msg.get("from") or {}, person, chat_id, place,
                                      edited=bool(msg.get("edited")), forwarded=forwarded,
                                      sent=msg.get("edit_date") or msg.get("date"))
        except FrontError as exc:
            if not msg.get("edited"):
                self.send(chat_id, str(exc))
            return None
        if reply and (reply["text"].strip() or reply["buttons"]):
            self.send(chat_id, reply["text"] or "…", buttons=self.keyboard(reply["buttons"]))
        return None

    def _group_menus(self) -> None:
        """Each approved group of this bot where a package's feature is on gets its own "/" menu: the commands for its
        department, then the packages' commands switched on there (a change applies after a restart)."""
        from ..groups import feature_on
        hub = getattr(self.engine, "hub", None)
        if hub is None or not hub.chat_commands:
            return
        lang = self.api.lang
        for g in self.api.groups():
            if g["front"] != self.front or g["status"] != "approved" or not self.api.group_agent(self.front, g["chat"]):
                continue
            mine = []
            for name, spec in hub.chat_commands.items():
                if name == spec.name and spec.feature and feature_on(g, spec.feature) is not None:
                    said = spec.help.get(lang) or spec.help.get("en") or name
                    mine.append({"command": name, "description": str(said)[:256]})
            if not mine:
                continue
            try:
                with self.engine.reading(lang):
                    commands = mine + self._commands(self.api.group_scope(self.front, g["chat"]))
                self.call("setMyCommands", commands=commands[:100], scope={"type": "chat", "chat_id": int(g["chat"])})
            except Exception as exc:  # noqa: BLE001 — a menu never stops the company
                self._audit("menu_failed", {"chat": g["chat"], "error": str(exc)[:200]})

    # -------------------------------------------------------------- groups (docs/fronts.md → Groups)
    def _group_open(self, msg: Dict[str, Any]) -> bool:
        """Whether a group message may go further: the group is approved for a department this bot reaches. Anything
        else stays silent. A group the company has not seen (or that the bot had left) is listed as pending — said once
        in the group, and the owner is told; a blocked one is left. A group that became a supergroup (a new chat id)
        keeps what it had."""
        chat = msg["chat"]
        chat_id = str(chat["id"])
        if msg.get("migrate_to_chat_id") or msg.get("migrate_from_chat_id"):
            old, new = ((chat_id, str(msg["migrate_to_chat_id"])) if msg.get("migrate_to_chat_id")
                        else (str(msg["migrate_from_chat_id"]), chat_id))
            self.api.group_moved(self.front, old, new, str(chat.get("title") or ""))
            return False
        if msg.get("new_chat_title"):
            self.api.group_retitled(self.front, chat_id, str(msg["new_chat_title"]))
        if self.api.group_agent(self.front, chat_id):
            return True
        g = self.api.group(self.front, chat_id)
        if g is not None and g["status"] == "blocked":
            self._leave(chat_id)
        elif g is None or g["status"] != "approved":       # approved, but its department gone or not for this bot: silent
            entry = self.api.group_seen(self.front, chat, msg.get("from") or {})
            if entry:
                self._announce_group(chat, entry)
        return False

    def _member_changed(self, msg: Dict[str, Any]) -> None:
        """my_chat_member: the bot was added to a group (listed as pending unless the company decided already; a
        blocked group is left again), or removed from it (`left`). Private chats (a person blocking the bot) are not
        groups."""
        from ..groups import GONE_STATUSES, MEMBER_STATUSES
        chat = msg["chat"]
        if chat.get("type") == "private":
            return None
        chat_id = str(chat["id"])
        change = msg.get("member_change") or {}
        if change.get("new") in GONE_STATUSES:
            self.api.group_left(self.front, chat_id)
        elif change.get("new") in MEMBER_STATUSES and change.get("old") not in MEMBER_STATUSES:
            g = self.api.group(self.front, chat_id)
            if g is not None and g["status"] == "blocked":
                self._leave(chat_id)
                return None
            entry = self.api.group_seen(self.front, chat, msg.get("from") or {}, joined=True)
            if entry:
                self._announce_group(chat, entry)
        return None

    def _announce_group(self, chat: Dict[str, Any], entry: Dict[str, Any]) -> None:
        """A group just listed as pending: once in the group, in the company's language, that it waits for the
        company's approval; and to the owner, in their language, who added the bot where, with a button per department
        this bot reaches (approve the group for it) and Block."""
        chat_id = str(chat["id"])
        company = (self.engine.org.get("company") or {}).get("name") or ""
        with self.engine.reading(self.api.lang):
            try:
                self.send(chat_id, self.api.say("group_waiting", company=company))
            except Exception as exc:  # noqa: BLE001 — the owner is still told
                self._audit("group_notice_failed", {"chat": chat_id, "error": str(exc)[:200]})
        if not self.owner_chat:
            return
        owner = self.api.person(telegram_id=self.owner_chat) if re.fullmatch(r"\d+", str(self.owner_chat)) else None
        with self.engine.reading(self.api.language_of(owner) if owner else None):
            text = self.api.say("group_new_owner", title=entry.get("title") or chat.get("title") or chat_id,
                                who=entry.get("added_by") or "—")
            try:
                self.send(str(self.owner_chat), text, buttons=self._group_buttons(chat_id))
            except Exception as exc:  # noqa: BLE001 — the Groups page lists it either way
                self._audit("group_notice_failed", {"chat": chat_id, "to": "owner", "error": str(exc)[:200]})

    def _group_buttons(self, chat_id: str) -> Dict[str, Any]:
        """Approve for a department (two to a row), and Block: a press is read as /group_approve or /group_block typed
        by whoever pressed it (only the owner may)."""
        row: List[Dict[str, str]] = []
        rows: List[List[Dict[str, str]]] = []
        for dept in self.api.departments(self.front):
            data = f"grp:ok:{chat_id}:{dept}"
            if len(data.encode()) > 64 or not BUTTON.fullmatch(data):     # Telegram's limit for a button's data
                continue
            row.append({"text": str(self.engine.org["departments"][dept].get("name") or dept)[:60], "callback_data": data})
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([{"text": self.api.say("group_block_button"), "callback_data": f"grp:no:{chat_id}"}])
        return {"inline_keyboard": rows}

    def _decide_group(self, msg: Dict[str, Any], person: Optional[Dict[str, Any]], decision: "re.Match[str]") -> str:
        """The owner approves a new group for a department, or blocks it (CompanyAPI.decide_group checks who). The
        buttons go away; an approved group is told what it is for, a blocked one is left."""
        from .api import FrontError
        action, group_chat, dept = decision.group(1), decision.group(2), decision.group(3)
        if action == "approve" and not dept:
            return self.api.say("group_missing")
        try:
            done = self.api.decide_group(self.front, person, group_chat, department=dept, block=action == "block")
        except FrontError as exc:
            return str(exc)
        if msg.get("button_message"):
            try:
                self.call("editMessageReplyMarkup", chat_id=str(msg["chat"]["id"]), message_id=msg["button_message"],
                          reply_markup={"inline_keyboard": []})
            except Exception:  # noqa: BLE001 — the decision stands
                pass
        title = done.get("title") or group_chat
        if action == "block":
            self._leave(group_chat)
            return self.api.say("group_blocked_owner", title=title)
        name = self.api.group_department(self.front, group_chat)
        with self.engine.reading(self.api.lang):
            try:
                self.send(group_chat, self.api.say("group_approved", department=name))
            except Exception:  # noqa: BLE001 — approved either way
                pass
        return self.api.say("group_approved_owner", title=title, department=name)

    def _group_only(self, chat_id: str) -> str:
        """The polite refusal in a group asked for something outside its department: what the group is for."""
        return self.api.say("group_only", department=self.api.group_department(self.front, chat_id))

    def _leave(self, chat_id: str) -> None:
        """Leave a blocked group, when Telegram allows it (an error is only noted)."""
        try:
            self.call("leaveChat", chat_id=int(chat_id) if re.fullmatch(r"-?\d+", chat_id) else chat_id)
        except Exception as exc:  # noqa: BLE001
            self._audit("group_leave_failed", {"chat": chat_id, "error": str(exc)[:200]})

    # -------------------------------------------------------------- files
    def _paper_message(self, msg: Dict[str, Any], paper: Dict[str, Any], caption: str, private: bool, who: Optional[Dict[str, Any]],
                       scope: Optional[set], group_agent: Optional[str], group: Optional[str]) -> Optional[str]:
        """A document or a photo (docs/files.md): addressed exactly like text, read into text (runtime/attachments.py),
        then asked with what it says as data. In a group only when the bot is named or replied to, like a voice message."""
        from .api import FrontError
        chat_id = str(msg["chat"]["id"])
        username = (self.me or {}).get("username", "")
        direct = self._addressed(caption, scope, bare=True) if caption else None
        if not private:
            mentioned = bool(username) and f"@{username}".lower() in caption.lower()
            replied = (msg.get("reply_to_message") or {}).get("from", {}).get("username") == username
            listens = self._listens(msg, chat_id, username)
            if not (mentioned or replied or direct or listens or caption.startswith("/ask")) or (direct and direct[0] is None):
                return None
            agent = direct[0] if direct else group_agent
            if not agent:
                return None
        elif direct and direct[0] is None:
            person = self.api.person(telegram_id=(msg.get("from") or {}).get("id"))
            chat_ref, sender_ref = self._refs(msg, person)
            self.api.refused(self.front, chat_ref, who, direct[3], caption or "(file)", direct[2], sender_ref,
                             str(msg.get("message_id") or ""))
            return self.api.say("out_of_reach" if direct[2] == "reach" else "forbidden", examples=self._examples(scope))
        else:
            agent = direct[0] if direct else self._private_agent(chat_id, scope, who)
        said = direct[1] if direct else re.sub(r"^/ask(@\w+)?\s*", "", caption).replace(f"@{username}", "").strip()
        try:
            trace = f"tg-{secrets.token_hex(8)}"
            with self.working(chat_id, None if private else msg.get("message_id"), private, trace) as progress:
                if progress is not None:
                    progress.add(self.api.say("step_read"))
                read_ = self._read_paper(paper, agent)
                chat_ref, sender_ref = self._refs(msg, self.api.person(telegram_id=(msg.get("from") or {}).get("id")))
                turn = self.api.ask(self.front, attachments.framed(paper["name"], read_, said), person=who, agent=agent,
                                    where="private chat" if private else "the group", anonymous=not private,
                                    display=(msg.get("from") or {}).get("first_name", "someone"), group=group,
                                    chat=chat_ref, sender=sender_ref, message_id=str(msg.get("message_id") or "") or None,
                                    trace=trace)
        except attachments.FileRefused as exc:
            return self.api.say(exc.code)
        except FrontError as exc:
            if exc.code == "forbidden" and (private or who):
                return self.api.say("forbidden", examples=self._examples(scope))
            if exc.code == "license" and who:
                return str(exc)
            return None
        return (turn.text or "").strip() or None

    def _read_paper(self, paper: Dict[str, Any], agent: Optional[str]) -> Dict[str, Any]:
        """Download the file into a temporary file only this user can read, get its text, delete it."""
        if (paper.get("size") or 0) > attachments.MAX_BYTES:
            raise attachments.FileRefused("file_too_big")
        suffix = Path(paper["name"]).suffix.lower()
        if suffix not in attachments.IMAGES and suffix not in DOCUMENT_TYPES:
            raise attachments.FileRefused("file_type")      # refused before anything is downloaded
        try:
            info = self.call("getFile", file_id=paper["file_id"])
            data = self.fetch_file(info["file_path"])
        except (TelegramError, httpx.HTTPError, KeyError, TypeError) as exc:
            # never str(exc) of a download: the file address carries the bot token
            detail = exc.description if isinstance(exc, TelegramError) else type(exc).__name__
            self.engine.store.audit(f"front:{self.front}", "file_refused", {"agent": agent, "error": detail})
            raise attachments.FileRefused("file_failed") from None
        fd, path = tempfile.mkstemp(prefix="hrapp-file-", suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            return attachments.read(self.engine, path, paper["name"], agent)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    # -------------------------------------------------------------- voice messages
    def _voice(self, msg: Dict[str, Any], sound: Dict[str, Any], caption: str, private: bool, who: Optional[Dict[str, Any]],
               scope: Optional[set], group_agent: Optional[str], group: Optional[str]) -> Optional[str]:
        """A voice message (or an audio file): addressed exactly like text, turned into text only for an agent that
        takes voice (company.yaml `voice:`), then asked as if it had been typed. `group`: the approved group it was
        sent in (its department is the limit)."""
        from .api import FrontError
        chat_id = str(msg["chat"]["id"])
        username = (self.me or {}).get("username", "")
        direct = self._addressed(caption, scope, bare=True) if caption else None
        if not private:
            mentioned = bool(username) and f"@{username}".lower() in caption.lower()
            replied = (msg.get("reply_to_message") or {}).get("from", {}).get("username") == username
            listens = self._listens(msg, chat_id, username)
            if not (mentioned or replied or direct or listens or caption.startswith("/ask")) or (direct and direct[0] is None):
                return None
            agent = direct[0] if direct else group_agent
            if not agent:
                return None
            routed = not direct and self.api.group_routes(self.front, chat_id)
        elif direct and direct[0] is None:
            person = self.api.person(telegram_id=(msg.get("from") or {}).get("id"))
            chat_ref, sender_ref = self._refs(msg, person)
            self.api.refused(self.front, chat_ref, who, direct[3], caption or "(voice)", direct[2], sender_ref,
                             str(msg.get("message_id") or ""))
            return self.api.say("out_of_reach" if direct[2] == "reach" else "forbidden", examples=self._examples(scope))
        else:
            agent = direct[0] if direct else self._private_agent(chat_id, scope, who)
            routed = agent is None                       # nobody named, switched to or bound: whose work it is answers
            if agent is None:
                try:
                    agent = self.api.voice_entry(self.front, scope)
                except FrontError:
                    return self._voice_off(None, scope)
        said = direct[1] if direct else re.sub(r"^/ask(@\w+)?\s*", "", caption).replace(f"@{username}", "").strip()
        try:
            self.api.voice_ready(self.front, agent, sound.get("duration"))   # refused before anything is downloaded or paid
            trace = f"tg-{secrets.token_hex(8)}"
            with self.working(chat_id, None if private else msg.get("message_id"), private, trace) as progress:
                if progress is not None:
                    progress.add(self.api.say("step_listen"))
                heard = self._transcribe(sound, agent)
                quick = None if (said or direct) else self.api.quick_command(heard)
                if quick:                                    # a usual question said aloud: its package command, at once
                    try:
                        reply = self.api.chat_command(self.front, quick, msg.get("from") or {}, who, chat_id, private,
                                                      lang=self.api.quick_lang(heard))
                    except FrontError:
                        reply = None                         # not allowed here: the agent answers, as before
                    if reply and (reply["text"].strip() or reply["buttons"]):
                        shown = reply["text"]
                        if self.api.voice.get("show_transcript", True):
                            shown = f"🎤 «{_clip(heard)}»\n\n{shown}".strip()
                        self.send(chat_id, shown or "…", None if private else msg.get("message_id"),
                                  buttons=self.keyboard(reply["buttons"]))
                        return None
                chat_ref, sender_ref = self._refs(msg, self.api.person(telegram_id=(msg.get("from") or {}).get("id")))
                turn = self.api.ask(self.front, f"{said}\n\n{heard}" if said else heard, person=who, agent=agent,
                                    where="private chat" if private else "the group", anonymous=not private,
                                    display=(msg.get("from") or {}).get("first_name", "someone"), group=group, voice=True,
                                    chat=chat_ref, sender=sender_ref, message_id=str(msg.get("message_id") or "") or None,
                                    trace=trace, route=routed)
                agent = turn.agent or agent                  # the agent the router chose, when it chose one
                if (turn.text or "").strip() and self.api.answers_aloud(agent):
                    self._said.voice = (agent, turn.text)     # spoken after the text is sent (see _answer)
        except FrontError as exc:
            if exc.code == "forbidden" and (private or who):
                return self.api.say("forbidden", examples=self._examples(scope))
            if exc.code == "license" and who:
                return str(exc)
            if exc.code == "voice_off":
                return self._voice_off(agent, scope)
            return str(exc) if exc.code.startswith("voice_") else None
        answer = (turn.text or "").strip()
        if self.api.voice.get("show_transcript", True):
            answer = f"🎤 «{_clip(heard)}»\n\n{answer}".strip()
        return answer or None

    def _transcribe(self, sound: Dict[str, Any], agent: str) -> str:
        """Download the audio from Telegram into a temporary file only this user can read, get its text, delete it."""
        from .api import FrontError
        try:
            info = self.call("getFile", file_id=sound["file_id"])
            data = self.fetch_file(info["file_path"])
        except (TelegramError, httpx.HTTPError, KeyError, TypeError) as exc:
            # never str(exc) of a download: the file address carries the bot token
            detail = exc.description if isinstance(exc, TelegramError) else type(exc).__name__
            self.engine.store.audit(f"front:{self.front}", "voice_failed", {"agent": agent, "error": detail})
            raise FrontError(self.api.say("voice_failed"), "voice_failed") from None
        suffix = Path(str(info.get("file_path") or "")).suffix.lower()
        suffix = ".ogg" if suffix in ("", ".oga", ".opus") else suffix      # speech services know Telegram voice as .ogg
        fd, path = tempfile.mkstemp(prefix="hrapp-voice-", suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            return self.api.hear(self.front, path, agent, sound.get("duration"))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def fetch_file(self, file_path: str) -> bytes:
        """A file Telegram keeps for this bot (getFile's file_path); bots may download up to 20 MB. A download whose
        connection broke on the way is tried again (it changes nothing); a refusal (404) is not."""
        for attempt in range(RETRIES + 1):
            try:
                r = httpx.get(FILE_URL.format(token=self.token, path=file_path), timeout=60)
                break
            except httpx.TransportError:
                if attempt == RETRIES:
                    raise
                time.sleep(0.5 * 2 ** attempt)
        r.raise_for_status()
        return r.content

    def _voice_names(self, scope: Optional[set]) -> List[str]:
        """How this person reaches the agents that take voice: their "/" command, or their name."""
        commands = {aid: cmd for cmd, aid in self._menu(scope)}
        return [f"/{commands[a]}" if a in commands else self._agent_name(a) for a in self.api.voice_agents(self.front, scope)]

    def _voice_off(self, agent: Optional[str], scope: Optional[set]) -> str:
        names = self._voice_names(scope)
        if not agent or not names:
            return self.api.say("voice_none")
        return self.api.say("voice_off", name=self._agent_name(agent), who=", ".join(names))

    def _menu(self, scope: Optional[set] = None) -> List[tuple]:
        """(command, agent id) pairs to offer: departments this bot reaches (and this person may ask, given `scope`);
        on a narrower bot, or for a person with limits, the individual people too."""
        org = self.engine.org
        ok = (lambda a: self.api.can_reach(self.front, a) and (scope is None or a in scope))   # noqa: E731
        out: List[tuple] = []
        for cmd in ("ceo", "coo"):
            if ok(f"leadership.{cmd}"):
                out.append((cmd, f"leadership.{cmd}"))
        for dept in self.api.departments(self.front, scope):
            if dept != "leadership" and re.fullmatch(r"[a-z0-9_]{1,32}", dept):
                out.append((dept, self.engine.head_of(dept)))
        if "*" not in self.api._reach(self.front) or scope is not None:     # e.g. the HR bot: /rauf, /bexruz …
            taken = {c for c, _ in out}
            listed = {a for _, a in out}
            for aid in self.api.reach(self.front):
                persona = re.sub(r"[^a-z0-9_]", "", str(org["agents"][aid].get("persona") or "").lower())
                if persona and persona not in taken and aid not in listed and ok(aid):
                    out.append((persona, aid))
                    taken.add(persona)
        return out

    def _examples(self, scope: Optional[set] = None) -> str:
        cmds = [f"/{c}" for c, _ in self._menu(scope)]
        return ", ".join(cmds[:8]) + (" …" if len(cmds) > 8 else "") if cmds else "—"

    def _listens(self, msg: Dict[str, Any], chat_id: str, username: str) -> bool:
        """A group that listens (CompanyAPI.group_listens) takes this message without being named — unless it answers
        another person or names someone else (@another_bot, @colleague): then it is not for this bot."""
        to = (msg.get("reply_to_message") or {}).get("from") or {}
        if to and to.get("username") != username:
            return False
        named = {n.lower() for n in re.findall(r"(?<![\w@.])@(\w{3,32})", msg.get("text") or msg.get("caption") or "")}
        if named and username.lower() not in named:
            return False
        return self.api.group_listens(self.front, chat_id)

    def help_text(self, scope: Optional[set] = None, person: Optional[Dict[str, Any]] = None) -> str:
        if person is not None and scope is not None and not scope:     # roles that reach no agent: what they can use
            return self.api.no_agents_note(self.front, person)
        try:
            entry = self.engine.agents.get(self.api.entry_for(self.front, scope), {})
        except Exception:  # noqa: BLE001 — a person with nothing to ask still gets the help
            entry = {}
        who = entry.get("persona") or entry.get("name") or "COO"
        key = "help" if "*" in self.api._reach(self.front) and scope is None else "help_scoped"
        text = self.api.say(key, coo=who, examples=self._examples(scope), bot=(self.me or {}).get("username", "bot"))
        voice = self._voice_names(scope)
        text += ("\n" + self.api.say("help_voice", who=", ".join(voice))) if voice else ""
        own = self.api.own_commands(self.front, person)          # what their roles give besides the agents
        if own:
            text += "\n" + self.api.say("help_own", commands=", ".join(f"/{c.name}" for c in own))
        text += "\n" + self.api.say("help_saved")              # everyone is told their messages are kept
        return text + ("\n" + self.api.say("help_forget") if self.api.may_delete(person) else "")

    def _commands(self, scope: Optional[set] = None, person: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
        """The "/" menu: how to use, whom they may ask, the packages' commands their roles give (`person`), then the
        bot's own commands. Someone whose roles reach no agent gets only what they can use."""
        org = self.engine.org
        lang = self.engine.reader_lang()
        own = [{"command": c.name, "description": str(c.help.get(lang) or c.help.get("en") or c.name)[:256]}
               for c in self.api.own_commands(self.front, person)]
        commands = [{"command": "help", "description": self.api.say("cmd_help")}]
        if person is not None and scope is not None and not scope:
            commands += own
            commands.append({"command": "til", "description": self.api.say("cmd_lang")})
            if person.get("approver_for"):
                commands += [{"command": "approve", "description": self.api.say("cmd_approve")},
                             {"command": "reject", "description": self.api.say("cmd_reject")}]
            return commands[:100]
        for cmd, aid in self._menu(scope):
            a = org["agents"].get(aid, {})
            dept = org["departments"].get(cmd)
            name = dept["name"] if dept else (cmd.upper() if cmd in ("ceo", "coo") else a.get("name", cmd))
            commands.append({"command": cmd, "description": self.api.say("cmd_dept", name=name)[:256]})
        commands += own
        commands += [{"command": "til", "description": self.api.say("cmd_lang")},
                     {"command": "new", "description": self.api.say("cmd_new")},
                     {"command": "agents", "description": self.api.say("cmd_agents")},
                     {"command": "approve", "description": self.api.say("cmd_approve")},
                     {"command": "reject", "description": self.api.say("cmd_reject")},
                     {"command": "invite", "description": self.api.say("cmd_invite")}]
        return commands[:100]

    def register_commands(self) -> None:
        """Telegram's "/" menu: what this bot reaches, for everyone; then each person with limits gets their own menu
        (a per-chat menu, so nobody sees departments they may not ask)."""
        self.call("setMyCommands", commands=self._commands())
        for p in self.api.users(self.front):
            try:
                self.sync_menu(p, force=True)
            except Exception:  # noqa: BLE001 — a menu never stops the company
                pass
        self._group_menus()

    def sync_menu(self, person: Dict[str, Any], force: bool = False) -> None:
        """Give this person's private chat the menu of what they may ask; people without limits get the bot's own
        menu back. Calls Telegram only when it changed (or on start, `force`)."""
        tid = person.get("telegram_id")
        if not tid:
            return
        tid = int(tid)
        scope = self.api.principal(self.front, person)
        limits = None if scope is None or self.api.can_ask(person) is None else tuple(sorted(scope))
        lang = self.api.language_of(person)
        own_language = lang != self.api.language_of(None)
        own = tuple(c.name for c in self.api.own_commands(self.front, person))      # what their roles give
        sign = (limits, lang, own)
        if not force and tid in self._menus and self._menus[tid] == sign:
            return
        if not force and tid not in self._menus and limits is None and not own_language and not own:
            self._menus[tid] = sign                      # first message, no limits: the bot's menu already fits
            return
        chat_scope = {"type": "chat", "chat_id": tid}
        try:
            if limits is None and not own_language and not own:
                self.call("deleteMyCommands", scope=chat_scope)
            else:
                with self.engine.reading(lang):
                    self.call("setMyCommands", commands=self._commands(None if limits is None else set(limits), person),
                              scope=chat_scope)
        finally:
            self._menus[tid] = sign

    @contextmanager
    def typing(self, chat_id: str, progress: Optional[Progress] = None, action: str = "typing") -> Iterator[None]:
        """Show "typing…" in the chat for as long as the AI works (Telegram clears it after 5 seconds or less, so it is
        repeated every TYPING_EVERY seconds), and keep the live draft fresh. When the work ends nothing more is sent, so
        no draft can come after the answer."""
        stop = threading.Event()

        def keep_typing() -> None:
            due = 0.0
            while not stop.is_set():
                if time.monotonic() >= due:
                    due = time.monotonic() + TYPING_EVERY
                    try:
                        self.call("sendChatAction", chat_id=chat_id, action=action)
                    except Exception:  # noqa: BLE001 — a missing indicator must never break the answer
                        pass
                if progress is not None and not stop.is_set():
                    progress.tick()
                stop.wait(0.5)

        thread = threading.Thread(target=keep_typing, daemon=True)
        thread.start()
        try:
            yield
        finally:
            if progress is not None:
                progress.stop()
            stop.set()
            thread.join(5)                                   # a draft on its way lands before the answer, not after it

    def _step(self, kind: str, event: Dict[str, Any]) -> None:
        """One step of a run (engine.hub): into the live draft of the question it belongs to, if any."""
        trace = self.engine.trace()
        progress = self.progress.get(trace) if trace else None
        if progress is None:
            return
        name = self._agent_name(event.get("agent") or "")
        if kind == "turn_start":
            progress.add(self.api.say("step_start" if not event.get("depth") else "step_joins", name=name))
        elif kind == "tool_call" and event.get("name") not in ("delegate", "report", "notify"):
            progress.add(self.api.say("step_tool", name=name.split(" · ")[0], tool=_tool_label(str(event.get("name")))))

    # -------------------------------------------------------------- polling loop
    WORKERS: Optional[int] = None  # people answered at the same time (None: the front's concurrency); each chat in order

    def poll_forever(self) -> None:
        self.me = self.me or self.call("getMe")
        failures = 0
        while True:
            try:
                updates = self.call("getUpdates", offset=self.offset, timeout=POLL_WAIT, http_timeout=POLL_WAIT + 5,
                                    allowed_updates=["message", "edited_message", "callback_query", "my_chat_member"])
                self.last_poll = time.time()
                self.handle_updates(updates)
            except Exception as exc:  # noqa: BLE001 — Telegram or the database away: the same updates come again
                failures += 1
                if failures in (1, 10) or failures % 100 == 0:          # logged, not 17 000 rows a day
                    self._audit("poll_error", {"error": str(exc)[:300], "failures": failures})
                if failures == 1 and isinstance(exc, (httpx.ReadTimeout, httpx.RemoteProtocolError)):
                    continue                                    # one dead long-poll: ask again at once, a message waits
                time.sleep(min(60, 2 ** min(failures, 6)))               # 2, 4 … 60 s while it lasts
            else:
                failures = 0

    def handle_updates(self, updates: List[Dict[str, Any]], wait: bool = False) -> None:
        """Answer a batch from getUpdates: journaled first (a failure here leaves the offset where it was, so Telegram
        sends the same updates again), each answered once (a repeated delivery is skipped); different chats at once
        (up to WORKERS, so one slow answer never makes everyone else wait), each chat's messages in order.
        wait=True returns when all are answered. The journal never keeps a position (`_journaled`), and edited
        messages (a live location's updates, every few seconds while it is shared) are not journaled at all: one lost
        or repeated does no harm, and they would fill the journal."""
        if not updates:
            return
        top = max(u["update_id"] for u in updates) + 1
        if self.candidates is not None:                   # strangers' updates: to HR's interview, not journaled here
            theirs = {id(u) for u in updates if self._for_candidates(u)}
            for u in updates:
                if id(u) in theirs:
                    self._candidate_pool.submit(self._candidate, u)
            updates = [u for u in updates if id(u) not in theirs]
            if not updates:
                self.offset = max(self.offset, top)
                return
        kept = [u for u in updates if "edited_message" not in u]
        new = set(self.inbox.journal(self.front, [(str(u["update_id"]), _journaled(u)) for u in kept]))
        self.offset = max(self.offset, top)
        for u in updates:
            if u.get("callback_query") and str(u["update_id"]) in new:
                try:                                      # the button stops spinning at once; the answer follows
                    self.call("answerCallbackQuery", callback_query_id=u["callback_query"]["id"])
                except Exception:  # noqa: BLE001
                    pass
        self._dispatch([(None, _message_of(u)) if "edited_message" in u else (str(u["update_id"]), _message_of(u))
                        for u in updates if "edited_message" in u or str(u["update_id"]) in new], wait)

    def _dispatch(self, items: List[tuple], wait: bool = False) -> None:
        started = []
        for key, msg in items:
            if not msg:
                if key:
                    self.inbox.finish(self.front, key, "done")
                continue
            chat = str((msg.get("chat") or {}).get("id"))
            with self._chats_lock:
                self._waiting.setdefault(chat, deque()).append((key, msg))
                if chat in self._answering:
                    continue                            # that chat's worker takes it next
                self._answering.add(chat)
            started.append(self._pool.submit(self._drain, chat))
        if wait:
            for f in started:
                f.result()

    def recover(self, interrupted: Optional[List[Dict[str, Any]]] = None) -> int:
        """Before polling, after a restart: answer what was journaled but never started (nothing of it ran); journal
        entries that were being answered are closed as interrupted, and each chat whose question was cut off
        (Conversations.close_interrupted, made at startup) is told to send it again — not answered again: that work
        may already have cost money or changed something.

        Polling starts from offset 0 on purpose: Telegram then sends every update it has not had confirmed, and the
        journal skips the ones already taken. Starting after the journal's highest update_id would be wrong: after a
        week without updates Telegram numbers the next one at random, possibly lower, and it would never arrive."""
        todo = []
        for row in self.inbox.unfinished(self.front):
            if row["status"] == "processing":
                self.inbox.finish(self.front, row["key"], "interrupted", "the runtime stopped while answering")
            else:
                todo.append((row["key"], _message_of(row["payload"] or {})))
        for q in interrupted or []:
            if q["front"] != self.front or q["age_minutes"] > INTERRUPTED_MINUTES:
                continue
            try:
                reply_to = int(q["message"]) if q.get("message") and q["kind"] != "private" else None
                self.send(q["chat"], self.api.say("interrupted"), reply_to)
            except Exception:  # noqa: BLE001
                pass
        self._dispatch(todo)
        return len(todo)

    def _drain(self, chat: str) -> None:
        while True:
            with self._chats_lock:
                queue_ = self._waiting.get(chat)
                if not queue_:
                    self._waiting.pop(chat, None)
                    self._answering.discard(chat)
                    return
                key, msg = queue_.popleft()
            try:
                self._answer(msg, key)
            except Exception as exc:  # noqa: BLE001 — never leave this chat without a worker (it would go silent)
                print(f"telegram {self.front}: a message could not be handled: {type(exc).__name__}", flush=True)

    def _answer(self, msg: Dict[str, Any], key: Optional[str] = None) -> None:
        """One message, handled in the language its sender chose (/til), else the company's."""
        sender = (msg.get("from") or {}).get("id")
        person = self.api.person_on(self.front, sender) if sender is not None else None
        with self.engine.reading(self.api.reader_language(person, msg.get("from"))):
            self._answer_in(msg, key)

    def _answer_in(self, msg: Dict[str, Any], key: Optional[str] = None) -> None:
        lang = self.engine.reader_lang()
        status, error = "done", None
        if key:
            self._journal("start", key)
        self.api.take_answer()                            # nothing left over from this thread's last message
        self._said.voice = None
        try:
            reply = self.route(msg)
        except Exception as exc:  # noqa: BLE001 — the person gets a short message, the log gets the reason
            from .engine import BudgetExceeded
            budget = isinstance(exc, BudgetExceeded)
            if not budget:
                print(f"error while answering in chat {msg['chat']['id']}: {type(exc).__name__}: {str(exc)[:300]}", flush=True)
                status, error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
            self._audit("route_error", {"error": str(exc)[:300]})
            reply = MESSAGES["budget" if budget else "error"].get(lang, MESSAGES["error"]["en"])
        answer = self.api.take_answer()                   # the answer as the conversation keeps it
        media = self.engine.take_media()                  # pictures and videos made while answering or after /approve
        aloud, self._said.voice = getattr(self._said, "voice", None), None
        if status == "failed":                            # an answer that then broke is never spoken
            aloud = None
        spoken = None
        if reply or media:
            chat = str(msg["chat"]["id"])
            private = (msg.get("chat") or {}).get("type") == "private"
            reply_to = None if private else msg.get("message_id")
            try:
                if not media and private and answer is not None and self.bubbles_on():
                    self.send_bubbles(chat, reply)          # an agent's answer: short messages, like a person writes
                elif not media:
                    self.send(chat, reply, reply_to)
                else:                                     # a short answer travels as the file's caption: one message
                    caption = reply if reply and len(reply) <= 1000 else None
                    if reply and caption is None:
                        self.send(chat, reply, reply_to)
                    if not self.send_media(chat, media, reply_to, caption=caption) and caption:
                        self.send(chat, reply, reply_to)
            except Exception as exc:  # noqa: BLE001 — a failed send never stops the worker
                self._audit("send_error", {"error": str(exc)[:300]})
                self.api.undelivered(answer, f"send: {str(exc)[:200]}")
                status, error = "failed", f"send: {str(exc)[:300]}"
            if aloud and status != "failed":              # the text is there: now its voice, "recording…" meanwhile
                try:
                    with self.typing(chat, action="record_voice"):
                        spoken = self.api.speak(self.front, *aloud)       # None: the text stays alone
                    if spoken:
                        self.send_voice(chat, spoken, None, reply_to)
                except Exception as exc:  # noqa: BLE001 — the text already went: a voice that fails is only noted
                    self._audit("voice_answer_unsent", {"error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        if spoken:
            shutil.rmtree(spoken["folder"], ignore_errors=True)    # the voice message is never kept
        if key:
            self._journal("finish", key, status, error, answer.id if answer else None)

    def _audit(self, kind: str, detail: Dict[str, Any]) -> None:
        """An audit row that can never break an answer (the database may be the reason something failed)."""
        try:
            self.engine.store.audit("telegram", kind, {"front": self.front, **detail})
        except Exception:  # noqa: BLE001
            print(f"telegram {self.front}: {kind}", flush=True)

    def _journal(self, step: str, key: str, *args: Any) -> None:
        try:
            if step == "start":
                self.inbox.start(self.front, key)
            else:
                self.inbox.finish(self.front, key, *args)
        except Exception as exc:  # noqa: BLE001 — the answer matters more than its journal entry
            print(f"telegram {self.front}: journal {step} failed: {type(exc).__name__}", flush=True)
