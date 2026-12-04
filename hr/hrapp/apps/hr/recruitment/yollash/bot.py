"""The candidate bot: the ONLY Telegram bot of the company that serves strangers (decisions/018, docs/hr-recruiting.md).

It is a separate bot with its own token (`HR_CANDIDATE_BOT_TOKEN`) and its own loop (yollash/runner.py). It never goes
through `CompanyAPI` and never reaches an agent's tool loop: its only model calls are interview.Model's one-shot,
tool-less ones. Staff bots stay closed to strangers exactly as before (telegram.py `allowed_here`), and a `/start emp_…`
link here binds nobody.

    /start → the consent, in one language, answered in words ("ha" / "да"; "yoʻq" / "нет" stores nothing) → the open
    vacancy ("…Shunga topshirasizmi?") or a numbered list (a number or a part of the name) → name → phone → the
    interview (text or voice), each answer graded → the card for HR → a person decides on the web → the bot delivers
    the decision (and the onboarding link on hire). /stop deletes what the person left here.

It talks like the company's HR people would (the owner's words, 2026-11-18: "he should answer like a person, not like a
bot, and don't make many buttons"): one language (Telegram's `language_code`, `ru` → Russian, else Uzbek; the person's
first text, when it is clearly Russian or clearly Uzbek, decides), no buttons but the phone one, free text read by code
(understand.py). It never says it is a person. The buttons of the old version (c:ok:uz, c:ok:ru, c:no, m:apply,
j:<id>) still work in chats that kept them.

And it answers what the person wrote (the owner's words, the same day: "it answers like a bot, not like an agent: it
should think, show that it is typing, do what was asked and answer what the person wrote instead of pushing its own
text"): with a talking model (`talk`), every free-text message — before the consent, choosing a vacancy, during the
questions, after them — gets one short reply written by the model to what it said (dialog.py: the step, what the bot
still needs, the vacancies, the recent dialog), checked by code before it is sent, then the step's own fixed text when
the step goes on. "typing…" shows while it thinks (`Typing`). The code alone moves the steps: the consent (the code's
own "yes"), the vacancy (the code's reading, or the model's, from the offered list only), the name and phone (code
only: they never reach the model), an answer saved and graded. A question mid-interview is answered and the same
question asked again; "на русском" switches the language; "повторите" repeats. Without a talking model, when it fails
or the budget is spent, the fixed texts go exactly as before (texts.py). Only a message that is nothing but the step's
own short answer ("ha", "2", "нет") goes on without the model.

With a talking model, everything before the interview is led by the model itself (led.py, `_led`; the owner, 2026-11-19:
«все переспрашивает, не ограничивай его просто кодом»): no consent form and no «Boshlaymizmi?» — a yes («ha qiziq»,
«давай») or details given of their own accord are the consent, the promise (only HR, only for hiring, deleted, /stop) is
said once in passing; a name and a phone given in any form, together or apart, are taken at once and never asked again.
The steps below (`_stranger`, `_choose`, `_name`, `_phone`) are the bot without a talking model.

The dialog is kept on the chat (`data["talk"]`, the last dialog.TALK_MAX turns) and goes with it; before the "yes"
nothing is written to the database: the language the consent was shown in and the dialog so far live in this process's
memory only (`_pending`, bounded, a day at most); after a restart the consent is simply shown again.

Private chats only; every message passes a flood guard first. What strangers may cost is capped: messages per person,
applications per person a day, new people an hour, and the bot's own share of the daily model budget
(interview.BOT_BUDGET_SHARE).
"""

from __future__ import annotations

import dataclasses
import os
import re
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Deque, Dict, Iterator, List, Optional, Protocol, Sequence

from django.db import transaction

from ..models import ActivityKind, Candidate, CandidateEvaluation, Job, JobStatus
from ..yollash_models import BotChat, CandidateCard, Decision, InterviewAnswer, InterviewSession, Origin
from . import darslar, dialog, human, interview, materials, ovoz, records, understand, vacancies
from . import live            # the cabinet's «Rekruter jonli»: one emit() per step, never in the way
from .privacy import clean, looks_like_instructions, without_names
from .texts import LANGS, ack, minutes, questions as how_many, rejection as polite_no, say

TOKEN_ENV = "HR_CANDIDATE_BOT_TOKEN"
NAME = re.compile(r"^[^\W\d_](?:[^\W\d_]|[ ʻʼ'’`.\-])*$")         # letters (any script), spaces, ʻ ʼ ' - .
PHONE = re.compile(r"^\+?[\d\s\-()]{9,20}$")
MAX_VOICE_SECONDS = 180
MAX_VOICE_BYTES = 2 * 1024 * 1024                                   # ~3 minutes of Telegram's Opus; the app's duration is a claim
PHONE_IN = re.compile(r"\+?\d[\d\s\-()]{7,18}\d")                    # a number inside a sentence ("мой номер …")
MAX_JOBS = 10
TYPING_EVERY = 4.0                                                  # "typing…" again this often (Telegram shows it ~5 s)
MAX_GRADE_TRIES = 3                                                 # model calls per answer that may give no grade
REGRADE_BATCH = 5                                                   # answers graded again per round (the bot waits meanwhile)
PENDING_MAX = 5000                                                  # people shown the consent, waiting for their word
PENDING_SECONDS = 86400                                             # … remembered a day at most (memory only)
REMIND_FIRST = 3 * 3600                                             # quiet mid-way: one soft reminder after ~3 h …
REMIND_SECOND = 24 * 3600                                           # … a second a day later, then nothing (remind_due)


def fake_phone(digits: str) -> bool:
    """A number that is no one's (the live chat of 2026-11-21: «nomer 90 000 00 00» was taken as the phone): the last
    seven digits one digit over and over. Only a typed number: Telegram's own contact is a real one."""
    tail = re.sub(r"\D", "", str(digits or ""))[-7:]
    # one digit over and over («000 00 00»), or all but one of them («000 00 01»)
    return len(tail) == 7 and max(tail.count(d) for d in set(tail)) >= 6


def uz_phone(digits: str) -> str:
    """A typed number as an Uzbek mobile, +998 XX XXX XX XX, or "" when it is not one (Jasur 28.11: «996999222220» was
    taken as +996…, a Kyrgyz number, without a word): nine digits (the code left out), or twelve that start 998."""
    d = re.sub(r"\D", "", str(digits or ""))
    if len(d) == 9:
        d = "998" + d
    if len(d) != 12 or not d.startswith("998") or d[3] in "01" or fake_phone(d):
        return ""
    return "+" + d


def telegram_language(user: Optional[Dict[str, Any]]) -> str:
    """The language of the person's Telegram app: Russian → ru, anything else (uz, en, none) → uz."""
    return "ru" if str((user or {}).get("language_code") or "").lower().startswith("ru") else "uz"


class Transport(Protocol):
    def call(self, method: str, **params: Any) -> Any: ...

    def fetch_file(self, file_path: str) -> bytes: ...


class TelegramTransport:
    """The Bot API through the platform's own client (telegram.tg_call: retries, 429 waits)."""
    MAX_FILE = 20 * 1024 * 1024

    def __init__(self, token: str) -> None:
        self.token = token

    def call(self, method: str, **params: Any) -> Any:
        from hrapp.runtime.telegram import tg_call, tg_upload
        local = params.pop("local_file", None)
        if local and method in ("sendPhoto", "sendVideo", "sendDocument"):     # a company file (yollash/taklif.py)
            slot = {"sendPhoto": "photo", "sendVideo": "video", "sendDocument": "document"}[method]
            with open(local, "rb") as fh:
                return tg_upload(self.token, method, params, {slot: (Path(local).name, fh)})
        return tg_call(self.token, method, **params)

    def fetch_file(self, file_path: str) -> bytes:
        import httpx
        from hrapp.runtime.telegram import FILE_URL
        r = httpx.get(FILE_URL.format(token=self.token, path=file_path), timeout=60)
        r.raise_for_status()
        if len(r.content) > self.MAX_FILE:
            raise ValueError("file too large")
        return r.content


SLEEP = time.sleep          # the pause between a reply's bubbles (tests make it instant)


class Typing:
    """"typing…" in one chat while the bot thinks (a model call, a voice message heard): `sendChatAction` at once, then
    every TYPING_EVERY seconds from a small daemon thread until `stop()` — Telegram clears it after about 5 seconds or
    when the reply comes. Works on any transport; a failed send is ignored; nobody ever waits on the thread."""

    def __init__(self, transport: Transport, chat_id: int, every: Optional[float] = None) -> None:
        self.transport, self.chat_id = transport, chat_id
        self.every = TYPING_EVERY if every is None else every
        self._stop = threading.Event()

    def _send(self) -> None:
        if self._stop.is_set():
            return
        try:
            self.transport.call("sendChatAction", chat_id=self.chat_id, action="typing")
        except Exception:  # noqa: BLE001 — a missing "typing…" never stops a reply
            pass

    def _again(self) -> None:
        while not self._stop.wait(self.every):
            self._send()

    def start(self) -> "Typing":
        self._send()
        self.thread = threading.Thread(target=self._again, daemon=True, name="hr-typing")
        self.thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()


@dataclass
class _Now:
    """The update being answered: whose it is, what the person said (as the dialog keeps it), the dialog before it,
    what the bot sent, the "typing…" while it thinks, and the model's reading (kept with the person's turn)."""
    uid: int
    chat_id: int
    user: Dict[str, Any]
    said: str
    talk: List[Dict[str, Any]]
    had_chat: bool
    sent: List[str] = field(default_factory=list)
    typing: Optional[Typing] = None
    intent: str = ""
    for_hr: bool = False
    heard: str = ""                                 # when the person wrote it (an account's reply: read once)
    script: str = ""                                # how they write Uzbek, as read now: kept on the chat (`_keep`)


def _said(msg: Dict[str, Any]) -> str:
    """A message as the dialog keeps it: its text, else what it is ("[voice]" until it is heard, "[contact]")."""
    if msg.get("text"):
        return clean(msg["text"], dialog.TURN_CHARS)
    if msg.get("contact"):
        return "[contact]"
    if msg.get("voice") or msg.get("audio") or msg.get("video_note"):
        return "[voice]"
    return "[media]"


class FloodGuard:
    """Per person: at most PER_MINUTE messages a minute and PER_DAY a day; over it, one "slower please" a minute and the
    rest dropped. At most APPLY_PER_DAY applications a person a day (a /stop does not reset it). New people: at most
    NEW_PER_HOUR an hour for the whole bot, each person counted once (a farm of accounts gets "busy", one person pressing
    /stop and "yes" again does not use the places up)."""
    PER_MINUTE, PER_DAY, NEW_PER_HOUR, APPLY_PER_DAY = 12, 120, 60, 3

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._minute: Dict[int, Deque[float]] = {}
        self._day: Dict[int, Deque[float]] = {}
        self._warned: Dict[int, float] = {}
        self._new: Deque[tuple] = deque()
        self._applied: Dict[int, Deque[float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _trim(q: Deque[float], since: float) -> None:
        while q and q[0] <= since:
            q.popleft()

    def check(self, user_id: int) -> str:
        """'ok', 'warn' (over the limit: tell once) or 'drop'."""
        with self._lock:
            t = self.clock()
            minute, day = self._minute.setdefault(user_id, deque()), self._day.setdefault(user_id, deque())
            self._trim(minute, t - 60)
            self._trim(day, t - 86400)
            if len(minute) >= self.PER_MINUTE or len(day) >= self.PER_DAY:
                if t - self._warned.get(user_id, -1e9) >= 60:
                    self._warned[user_id] = t
                    return "warn"
                return "drop"
            minute.append(t)
            day.append(t)
            if len(self._day) > 10000:                          # forget those quiet for a day (their queues are empty)
                for uid, q in list(self._day.items()):
                    self._trim(q, t - 86400)
                    if not q:
                        for table in (self._day, self._minute, self._warned, self._applied):
                            table.pop(uid, None)
            return "ok"

    def new_person(self, user_id: int = 0) -> bool:
        with self._lock:
            t = self.clock()
            while self._new and self._new[0][0] <= t - 3600:
                self._new.popleft()
            if user_id and any(uid == user_id for _, uid in self._new):
                return True                                     # the same person again this hour: no new place
            if len(self._new) >= self.NEW_PER_HOUR:
                return False
            self._new.append((t, user_id))
            return True

    def may_apply(self, user_id: int) -> bool:
        with self._lock:
            t = self.clock()
            q = self._applied.setdefault(user_id, deque())
            self._trim(q, t - 86400)
            if len(q) >= self.APPLY_PER_DAY:
                return False
            q.append(t)
            return True


Hear = Callable[[str, float], str]


Invite = Callable[[Any], Optional[str]]


# a fixed question with a chat's small first letter: off, the tests pin the HR's own wording (21.11)
LOWER_QUESTIONS = False


class CandidateBot:
    ORIGINS: tuple = (Origin.BOT,)          # the cards this door owns (its applications, notices, /stop)
    NEW_ORIGIN: str = Origin.BOT            # the origin of an application it makes
    BUTTONS = True                          # Telegram's "share my number" button (a bot has it; an account has not)
    CHANNEL = "Telegram bot"                # the card's log: where the application came from
    DM_LINK = True                          # the bot is the spare door: its last word points to the recruiter's chat
    SOURCE = records.INBOUND

    def __init__(self, transport: Transport, *, model: Optional[interview.Model] = None, hear: Optional[Hear] = None,
                 company: str = "", guard: Optional[FloodGuard] = None, talk: Optional[interview.Model] = None,
                 invite: Optional[Invite] = None, about: str = "") -> None:
        """`model` drafts the questions and grades the answers; `talk` (the same kind of one-shot, tool-less call)
        writes the replies to what people say (dialog.py). Without `talk` the bot answers with its fixed texts.
        `invite(candidate)`: on a hire, the staff list's one-time `/start emp_…` link to the onboarding bot (the Staff
        page's own invite flow, onboarding.invite_link), or None."""
        self.transport, self.model, self.hear, self.talk, self.invite = transport, model, hear, talk, invite
        self.company = clean(company, 80)
        self.about = clean(about, 600)                    # what the company is (company.yaml's description)
        self.guard = guard or FloodGuard()
        self._notice_tries: Dict[int, int] = {}
        self._pending: Dict[int, Dict[str, Any]] = {}     # shown the consent, no word yet: {lang, fixed, at, talk} (memory)
        self._local = threading.local()                   # the update being answered (_Now)
        self.turn = threading.Lock()        # one thing at a time when a staff front hands updates in (runner.shared_bot)
        self.pacer: Optional[human.Pacer] = None          # a recruiter's pace (human.py), switched on by pace()
        self.db: Callable[[], Any] = nullcontext          # the company's database for a paced answer's thread

    # ------------------------------------------------------------------ a recruiter's pace (human.py)
    def pace(self, db: Optional[Callable[[], Any]] = None) -> bool:
        """Answer people at a recruiter's pace instead of at once (unless HR_HUMAN_DELAY=off): read after a few
        seconds, answered 20–90 s later together with whatever they wrote meanwhile, "typing…" before each bubble.
        `db()` borrows the company's database for the answer (engine.store.using). Returns whether it is on."""
        if not human.enabled():
            self.pacer = None
            return False
        self.db = db or nullcontext
        self.pacer = human.Pacer(self._paced, read=self._read_mark, name=f"hr-pace-{type(self).__name__}")
        return True

    def take(self, update: Dict[str, Any]) -> bool:
        """A person's message put on its chat's pause (True), or not paced: a button press, anything not from a
        person's private chat, or the pace off (False: the caller handles it at once)."""
        if self.pacer is None:
            return False
        msg = update.get("message")
        if not isinstance(msg, dict):
            return False
        chat, user = msg.get("chat") or {}, msg.get("from") or {}
        if chat.get("type") != "private" or user.get("is_bot") or not user.get("id") or chat.get("id") is None:
            return False
        self.pacer.add(int(chat["id"]), update)
        return True

    def _text_of(self, item: Dict[str, Any]) -> Optional[str]:
        """A paced item's plain text (None: a voice message, a contact, anything but words) — human.merge."""
        msg = item.get("message")
        if not isinstance(msg, dict) or not isinstance(msg.get("text"), str):
            return None
        if any(k in msg for k in ("voice", "audio", "video_note", "contact", "document", "photo")):
            return None
        return msg["text"]

    def _joined(self, last: Dict[str, Any], text: str) -> Dict[str, Any]:
        return {**last, "message": {**last["message"], "text": text}}

    def _unit(self, item: Dict[str, Any]) -> None:
        self.handle(item)

    def _paced(self, chat_id: int, items: List[Dict[str, Any]]) -> None:
        """The pause is over: everything the person wrote meanwhile answered at once (texts in a row as one message),
        under the turn lock; the bubbles go out after it is let go, each with its "typing…" (`_deliver`)."""
        outbox: List[tuple] = []
        with self.turn, self.db():
            self._local.outbox = outbox
            try:
                for unit in human.merge(items, self._text_of, self._joined):
                    try:
                        self._unit(unit)
                    except Exception as exc:  # noqa: BLE001 — one bad message never stops the rest; no words logged
                        records.event("bot.error", detail=type(exc).__name__)
            finally:
                self._local.outbox = None
        pacer = self.pacer
        self._deliver(outbox, abort=pacer.pending if pacer is not None else None)

    def _deliver(self, outbox: List[tuple], abort: Optional[Callable[[int], bool]] = None) -> None:
        """The bubbles, each after its "typing…". `abort(chat)`: the person wrote again while this answer was being
        made or typed — then none of it is sent (the owner, 2026-11-19: several short messages are one turn, never two
        answers in a row): the unsent words leave the kept dialog (`_unsay`) and the pacer makes the turn again with
        the new message, the earlier ones already in the dialog. Once a bubble went out, the answer is finished."""
        started: set = set()
        dropped: Dict[int, List[str]] = {}
        for i, item in enumerate(outbox):
            chat_id, text, markup = item[0], item[1], item[2]
            whole = item[3] if len(item) > 3 else text
            if abort is not None and chat_id not in started and abort(chat_id):
                dropped.setdefault(chat_id, []).append(whole)
                continue
            if i and started:
                human.SLEEP(human.between())
            live.emit("typing", chat=chat_id)
            typing = Typing(self.transport, chat_id).start()
            try:
                human.SLEEP(human.typing_for(text))
            finally:
                typing.stop()
            if abort is not None and chat_id not in started and abort(chat_id):
                dropped.setdefault(chat_id, []).append(whole)
                continue
            params: Dict[str, Any] = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
            if markup is not None:
                params["reply_markup"] = markup
            try:
                self.transport.call("sendMessage", **params)
                live.emit("sent", chat=chat_id)
                started.add(chat_id)
            except Exception as exc:  # noqa: BLE001 — the rest still goes; never the words in the log
                print(f"hr pace: send {type(exc).__name__}", flush=True)
        if dropped:
            self._unsay(dropped)

    def _unsay(self, dropped: Dict[int, List[str]]) -> None:
        """Answers made but never sent (the person wrote again meanwhile) taken back out of the kept dialog, so the next
        turn neither repeats nor counts on them."""
        try:
            with self.turn, self.db():
                for chat_id, wholes in dropped.items():
                    gone = {clean(w, dialog.TURN_CHARS) for w in wholes}

                    def without(talk: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
                        out = list(talk)
                        while out and out[-1].get("by") == dialog.BOT and out[-1].get("text") in gone:
                            out.pop()
                        return out
                    row = BotChat.objects.filter(telegram_user_id=chat_id).first()
                    if row is not None and isinstance(row.data, dict):
                        data = dict(row.data)
                        data["talk"] = without(dialog.of_chat(data))
                        BotChat.objects.filter(id=row.id).update(data=data)
                    elif chat_id in self._pending:
                        self._pending[chat_id]["talk"] = without(self._pending[chat_id].get("talk") or [])
                    records.event("bot.answer_dropped", detail="the person wrote again before it went out")
        except Exception as exc:  # noqa: BLE001 — the dialog is a record, never a reason to fail
            print(f"hr pace: unsay {type(exc).__name__}", flush=True)

    def _read_mark(self, chat_id: int) -> None:
        """The message marked read (an account can; the Bot API has no such call)."""
        live.emit("reading", chat=chat_id)
        mark = getattr(self.transport, "mark_read", None)
        if mark is not None:
            mark(chat_id)

    # ------------------------------------------------------------------ the loop
    def poll_once(self, offset: int, timeout: int = 10) -> int:
        return self.handle_all(self.fetch(offset, timeout), offset)

    def fetch(self, offset: int, timeout: int = 10) -> List[Dict[str, Any]]:
        """The next updates (long polling: no database connection is held while it waits)."""
        return self.transport.call("getUpdates", offset=offset, timeout=timeout,
                                   allowed_updates=["message", "callback_query"]) or []

    def handle_all(self, updates: List[Dict[str, Any]], offset: int) -> int:
        for update in updates:
            offset = max(offset, int(update.get("update_id", 0)) + 1)
            live.heard(update)
            try:
                if self.take(update):
                    continue                                    # answered at a recruiter's pace (human.py)
                if self.pacer is not None:
                    with self.turn:                             # the paced answers run on their own threads
                        self.handle(update)
                else:
                    self.handle(update)
            except Exception as exc:  # noqa: BLE001 — one bad update never stops the bot; the log keeps no words
                records.event("bot.error", detail=type(exc).__name__)
        return offset

    def handle(self, update: Dict[str, Any]) -> None:
        if "callback_query" in update:
            query = update["callback_query"]
            try:
                self.transport.call("answerCallbackQuery", callback_query_id=query.get("id"))
            except Exception:  # noqa: BLE001
                pass
            chat = (query.get("message") or {}).get("chat") or {}
            user = query.get("from") or {}
            if chat.get("type") != "private" or user.get("is_bot") or not user.get("id"):
                return
            if self._flooded(int(user["id"]), int(chat["id"]), user):
                return
            data = str(query.get("data") or "")
            with self._update(int(user["id"]), int(chat["id"]), user, f"[{clean(data, 40)}]"):
                self._button(int(user["id"]), int(chat["id"]), data, user)
            return
        msg = update.get("message")
        if not isinstance(msg, dict):
            return                                              # edits, channel posts, member changes: nothing
        chat, user = msg.get("chat") or {}, msg.get("from") or {}
        if chat.get("type") != "private" or user.get("is_bot") or not user.get("id"):
            return                                              # groups get nothing: this bot is a private door
        if self._flooded(int(user["id"]), int(chat["id"]), user):
            return
        with self._update(int(user["id"]), int(chat["id"]), user, _said(msg)) as now:
            now.heard = str(msg.get("heard") or "")[:40]
            self._message(int(user["id"]), int(chat["id"]), msg, user)

    # ------------------------------------------------------------------ the update being answered, and its dialog
    @contextmanager
    def _update(self, uid: int, chat_id: int, user: Dict[str, Any], said: str) -> Iterator[_Now]:
        """While one update is answered: the dialog so far (the chat's, or before the "yes" the memory's), what the bot
        sends, "typing…" while it thinks; afterwards "typing…" stops and the turns are kept (`_keep`)."""
        row = BotChat.objects.filter(telegram_user_id=uid).only("data").first()
        talk = (dialog.of_chat(row.data) if row is not None
                else dialog.kept((self._pending.get(uid) or {}).get("talk"), dialog.PENDING_TURNS))
        now = _Now(uid, chat_id, user, said, talk, had_chat=row is not None)
        self._local.now = now
        try:
            yield now
        finally:
            self._local.now = None
            if now.typing is not None:
                now.typing.stop()
            try:
                self._keep(now)
            except Exception as exc:  # noqa: BLE001 — the dialog is a record, never a reason to fail a reply
                records.event("bot.error", detail=f"dialog {type(exc).__name__}")

    def _now(self) -> Optional[_Now]:
        return getattr(self._local, "now", None)

    def _keep(self, now: _Now) -> None:
        """The person's turn and the bot's replies onto the chat's dialog (`data["talk"]`, capped; the chat made by this
        very "yes" starts it with only the bot's own lines from before), or before the "yes" into memory only. A person
        forgotten (/stop) or who said no keeps nothing."""
        turns = ([dialog.turn(dialog.PERSON, now.said, intent=now.intent, hr=now.for_hr, heard=now.heard)]
                 if now.said else [])
        turns += [dialog.turn(dialog.BOT, text) for text in now.sent]
        if not turns:
            return
        row = BotChat.objects.filter(telegram_user_id=now.uid).first()
        if row is not None:
            data = dict(row.data or {}) if isinstance(row.data, dict) else {}
            # the chat made by this "yes" keeps none of the person's words from before it, but the bot's own lines
            # (so it never says again what it said in its first message: replay 21.11, «tajriba shart emas» twice)
            before = now.talk if now.had_chat else [t for t in now.talk if t.get("by") == dialog.BOT]
            data["talk"] = dialog.kept(before + turns)
            if not now.had_chat:
                # …except what answers a screening topic ahead of time (only «no experience» for now: «man oldin hech
                # qayerda ishlamaganman», 21.11 19:31), kept now that they said yes, so the interview never asks it
                from . import ovoz
                early = [str(t.get("text") or "")[:300] for t in now.talk
                         if t.get("by") == dialog.PERSON and "no_exp" in ovoz.situations(str(t.get("text") or ""))]
                if early:
                    data["before_yes"] = early[-2:]
            if now.said:
                data.pop("reminded", None)                      # they spoke: reminders count again from here
            if now.script:
                data["script"] = now.script                     # their alphabet holds to the end (Jasur 28.11)
            BotChat.objects.filter(id=row.id).update(data=data, updated_at=records.now())
        elif now.uid in self._pending:
            self._pending[now.uid]["talk"] = dialog.kept(now.talk + turns, dialog.PENDING_TURNS)
            if now.script:
                self._pending[now.uid]["script"] = now.script

    def _busy(self) -> None:
        """"typing…" from now until the reply is sent (once per update)."""
        now = self._now()
        if now is not None and now.typing is None:
            now.typing = Typing(self.transport, now.chat_id).start()

    # ------------------------------------------------------------------ the talking model
    def _facts(self) -> List[str]:
        """What the model may say about the process (English; it writes in the person's language)."""
        from . import limits
        return [
            *([f"What the company is: {self.about}"] if self.about else []),
            f"You write as HR of {self.company or 'the company'}; people at HR decide.",
            "Kept: the person's name, phone and interview answers, and this chat; only HR sees them, only for hiring; "
            "a person at HR decides.",
            f"If HR says no, everything is deleted after {limits.retention_days()} days; the command /stop deletes "
            "everything at once.",
            f"The interview is a few short questions here in the chat, answered by text or by a voice message of up to "
            f"{MAX_VOICE_SECONDS // 60} minutes.",
            "After the interview the decision is written here in this chat; there is no fixed date. /start applies to "
            "another vacancy.",
            "The questions can be sent all at once as one list when the person asks; they may answer in one message.",
            "Never tell them they fit, that the job is theirs or that a trial day is set: people at HR decide. Work "
            "that is not what the vacancy asks (a cashier's work for an IT job) is never praised or argued with: go on, "
            "HR reads it.",
            "Write like a person in a chat: short, no numbered lists, no «ok.» in front of every reply.",
        ]

    def _names(self, chat: Optional[BotChat] = None) -> List[str]:
        """The person's own names (Telegram's, the one they typed, the card's): taken out of what the model reads."""
        now = self._now()
        user = now.user if now is not None else {}
        out = [str(user.get(k) or "") for k in ("first_name", "last_name", "username")]
        if chat is not None:
            out += str((chat.data or {}).get("name") or "").split()
            if chat.candidate_id:
                cand = Candidate.objects.filter(id=chat.candidate_id).only("first_name", "last_name").first()
                if cand is not None:
                    out += [cand.first_name, cand.last_name]
        return [n for n in out if len(n.strip()) >= 2]

    def _step(self, lang: str, step: str, needs: str, *, after: str = "", jobs: Sequence[Any] = (),
              job_title: str = "", question: str = "", position: int = 0, total: int = 0) -> dialog.Step:
        return dialog.Step(lang=lang, step=step, needs=needs, after=after, question=question, position=position,
                           total=total, jobs=list(jobs), job_title=job_title, facts=self._facts())

    def _script(self, said: str, talk: Sequence[Dict[str, Any]]) -> str:
        """How they write Uzbek ("cyr" / "lat" / ""): this message first, else their latest one that shows it, else the
        one the chat keeps (`data.script`: their words from before the yes are not kept), else the chat's own. A name,
        a number, a place or a time says nothing (understand.script): the alphabet they chose holds to the end (Jasur
        28.11: Cyrillic → Latin after «Jasur Pulatov 9969…»)."""
        mine = [str(t.get("text") or "") for t in reversed(dialog.kept(talk)) if t.get("by") == dialog.PERSON]
        found = understand.script([said, *mine])
        now = self._now()
        if found:
            if now is not None:
                now.script = found
            return found
        if now is not None:
            row = BotChat.objects.filter(telegram_user_id=now.uid).only("data").first()
            kept = (row.data or {}).get("script") if row is not None and isinstance(row.data, dict) else \
                (self._pending.get(now.uid) or {}).get("script")
            if kept in ("cyr", "lat"):
                return kept
        # the chat's own alphabet (eval 21.11: «Дилноза Каримова» was answered in Latin after a Cyrillic chat)
        theirs = [str(t.get("text") or "") for t in reversed(dialog.kept(talk)) if t.get("by") == dialog.BOT]
        return "cyr" if understand.script(theirs[:1]) == "cyr" else found

    def _think(self, step: dialog.Step, said: str, names: Sequence[str] = ()) -> Optional[dialog.Reading]:
        """The talking model's reading of a message and its reply (dialog.read), with "typing…" meanwhile. None — the
        fixed texts — without a talking model, for a command, for steering (never sent to a model) or on any failure."""
        now = self._now()
        said = str(said or "").strip()
        if now is None or not said or said.startswith("/") or looks_like_instructions(said):
            return None
        step.honest = dialog.insisted(now.talk, said)
        step.buttons = self.BUTTONS
        step.have = list(self._have(BotChat.objects.filter(telegram_user_id=now.uid).first()))
        step.script = self._script(said, now.talk)
        step.lessons = darslar.block()                  # what HR accepted from past dialogs: how to talk, nothing more
        reading = None
        if self.talk is not None:
            self._busy()
            live.emit("think", chat=now.chat_id)
            try:
                reading = dialog.read(self.talk, step, company=self.company, said=said, talk=now.talk,
                                      names=[*names, *self._names()])
            except Exception as exc:  # noqa: BLE001 — never silence, never a traceback: the fixed text goes
                records.event("bot.error", detail=f"talk {type(exc).__name__}")
                reading = None
            live.emit("think_end", chat=now.chat_id)
        if reading is None and understand.asks_who(said):     # who writes: the company's HR, in the code's words
            reading = dialog.Reading("who", reply=dialog.who_line(step.lang, self.company, honest=step.honest))
        if reading is not None:
            now.intent, now.for_hr = reading.intent, reading.for_hr
        return reading

    def _for_hr(self, chat: Optional[BotChat], reading: Optional[dialog.Reading]) -> None:
        """A question the assistant could not answer: its words stay in the dialog (marked), the card's log says so."""
        if reading is not None and reading.for_hr:
            cand = Candidate.objects.filter(id=chat.candidate_id).first() if chat is not None and chat.candidate_id else None
            records.event("bot.question_for_hr", candidate=cand, detail=f"step {chat.state if chat else 'consent'}")

    def _offer(self, uid: int) -> tuple:
        """(the open vacancies this person has not applied to, newest first, at most MAX_JOBS; the ids they applied to)."""
        applied = {j for j in Candidate.objects.filter(card__origin__in=self.ORIGINS, card__telegram_user_id=uid)
                   .values_list("job_id", flat=True) if j is not None}
        jobs = list(Job.objects.filter(status=JobStatus.ACTIVE).exclude(id__in=applied).order_by("-created_at", "-id")
                    [:MAX_JOBS])
        return jobs, applied

    def _written_job(self, chat: BotChat) -> Optional[Job]:
        """The open vacancy the company's first message was about (the card's vacancy, else the job HR put the card
        on), when it wrote first: that one is talked about, never the other openings — even when the card is on it
        already (Jasur 28.11: card 1 on «IT texnik yordam» counted as «applied», so only the sellers' jobs were left)."""
        from ..yollash_models import OutreachMessage, OutreachStatus
        cand = self._reserve_of(chat)
        if cand is None or not OutreachMessage.objects.filter(contact__candidate=cand, status=OutreachStatus.SENT).exists():
            return None
        card = CandidateCard.objects.filter(candidate=cand).only("vacancy_id").first()
        target = (card.vacancy_id if card is not None else None) or cand.job_id
        return Job.objects.filter(id=target, status=JobStatus.ACTIVE).first() if target else None

    def _mine_on(self, chat: BotChat, job: Job):
        """This person's applications to a vacancy, the card the company wrote from left out (it is filled, not new)."""
        mine = Candidate.objects.filter(job=job, card__telegram_user_id=chat.telegram_user_id,
                                        card__origin__in=self.ORIGINS)
        reserve = self._reserve_of(chat)
        return mine.exclude(id=reserve.id) if reserve is not None else mine

    def _switch(self, chat: BotChat, lang: str, session: Optional[InterviewSession] = None) -> None:
        """The person asked for the other language: the chat, the interview and the card (the decision comes in it)."""
        chat.language = lang
        chat.save(update_fields=["language", "updated_at"])
        if session is not None:
            InterviewSession.objects.filter(id=session.id).update(language=lang)
            session.language = lang
        if chat.candidate_id:
            CandidateCard.objects.filter(candidate_id=chat.candidate_id).update(language=lang)
        records.event("bot.language", detail=lang)

    @staticmethod
    def _wanted(said: str, reading: Optional[dialog.Reading]) -> Optional[str]:
        """The language asked for: the code's own reading first, else the model's (validated)."""
        return understand.wants_language(said) or (reading.language if reading and reading.intent == "language"
                                                   and reading.language in LANGS else None)

    @staticmethod
    def _in(lang: str, reading: Optional[dialog.Reading], fixed_key: str) -> str:
        """The model's reply when it is in `lang` (a language switch), else the fixed text."""
        if reading is not None and reading.reply and dialog.in_language(reading.reply, lang):
            return reading.reply
        return say(fixed_key, lang)

    def _flooded(self, uid: int, chat_id: int, user: Optional[Dict[str, Any]] = None) -> bool:
        verdict = self.guard.check(uid)
        if verdict == "ok":
            return False
        if verdict == "warn":
            row = BotChat.objects.filter(telegram_user_id=uid).only("language").first()
            self.send(chat_id, say("slow", row.language if row else self._language(uid, user)))
        return True

    # ------------------------------------------------------------------ sending
    def send(self, chat_id: int, text: str, markup: Optional[Dict[str, Any]] = None) -> None:
        """One reply as short chat bubbles (hrapp/runtime/bubbles.py: the owner's words, 2026-11-19, «писать частями»),
        in order, "typing…" and a small pause between them, the buttons under the last. The dialog keeps the reply
        whole (one bot turn), as before."""
        from hrapp.runtime import bubbles

        from ...agents import style
        if style.PERSONAL.search(str(text or "")) or style.HUMAN.search(str(text or "")):
            # the last line: someone's private words or «I am a human» never reach a candidate, whoever made the text
            records.event("bot.unsent", detail="personal" if style.PERSONAL.search(str(text or "")) else "human")
            return
        if style.ai_phrase(str(text or "")):
            # the last line too (the owner 04.12): a machine's stock words («tushundim», «yetkazaman», «понял») are cut
            # out whoever made the text; nothing left — nothing is sent
            text = style.scrub(str(text or ""))
            records.event("bot.ai_words_cut", detail="all of it" if not text else "cut")
            if not text:
                return
        whole = self._as_they_write(chat_id, text)[:4000]
        parts = (bubbles.split(whole) if bubbles.enabled() else [whole]) or [whole]
        outbox = getattr(self._local, "outbox", None)
        if outbox is not None:                              # a paced answer: sent with its "typing…" afterwards
            outbox.extend((chat_id, part, markup if i == len(parts) - 1 else None, whole)
                          for i, part in enumerate(parts))
            parts = []
        for i, part in enumerate(parts):
            if i:
                try:
                    self.transport.call("sendChatAction", chat_id=chat_id, action="typing")
                except Exception:  # noqa: BLE001 — a missing "typing…" never stops a reply
                    pass
                SLEEP(bubbles.pause(part))
            params: Dict[str, Any] = {"chat_id": chat_id, "text": part, "disable_web_page_preview": True}
            if markup is not None and i == len(parts) - 1:
                params["reply_markup"] = markup
            self.transport.call("sendMessage", **params)
            live.emit("sent", chat=chat_id)
        now = self._now()
        if now is not None and now.chat_id == chat_id:
            now.sent.append(whole)

    KEEP_SCRIPT = False         # the company account: every line in the person's alphabet, no lists, no «ok.» each time
    LIST_LINE = re.compile(r"^\s*\d{1,2}[.)]\s+(\S.*)$")
    FILLER = re.compile(r"(?i)^\s*(?:xop|xo[ʻ'’]p|hop|ok|ок|окей|хоп|хўп|хорошо|yaxshi|яхши|ладно|mayli|майли)\s*[.!]\s*")

    def _as_they_write(self, chat_id: int, text: str) -> str:
        """The company account writes like a person (Jasur 28.11, «как Саидазим»): a numbered list said in one line, a
        bare «хоп.» / «ок.» in front only when the last two messages had none, and Uzbek in the alphabet they write
        it in (the program's own words too: the questions came in Latin to someone writing Cyrillic)."""
        if not self.KEEP_SCRIPT:
            return text
        now = self._now()
        if now is None or now.chat_id != chat_id:
            return text
        row = BotChat.objects.filter(telegram_user_id=now.uid).only("language").first()
        lang = row.language if row is not None else (self._pending.get(now.uid) or {}).get("lang") or "uz"
        if not getattr(self._local, "listing", False):
            text = self._one_line_lists(text, lang)
        lines = self._lines()[-2:]
        if self.FILLER.match(text) and self.FILLER.sub("", text, count=1).strip() and \
                any(self.FILLER.match(line) for line in lines):
            rest = self.FILLER.sub("", text, count=1)
            text = rest[:1].upper() + rest[1:] if text[:1].isupper() else rest
        if lang == "uz" and self._script(now.said, now.talk) == "cyr":
            text = understand.to_cyrillic(text)
        return text

    def _one_line_lists(self, text: str, lang: str) -> str:
        """«1. Chirchiq\n2. Sergeli» → «Chirchiq yoki Sergeli», on the line before it when that one ends with «:»."""
        out: List[str] = []
        items: List[str] = []

        def close() -> None:
            if not items:
                return
            word = " или " if lang == "ru" else " yoki "
            said = items[0] if len(items) == 1 else ", ".join(items[:-1]) + word + items[-1]
            while out and not out[-1].strip():
                out.pop()
            if out and out[-1].rstrip().endswith(":"):
                out[-1] = out[-1].rstrip() + " " + said
            else:
                out.append(said)
            items.clear()

        lines = str(text or "").split("\n")
        numbered = sum(1 for line in lines if self.LIST_LINE.match(line))
        if numbered < 2:
            return text
        for line in lines:
            found = self.LIST_LINE.match(line)
            if found:
                items.append(found.group(1).strip().rstrip(".;,"))
                continue
            if items and not line.strip():
                continue
            close()
            out.append(line)
        close()
        return "\n".join(out)

    def consent_text(self, lang: str = "uz", form: str = "consent") -> str:
        """The consent in one short paragraph: `form` "consent" (greeting + who writes + the promise), "consent.who"
        (who writes + the promise: after a reply) or "consent.body" (the promise alone: shown before already)."""
        from . import limits
        team = say("team", lang, company=self.company) if self.company else say("team.plain", lang)
        body = say("consent.body", lang, days=limits.retention_days())
        who = say("consent.who", lang, team=team, body=body)
        return {"consent": say("consent", lang, who=who), "consent.who": who}.get(form, body)

    def consent(self, chat_id: int, lang: str = "uz", lead: str = "") -> None:
        """What is kept, who sees it, the model reads first and a person decides, when it goes, /stop — then a plain
        question. No buttons: the person answers in words (understand.yes / understand.no). `lead`: the reply to what
        they wrote, before it. Greeted once: the greeting and who writes only when the bot has said nothing yet in
        this conversation (the owner's chat, 2026-11-19: «Привет! Это HR…» came twice)."""
        form = "consent.body" if self._lines() else ("consent.who" if lead else "consent")
        self.send(chat_id, dialog.join(lead, self.consent_text(lang, form)))

    # ------------------------------------------------------------------ before the "yes": nothing in the database
    def _language(self, uid: int, user: Optional[Dict[str, Any]]) -> str:
        """The language of someone who has not agreed yet: the consent's, else their Telegram app's."""
        pending = self._pending.get(uid)
        return pending["lang"] if pending else telegram_language(user)

    def _remember(self, uid: int, lang: str, fixed: bool) -> None:
        """Keep (in memory only) the language the consent was shown in, whether the person's first text set it, and the
        dialog so far."""
        now = time.monotonic()
        old = self._pending.pop(uid, None) or {}
        talk = old.get("talk") or []
        if len(self._pending) >= PENDING_MAX:
            for key in [k for k, v in self._pending.items() if now - v["at"] > PENDING_SECONDS]:
                del self._pending[key]
            while len(self._pending) >= PENDING_MAX:
                del self._pending[next(iter(self._pending))]       # the oldest: a dict keeps the order they came in
        self._pending[uid] = {"lang": lang, "fixed": fixed, "at": now, "talk": talk,
                              **({"want_list": True} if old.get("want_list") else {}),
                              **({"script": old["script"]} if old.get("script") else {})}

    def _ask_consent(self, uid: int, chat_id: int, lang: str, fixed: bool, lead: str = "") -> None:
        self._remember(uid, lang, fixed)
        self.consent(chat_id, lang, lead)

    def _consent_step(self, uid: int, lang: str, after: str) -> dialog.Step:
        return self._step(lang, "consent", "their yes or no to the consent: what is kept, who sees it, how long, /stop "
                          "(the program shows that text right after your reply: never retell it, never ask for the "
                          "consent yourself, never greet again; answer what they wrote, e.g. what the vacancy is; only "
                          "a clear yes from the person starts the application)",
                          after=after, jobs=self._offer(uid)[0])

    def _stranger(self, uid: int, chat_id: int, msg: Dict[str, Any], user: Dict[str, Any], command: str) -> None:
        """Someone who has not agreed (no BotChat): the consent, then their word. "Yes" makes the chat; "no" or
        anything before stores nothing. The first text they type sets the language when it is clearly Russian or Uzbek
        (understand.language); the consent is then shown again in it — unless it was a "yes" to a Russian consent from
        someone whose Telegram is in Russian (they read it): then the chat simply goes on in Uzbek. Whatever else
        they write is answered first (the talking model), then the consent is asked again; the consent itself is only
        ever the code's own reading of a "yes"."""
        pending = self._pending.get(uid)
        if pending is not None and time.monotonic() - pending["at"] > PENDING_SECONDS:
            pending = None
        lang = pending["lang"] if pending else telegram_language(user)
        fixed = bool(pending and pending["fixed"])
        said = "" if command else clean(msg.get("text") or "", 300)

        def react(in_lang: str, after: str) -> str:
            if not said or understand.bare(said) or understand.greeting(said):
                return ""
            reading = self._think(self._consent_step(uid, in_lang, after), said)
            self._for_hr(None, reading)
            return reading.reply if reading is not None else ""

        if said and not fixed:
            fixed, seen = True, understand.language(said)
            if seen and seen != lang:
                if understand.no(said):
                    self._declined(uid, chat_id, seen)
                elif pending is not None and lang == "ru" and understand.yes(said):
                    self._agree(uid, chat_id, seen, react(seen, ""))
                else:
                    # a clear "yes" to a consent they may not have read in its language: the consent again in theirs,
                    # led by a plain "ok, in Russian", never the model's "let's go" before the same question (e2e 18.11)
                    # a request for the language itself is answered by "ok, in Russian", never by the model's own
                    # retelling of the consent before the consent (the owner's chat, 2026-11-19)
                    lead = (say("lang.ok", seen) if understand.yes(said) or understand.wants_language(said)
                            else react(seen, say("consent.ask", seen)))
                    if not lead and pending is not None:            # shown already in the other language
                        lead = say("lang.ok", seen)
                    self._ask_consent(uid, chat_id, seen, fixed, lead)
                return
        if pending is None or command:                          # first contact (or after a restart), or /start again
            if said and understand.no(said):
                self._declined(uid, chat_id, lang)
            else:
                self._ask_consent(uid, chat_id, lang, fixed, react(lang, say("consent.ask", lang)))
            return
        if understand.no(said):
            self._declined(uid, chat_id, lang)
            return
        if understand.yes(said):
            self._agree(uid, chat_id, lang, react(lang, ""))
            return
        want = understand.wants_language(said)
        again = understand.wants_repeat(said)
        reading = None if (want or again) else self._think(self._consent_step(uid, lang, say("consent.ask", lang)), said)
        self._for_hr(None, reading)
        if not (want or again) and self._list_asked(None, uid, said, reading):
            self._remember(uid, lang, fixed)
            lead = reading.reply if reading is not None and reading.reply else say("list.later", lang)
            self.send(chat_id, dialog.reask(lead, say("consent.ask", lang), self._lines(), lang=lang, nudges=False))
            return
        want = self._wanted(said, reading)
        if want and want != lang:
            self._ask_consent(uid, chat_id, want, True, self._in(want, reading, "lang.ok"))
        elif want or again or (reading is not None and reading.intent == "repeat"):
            self._ask_consent(uid, chat_id, lang, fixed, reading.reply if reading is not None else
                              say("lang.ok" if want else "repeat", lang))
        elif reading is not None and reading.intent == "no":
            self._declined(uid, chat_id, lang)
        else:
            self._remember(uid, lang, fixed)
            if reading is not None and reading.reply:
                self.send(chat_id, reading.reply if reading.intent == "wait"
                          else dialog.reask(reading.reply, say("consent.ask", lang), self._lines(), lang=lang,
                                            nudges=False))
            else:
                self.send(chat_id, say("consent.again", lang))

    def _declined(self, uid: int, chat_id: int, lang: str) -> None:
        self._pending.pop(uid, None)
        self.send(chat_id, say("declined", lang))                # nothing was stored, nothing is

    def _agree(self, uid: int, chat_id: int, lang: str, lead: str = "") -> None:
        if not self.guard.new_person(uid):
            self.send(chat_id, say("busy", lang))
            return
        want_list = bool((self._pending.get(uid) or {}).get("want_list"))
        chat = BotChat.objects.create(telegram_user_id=uid, chat_id=chat_id, language=lang, consent_at=records.now(),
                                      data={"door": self.door(), **({"want_list": True} if want_list else {})})
        records.event("bot.consent", detail=lang)
        self._pending.pop(uid, None)
        self._jobs(chat, lead)

    # ------------------------------------------------------------------ what a chat keeps from step to step
    STICKY = ("door", "want_list", "topic", "before_yes", "script")        # kept when a step resets `data` (the rest is the step's own)

    def door(self) -> str:
        """Which door this chat talks through (the bot, or the company account): its reminders go only from it."""
        return type(self).__name__

    @classmethod
    def _sticky(cls, chat: BotChat, **fresh: Any) -> Dict[str, Any]:
        """A step's new `data`: what it sets, plus what the chat keeps across steps (STICKY)."""
        old = chat.data if isinstance(chat.data, dict) else {}
        return {**{k: old[k] for k in cls.STICKY if k in old}, **fresh}

    def _list_asked(self, chat: Optional[BotChat], uid: int, said: str, reading: Optional[dialog.Reading]) -> bool:
        """The person asked for every question at once before the interview: remembered (the questions then come as
        one list), True so the step says so and asks its own thing again."""
        if not (understand.wants_list(said) or (reading is not None and reading.intent == "list")):
            return False
        if chat is not None:
            chat.data = {**(chat.data if isinstance(chat.data, dict) else {}), "want_list": True}
            chat.save(update_fields=["data", "updated_at"])
        elif uid in self._pending:
            self._pending[uid]["want_list"] = True
        return True

    # ------------------------------------------------------------------ the old version's buttons (still pressed)
    def _button(self, uid: int, chat_id: int, data: str, user: Dict[str, Any]) -> None:
        chat = BotChat.objects.filter(telegram_user_id=uid).first()
        if data in ("c:ok:uz", "c:ok:ru"):
            lang = data[-2:]
            if chat is None:
                self._agree(uid, chat_id, lang)
                return
            if chat.language != lang:
                chat.language = lang
                chat.save(update_fields=["language", "updated_at"])
            self._jobs(chat)
            return
        if data == "c:no":
            if chat is not None:
                self.forget(uid, chat_id, str(user.get("username") or ""))
            else:
                self._declined(uid, chat_id, self._language(uid, user))
            return
        if chat is None:
            lang = self._language(uid, user)
            self._ask_consent(uid, chat_id, lang, bool((self._pending.get(uid) or {}).get("fixed")))
            return
        if data == "m:apply":
            self._jobs(chat)
        elif data.startswith("j:") and data[2:].isdigit():
            self._pick(chat, int(data[2:]))

    # ------------------------------------------------------------------ the vacancy, in words
    def _jobs(self, chat: BotChat, note: str = "", every: bool = False) -> None:
        """The open vacancies the person has not applied to yet: one → "…Shunga topshirasizmi?", several → a numbered
        list (they answer with a number or a part of the name). Kept on the chat as `data.offer` until they answer. An
        interview still open comes first: its question again (an old button pressed mid-interview leads back to it)."""
        lang = chat.language
        active = (InterviewSession.objects.filter(status="ACTIVE", candidate__card__origin__in=self.ORIGINS,
                                                  candidate__card__telegram_user_id=chat.telegram_user_id)
                  .select_related("candidate", "job").first())
        if active is not None:
            chat.candidate, chat.job, chat.state, chat.data = active.candidate, active.job, "INTERVIEW", self._sticky(chat)
            chat.save(update_fields=["candidate", "job", "state", "data", "updated_at"])
            self._ask(chat, active, lead=note)
            return
        jobs, applied = self._offer(chat.telegram_user_id)
        written = None if every or chat.job_id else self._written_job(chat)
        if written is not None and all(j.id != written.id for j in jobs):
            jobs = [written, *jobs]
        open_jobs = Job.objects.filter(status=JobStatus.ACTIVE)
        lead = f"{note}\n\n" if note else ""
        if not jobs:
            text = say("already.all" if applied and open_jobs.filter(id__in=applied).exists() else "jobs.none", lang)
            if chat.state != "DONE":
                chat.state = "MENU"
            chat.data = self._sticky(chat)
            chat.save(update_fields=["state", "data", "updated_at"])
            self.send(chat.chat_id, lead + text)
            return
        card = None if every else self._profile(chat)
        if written is not None:
            # we wrote first about THIS vacancy and they said yes to it: no list again (the owner's e2e, 19.11: «ha
            # qiziq» to «UI/UX dizayner kerak» got «Сейчас ищем: 1. UI/UX 2. 3D»)
            chat.state, chat.data = "ASK_JOB", self._sticky(chat, offer=[written.id])
            chat.save(update_fields=["state", "data", "updated_at"])
            self._pick(chat, written.id, lead=note)
            return
        fit = None if every else vacancies.fitting(card if card is not None else self._profile(chat), jobs)
        if fit is not None and not fit:
            # a person from the reserve whose profile fits none of them: said honestly, kept in the reserve, the other
            # openings only when they want them (the owner's chat, 2026-11-19: a seller was offered UI/UX and 3D)
            role = vacancies.role_of(self._profile(chat))
            chat.state, chat.data = "ASK_JOB", self._sticky(chat, offer=[j.id for j in jobs], nofit=True)
            chat.save(update_fields=["state", "data", "updated_at"])
            records.event("bot.no_fitting_vacancy", candidate=self._reserve_of(chat))
            self.send(chat.chat_id, lead + (say("nofit", lang, role=role) if role else say("nofit.plain", lang)))
            return
        if fit:
            jobs = fit                                          # what fits their profile: offered first and alone
        chat.state, chat.data = "ASK_JOB", self._sticky(chat, offer=[j.id for j in jobs])
        chat.save(update_fields=["state", "data", "updated_at"])
        if len(jobs) == 1:
            text = say("jobs.one", lang, job=clean(jobs[0].title, 80))
        else:
            text = say("jobs.many", lang, list="\n".join(f"{i}. {clean(j.title, 60)}" for i, j in enumerate(jobs, 1)))
        self.send(chat.chat_id, lead + text)

    def _choose(self, chat: BotChat, msg: Dict[str, Any]) -> None:
        """The answer to the vacancy question: yes / no to the one, a number or a name from the list (the code's
        reading, else the model's, from the offered list only); a question about the vacancies, the company or what
        comes next is answered first and the vacancy asked again; "на русском" switches the language and shows them
        again. Without the model: asked again."""
        lang = chat.language
        offer = [int(x) for x in (chat.data or {}).get("offer") or [] if str(x).isdigit()]
        if not offer:
            self._jobs(chat)
            return
        said = clean(msg.get("text") or "", 300)
        if (chat.data or {}).get("nofit"):
            self._nofit_answer(chat, said)
            return
        rows = {j.id: j for j in Job.objects.filter(id__in=offer)}
        jobs = [rows[i] for i in offer if i in rows]
        titles = [rows[i].title if i in rows else "" for i in offer]
        pick = understand.which(said, titles) if said else None
        one = len(offer) == 1
        again = say("jobs.one.again" if one else "jobs.many.ask", lang)
        reading = None
        if said and not understand.bare(said) and not understand.no(said):
            reading = self._think(self._step(
                lang, "job", "whether they apply to the one vacancy offered (yes / no)" if one else
                "which of the listed vacancies they choose (its number or name), or none", after=again, jobs=jobs), said)
            self._for_hr(chat, reading)
        lead = reading.reply if reading is not None else ""
        want = self._wanted(said, reading)
        if want:
            if want != lang:
                self._switch(chat, want)
                self._jobs(chat, self._in(want, reading, "lang.ok"))
            else:
                self._jobs(chat, lead or say("lang.ok", lang))
            return
        if understand.wants_repeat(said) or (pick is None and reading is not None and reading.intent == "repeat"):
            self._jobs(chat, lead)
            return
        if pick is None and self._list_asked(chat, chat.telegram_user_id, said, reading):
            self.send(chat.chat_id, dialog.reask(lead or say("list.later", lang), again, self._lines(), lang=lang,
                                                 nudges=False))
            return
        if said and understand.no(said) or (pick is None and reading is not None and reading.intent == "no"):
            self._rest(chat, dialog.join(lead, say("jobs.later", lang)))
            return
        if pick is None and said and one and understand.yes(said):
            pick = 0
        if pick is None and reading is not None:
            if one and (reading.intent == "yes" or (reading.intent in ("pick", "answer") and reading.job in (None, 1))):
                pick = 0
            elif not one and reading.intent in ("pick", "answer", "yes") and reading.job is not None:
                pick = reading.job - 1
        if pick is not None and 0 <= pick < len(offer):
            self._pick(chat, offer[pick], lead=lead)
        elif reading is not None and reading.reply and reading.intent in ("wait", "stop"):
            self.send(chat.chat_id, dialog.join(reading.reply, say("stop.hint", lang) if reading.intent == "stop" else ""))
        elif lead:
            self.send(chat.chat_id, dialog.reask(lead, again, self._lines(), lang=lang, nudges=False))
        elif reading is not None and reading.intent == "question":
            self.send(chat.chat_id, dialog.join(self._unknown(said, lang), again))
        else:
            self.send(chat.chat_id, say("jobs.one.again" if one else "jobs.many.again", lang))

    def _profile(self, chat: BotChat) -> Optional[CandidateCard]:
        """The profile the company has of this person (the reserve card it wrote from), or None (the bot: none)."""
        cand = self._reserve_of(chat)
        return CandidateCard.objects.filter(candidate=cand).first() if cand is not None else None

    def _nofit_answer(self, chat: BotChat, said: str) -> None:
        """After «nothing open fits your profile — want to hear what else is open?»: yes shows every opening, no keeps
        them in the reserve; anything else is answered and asked again."""
        lang = chat.language
        ask = say("nofit.ask", lang)
        reading = None
        if said and not understand.bare(said):
            reading = self._think(self._step(lang, "job", "whether they want to hear which other vacancies are open "
                                             "now (yes / no); nothing open fits their profile, they stay in the "
                                             "reserve either way; never name or praise a vacancy yourself",
                                             after=ask), said)
            self._for_hr(chat, reading)
        lead = reading.reply if reading is not None else ""
        want = self._wanted(said, reading)
        if want and want != lang:
            self._switch(chat, want)
            chat.data = self._sticky(chat)
            self._jobs(chat, self._in(want, reading, "lang.ok"))
            return
        if understand.no(said) or (reading is not None and reading.intent in ("no", "stop")):
            self._rest(chat, dialog.join(reading.ack if reading is not None else "", say("jobs.reserve", lang)))
            return
        if understand.yes(said) or (reading is not None and reading.intent in ("yes", "pick")):
            self._jobs(chat, reading.ack if reading is not None else "", every=True)
            return
        if reading is not None and reading.intent == "wait":
            self.send(chat.chat_id, reading.reply or say("later", lang))
            return
        self.send(chat.chat_id, dialog.reask(lead, ask, self._lines(), lang=lang, nudges=False) if lead else ask)

    def _rest(self, chat: BotChat, text: str) -> None:
        """No vacancy question open any more (the person said no, or cannot apply now): the next word shows them again."""
        if chat.state == "ASK_JOB":
            chat.state, chat.data = "MENU", self._sticky(chat)
            chat.save(update_fields=["state", "data", "updated_at"])
        self.send(chat.chat_id, text)

    def _pick(self, chat: BotChat, job_id: int, lead: str = "") -> None:
        job = Job.objects.filter(id=job_id, status=JobStatus.ACTIVE).first()
        if job is None:
            self._jobs(chat, dialog.join(lead, say("jobs.closed", chat.language)))
            return
        mine = self._mine_on(chat, job)
        if mine.exists():
            cand = mine.first()
            active = InterviewSession.objects.filter(candidate=cand, status="ACTIVE").first()
            if active is not None:
                chat.candidate, chat.job, chat.state = cand, job, "INTERVIEW"
                chat.save(update_fields=["candidate", "job", "state", "updated_at"])
                self._ask(chat, active, lead=lead)
                return
            self._rest(chat, dialog.join(lead, say("already", chat.language)))
            return
        if not self.guard.may_apply(chat.telegram_user_id):
            self._rest(chat, dialog.join(lead, say("too.many", chat.language)))
            return
        chat.job, chat.state, chat.data, chat.candidate = job, "ASK_NAME", self._sticky(chat), None
        chat.save(update_fields=["job", "state", "data", "candidate", "updated_at"])
        self.send(chat.chat_id, dialog.join(lead, say("ask.name", chat.language)))

    # ------------------------------------------------------------------ the model-led conversation (led.py)
    # From the first word until the interview begins, the model leads (the owner, 2026-11-19: «он должен уметь
    # самостоятельно думать»); the code reads the phone and the yes itself, records, says the promise once and never
    # asks again for what it has. The interview itself stays the talking model's conversation in `_answer`.
    LED_STATES = ("ASK_JOB", "ASK_NAME", "ASK_PHONE", "MENU")
    LED = True                              # False: the old steps even with a talking model (older tests pin them)
    ABOUT = re.compile(r"(?i)(kompaniy|компани|фирм|firma|qanaqa\s+joy|nima\s+(?:qilasiz|ish\s+qila)|чем\s+занима|"
                       r"\bage\b|эйдж)")

    def _led_offer(self, uid: int, chat: Optional[BotChat]) -> tuple:
        """(the vacancies on offer, the company's first message to them or "", the profile's fit: None | [] | jobs)."""
        if chat is not None and chat.job_id:
            job = Job.objects.filter(id=chat.job_id).first()
            return ([job] if job is not None else []), self._opening(uid, chat), None
        probe = chat if chat is not None else BotChat(telegram_user_id=uid)
        written = self._written_job(probe)
        opening = self._opening(uid, probe)
        if written is not None and opening:
            return [written], opening, None                 # we wrote about THIS one: no other vacancy, no list
        cand = self._reserve_of(probe)
        card = CandidateCard.objects.filter(candidate=cand).first() if cand is not None else None
        # every open vacancy applied to already (a hired card stays after /stop — the owner's chat 21.11 18:24 got
        # «Hozircha ochiq ish yoʻq» with job 4 open): those are still the ones to talk about, never «nothing open»
        jobs = self._offer(uid)[0] or self._open_applied(uid)
        opening = self._opening(uid, probe)
        if card is not None and card.vacancy_id and any(j.id == card.vacancy_id for j in jobs) and opening:
            return [j for j in jobs if j.id == card.vacancy_id], opening, None      # we wrote about THIS one
        fit = vacancies.fitting(card, jobs) if card is not None else None
        return (fit or jobs), opening, fit

    def _open_applied(self, uid: int) -> List[Any]:
        applied = self._offer(uid)[1]
        return list(Job.objects.filter(status=JobStatus.ACTIVE, id__in=applied).order_by("-created_at", "-id")
                    [:MAX_JOBS]) if applied else []

    def _applied_facts(self, uid: int, jobs: Sequence[Any]) -> List[str]:
        """Nothing left to offer because they applied to every open vacancy (a hired card stays after /stop — the
        owner's chat 21.11 17:55): those vacancies still go to the model as facts, so «oyligi qancha?» gets the
        salary, never only «aniq oylik suhbatda»."""
        if jobs:
            return []
        applied = self._offer(uid)[1]
        open_ = Job.objects.filter(status=JobStatus.ACTIVE, id__in=applied).order_by("-created_at", "-id")[:MAX_JOBS]
        return [f"An open vacancy they applied to before: {dialog._job_line(i, j)}" for i, j in enumerate(open_, 1)]

    def _opening(self, uid: int, chat: BotChat) -> str:
        """The company's own first message to this person (outreach), when it wrote first."""
        from ..yollash_models import OutreachMessage, OutreachStatus
        cand = self._reserve_of(chat) or (chat.candidate if getattr(chat, "candidate_id", None) else None)
        if cand is None:
            return ""
        row = (OutreachMessage.objects.filter(contact__candidate=cand, status=OutreachStatus.SENT)
               .order_by("-sent_at", "-id").first())
        return str(row.text or "") if row is not None else ""

    def _have(self, chat: Optional[BotChat]) -> Dict[str, str]:
        """What the program already has of this person: consent, vacancy, name, phone."""
        out: Dict[str, str] = {}
        if chat is None:
            return out
        out["consent"] = "yes"
        data = chat.data if isinstance(chat.data, dict) else {}
        if chat.job_id:
            out["vacancy"] = str(chat.job_id)
        if data.get("name"):
            out["name"] = str(data["name"])
        if data.get("phone"):
            out["phone"] = str(data["phone"])
        if chat.candidate_id:
            cand = Candidate.objects.filter(id=chat.candidate_id).only("first_name", "last_name", "phone").first()
            if cand is not None and cand.phone:
                out.setdefault("name", f"{cand.first_name} {cand.last_name}".strip())
                out.setdefault("phone", cand.phone)
        return out

    @staticmethod
    def _phone_of(text: str) -> tuple:
        """(the phone in a message as +998…, the message without it) — or ("", the message)."""
        raw = text.strip()
        found = re.fullmatch(r"\+?[\d\s\-()]{9,20}", raw) and raw
        match = None if found else PHONE_IN.search(text)
        if found:
            digits, rest = re.sub(r"\D", "", raw), ""
        elif match is not None:
            digits = re.sub(r"\D", "", match.group(0))
            rest = " ".join((text[:match.start()] + "\n" + text[match.end():]).split(" "))
        else:
            return "", text
        phone = uz_phone(digits)
        return (phone, rest) if phone else ("", text)

    @staticmethod
    def _name_of(text: str, asked: bool) -> str:
        """A name the person gave in so many words («ismim …», «меня зовут …»), on any line of the message; a line
        that is only a name counts when the name was what the chat was waiting for."""
        for line in [x for x in re.split(r"[\n;]+", text) if x.strip()]:
            line = re.sub(r"(?i)^\s*(?:ha|xa|xop|hop|mayli|ok|ок|да|хоп|ладно)\b[\s,!.)]*", "", line)  # «ha, men …»
            led_in = bool(understand.NAME_LEAD.match(understand.without_polite(line)))   # «Salom, men …» too
            # a bare line counts only when it looks like a name: «keyingi haftadan chiqa olaman» to «ismingiz?» is none
            # (the stand 26.11: it became the card's name)
            if (not line.strip() or not (led_in or (asked and understand.name_only(line))) or understand.yes(line)
                    or understand.no(line)):
                continue
            who, _ = understand.name(line)
            who = " ".join(w[:1].upper() + w[1:] if w.islower() else w for w in who.split())
            if who and 2 <= len(who) <= 80 and NAME.match(who):
                return who
        return ""

    def _led_take(self, chat: BotChat, job: Job) -> str:
        """The vacancy chosen (the old `_pick`'s checks, nothing sent): "" when taken, else what to tell them."""
        if job.status != JobStatus.ACTIVE:
            return say("jobs.closed", chat.language)
        if self._mine_on(chat, job).exists():
            return say("already", chat.language)
        if not self.guard.may_apply(chat.telegram_user_id):
            return say("too.many", chat.language)
        chat.job, chat.state, chat.candidate = job, "ASK_NAME", None
        data = self._sticky(chat, **{k: v for k, v in (chat.data or {}).items() if k in ("name", "phone")})
        questions, _ = self._questions_for(chat, job)
        data["qs"] = {"job": job.id, "q": [q.as_dict() for q in questions]}
        chat.data = data
        chat.save(update_fields=["job", "state", "data", "candidate", "updated_at"])
        return ""

    def _led_start(self, uid: int, chat_id: int, user: Dict[str, Any]) -> None:
        """/start from someone new: who writes and what is open, in a line — never a form to agree to."""
        lang = self._language(uid, user)
        self._remember(uid, lang, False)
        jobs, opening, _ = self._led_offer(uid, None)
        self.send(chat_id, dialog.join(say("hello", lang, team=self.company or say("team.plain", lang)),
                                       self._offer_text(jobs, lang)))

    @staticmethod
    def _offer_text(jobs: Sequence[Any], lang: str) -> str:
        if not jobs:
            return say("jobs.none", lang)
        if len(jobs) == 1:
            return say("jobs.one", lang, job=clean(jobs[0].title, 80))
        return say("jobs.many", lang, list="\n".join(f"{i}. {clean(j.title, 60)}" for i, j in enumerate(jobs, 1)))

    def _led(self, uid: int, chat_id: int, msg: Dict[str, Any], user: Dict[str, Any],
             chat: Optional[BotChat]) -> bool:
        """One turn before the interview, led by the model (led.py). False: not this path's (no talking model, a
        step after the vacancy question's «nothing fits», a voice message, a contact, steering) — the steps go on."""
        if self.talk is None or not self.LED:
            return False
        if chat is not None and (chat.state not in self.LED_STATES or (chat.data or {}).get("nofit")):
            return False
        text = clean(msg.get("text") or "", 1000)
        if (not text or text.startswith("/") or looks_like_instructions(text)
                or any(k in msg for k in ("contact", "voice", "audio", "video_note"))):
            return False
        from . import led
        from .outreach import clear_language
        jobs, opening, fit = self._led_offer(uid, chat)
        if fit is not None and not fit and chat is None:
            return False                                    # nothing open fits their profile: said honestly by the steps
        now = self._now()
        had = self._have(chat)
        first_word = chat is None and not (now.talk if now is not None else []) and not opening
        # what the code reads itself: a yes, a phone, a name, the vacancy, a refusal
        yes = understand.yes(text)
        phone, rest = self._phone_of(text) if "phone" not in had else ("", text)
        typed = PHONE_IN.search(text) if not phone and "phone" not in had else None
        # «90 000 00 00», «996999222220»: no Uzbek mobile, not taken, asked again politely (Jasur 28.11)
        fake = typed is not None and (fake_phone(typed.group(0)) or len(re.sub(r"\D", "", typed.group(0))) >= 9)
        asked_name = bool(chat is not None and chat.state == "ASK_NAME" and "name" not in had and not
                          (now is not None and now.talk and now.talk[-1].get("by") == dialog.PERSON))
        name = self._name_of(rest, False) if "name" not in had else ""
        lang = chat.language if chat is not None else self._language(uid, user)
        # the language follows whole sentences, never a name or a number written in Latin letters
        kept_script = (chat.data or {}).get("script", "") if chat is not None and isinstance(chat.data, dict) else \
            (self._pending.get(uid) or {}).get("script", "")
        want = understand.wants_language(text) or (clear_language(text, kept_script) if not (phone or name) else None)
        if want in LANGS and want != lang:
            lang = want
            if chat is not None:
                self._switch(chat, want)
        if chat is None and understand.no(text):
            self._declined(uid, chat_id, lang)
            return True
        titles = [j.title for j in jobs]
        pick = None if (chat is not None and chat.job_id) else understand.which(text, titles) if len(jobs) > 1 else None
        will = dict(had)
        if yes or phone or name or pick is not None:
            will["consent"] = "yes"
        if phone:
            will["phone"] = phone
        if name:
            will["name"] = name
        if "consent" in will and "vacancy" not in will and (pick is not None or len(jobs) == 1):
            will["vacancy"] = "chosen"
        read_now = ([f"their phone ({'given'})"] if phone else []) + (["their name"] if name else []) + \
            (["a yes"] if yes and "consent" not in had else [])
        topics: List[str] = []
        if chat is not None and isinstance((chat.data or {}).get("qs"), dict):
            topics = [(q.get("ru") if lang == "ru" else q.get("uz")) or q.get("uz") or ""
                      for q in chat.data["qs"].get("q") or []]
        missing = [m for m in ("consent", "vacancy", "name", "phone") if m not in will]
        situation = led.Situation(
            lang=lang, company=self.company, about=self.about, opening=opening, consent="consent" in had,
            jobs=jobs, job_title=jobs[0].title if (chat is not None and chat.job_id and jobs) else "",
            have=[k for k in ("consent", "vacancy", "name", "phone") if k in will], missing=missing,
            read_now=read_now, topics=topics, buttons=self.BUTTONS,
            facts=self._facts() + self._applied_facts(uid, jobs) + (
                [f"They said earlier in this chat: «{clean(x, 200)}» — a topic it answers is never asked; put it in "
                 "\"answered\"" for x in ((chat.data or {}).get("before_yes") or [])]
                if chat is not None and isinstance(chat.data, dict) else []) + ([("Their new message has a phone number that is no one's (zeros or one digit over "
                                     "and over): it was not taken. " if fake_phone(typed.group(0)) else
                                     "Their new message has a number that is not an Uzbek mobile (+998 XX XXX XX "
                                     "XX): it was not taken. ") + "Ask for their number again politely in a few "
                                    "words, in the form +998 90 123 45 67, no explanation."] if fake else []),
            fit=("Their profile fits these vacancies best; offer them first." if fit else ""),
            promise_days=0,                         # no data-promise line in the chat (the owner, 19.11)
            script=self._script(text, now.talk if now is not None else []))
        situation.lessons = darslar.block()
        turn = None
        self._busy()
        try:
            turn = led.read(self.talk, situation, said=text, talk=now.talk if now is not None else [],
                            names=[*self._names(chat), *([name] if name else [])])
        except Exception as exc:  # noqa: BLE001 — never silence: the code's own words go
            records.event("bot.error", detail=f"led {type(exc).__name__}")
        if turn is not None and now is not None:
            now.intent, now.for_hr = turn.intent, turn.for_hr
            if turn.language in LANGS and turn.language != lang and understand.wants_language(text) is None:
                lang = turn.language
                if chat is not None:
                    self._switch(chat, lang)
        intent = turn.intent if turn is not None else ""
        reply = turn.reply if turn is not None else ""
        if turn is None and not name and asked_name:       # no model to read it: a bare name to «what is your name»
            name = self._name_of(rest, True)
        if turn is not None and not turn.injection:
            name = (name or turn.name) if "name" not in had else ""
            if name and not (2 <= len(name) <= 80 and NAME.match(name)):
                name = ""
            if pick is None and turn.vacancy is not None and not (chat is not None and chat.job_id):
                pick = turn.vacancy - 1
        if intent == "stop":
            self.send(chat_id, dialog.join(reply, say("stop.hint", lang)))
            return True
        if chat is None and intent == "no" and not (yes or phone or name):
            self._declined(uid, chat_id, lang)
            return True
        agreed = bool(yes or phone or name or pick is not None or
                      (turn is not None and not turn.injection and (turn.consent is True or intent in ("yes", "pick"))))
        if understand.wants_list(text) or intent == "list":
            self._list_asked(chat, uid, text, None)
        notes: List[str] = []
        if chat is None:
            if not agreed:
                self._remember(uid, lang, True)
                if not reply:
                    reply = self._led_fallback(text, lang, jobs, first_word, missing)
                self.send(chat_id, reply)
                return True
            if not self.guard.new_person(uid):
                self.send(chat_id, say("busy", lang))
                return True
            want_list = bool((self._pending.get(uid) or {}).get("want_list"))
            chat = BotChat.objects.create(telegram_user_id=uid, chat_id=chat_id, language=lang,
                                          consent_at=records.now(), state="ASK_JOB",
                                          data={"door": self.door(), **({"want_list": True} if want_list else {}),
                                                **({"script": self._pending[uid]["script"]}
                                                   if (self._pending.get(uid) or {}).get("script") else {})})
            records.event("bot.consent", detail=lang)
            self._pending.pop(uid, None)
        if not chat.job_id and jobs and (pick is not None or len(jobs) == 1) and \
                (agreed or "consent" in had) and intent not in ("no", "wait"):
            index = pick if pick is not None and 0 <= pick < len(jobs) else 0
            blocked = self._led_take(chat, jobs[index])
            if blocked:
                notes.append(blocked)
        elif not chat.job_id and intent == "no":
            chat.state = "MENU"
            chat.save(update_fields=["state", "updated_at"])
        data = dict(chat.data if isinstance(chat.data, dict) else {})
        if name:
            data["name"] = name
        if phone:
            data["phone"] = phone
        if name or phone:
            chat.data = data
            if chat.job_id and chat.state == "ASK_NAME" and data.get("name"):
                chat.state = "ASK_PHONE"
            chat.save(update_fields=["data", "state", "updated_at"])
        promised = any("/stop" in line for line in self._lines())
        session = None
        if chat.job_id and data.get("name") and data.get("phone") and chat.state in ("ASK_NAME", "ASK_PHONE"):
            session = self._open_application(chat, str(data["phone"]), str(user.get("username") or "")[:64])
            if session is None:
                notes.append(say("jobs.closed", lang))
        if not reply:
            reply = self._led_fallback(text, lang, jobs, False, []) if (turn is None or intent == "question") else ""
        parts = [reply] if reply else []
        if False:                                   # the owner 19.11: never «90 kunda oʻchadi, /stop…» in the chat
            parts.append(say("promise", lang, days=self._days()))
        parts += notes
        if session is not None:
            if (chat.data or {}).get("want_list"):
                self.send(chat_id, "\n\n".join(p for p in parts if p))
                self._send_list(chat, session)
                return True
            # what they told already is never asked (the owner's chat 21.11 19:31: «Oldin sotuvda ishlaganmisiz?» after
            # «man oldin hech qayerda ishlamaganman» in their first message): those topics are answered from the chat
            answered = dict(turn.answered) if turn is not None else {}
            if not topics and not answered:
                answered = self._told_before(chat, session, text, rest)
            session = self._skip_known(chat, session, answered, text)
            if session.status != "ACTIVE":
                self.send(chat_id, "\n\n".join(p for p in parts if p))
                self._finish(chat, session)
                return True
            if not (reply and dialog.asks(reply)):
                lead = say("interview.start", lang, name=session.candidate.first_name, count="", minutes="")
                parts.append(f"{lead}\n\n{self._asked(session, lang)}" if not reply else self._asked(session, lang))
            self.send(chat_id, "\n\n".join(p for p in parts if p), {"remove_keyboard": True} if self.BUTTONS else None)
            return True
        if chat.state == "MENU" or intent in ("wait", "no"):
            self.send(chat_id, "\n\n".join(p for p in parts if p) or say("later", lang))
            return True
        still = [m for m in ("vacancy", "name", "phone") if m not in self._have(chat)]
        # the model already asked for it in its own words («…raqamingizni yozib yuboring» has no «?»): no second ask
        # from the code (the owner's chat 19.11 21:37: the same ask twice in a row)
        ask = self._led_ask(still, lang, jobs) if still else ""
        if fake and still and still[0] == "phone":
            ask = say("bad.phone", lang)                    # how to write it, once: +998 90 123 45 67
        # …and never its own ask right after the last one when the model's reply moves the talk itself (asks
        # something), nor after they dodged it (the coordinator 21.11: «nomer tashlang» in almost every reply «давит»);
        # a reply that asks nothing gets the step's own question under it (the audit 26.11: «faqat HR koʻradi» alone
        # after the vacancy, no ask for the name)
        if ask and reply and not (phone or name or fake) and ovoz.nags(ask, dialog.bot_lines(now.talk if now else []), text):
            # (the reply asks them something while they talk about something else, or they dodged it)
            if (dialog.asks(reply) and ("?" in text or self._asks_back(text))) or \
                    {"phone_why", "salary"} & set(ovoz.situations(text)):
                ask = ""
        if ask and not self._asks_for(reply, still, jobs) and not notes:
            # the model's own question about something else goes: two questions in one message, and an interview topic
            # asked before the number came back once the interview began (the stand 27.11)
            if parts and parts[0] == reply and dialog.asks(reply):
                parts[0] = dialog.without_question(reply)
                parts = [p for p in parts if p]
            parts.append(ask)
        markup = self._phone_button(lang) if "phone" in still and "name" not in still else None
        self.send(chat_id, "\n\n".join(p for p in parts if p), markup)
        return True

    ASKS_BACK = re.compile(r"(?i)(\?|\b(?:nima|nimaga|qanaqa|qanday|qancha|qayerda|qachon|kim|что|как|какая|какой|"
                           r"сколько|где|когда|кто)\b|\b\w{3,}(?:mi|mu|mikan)\b)")

    def _asks_back(self, text: str) -> bool:
        """A short question back (six words at most), read by code when no model can."""
        return len(str(text or "").split()) <= 6 and bool(self.ASKS_BACK.search(str(text or "")))

    ASKS_FOR = re.compile(r"(?i)(yozib yuboring|yozing|yuboring|tashlang|напишите|пришлите|отправьте|скиньте|"
                          r"\bism|familiya|raqam|имя|фамили|номер|vakansiya|вакансию)")

    GIVEN = re.compile(r"(?i)(raqam|nomer|номер|telefon|телефон)")
    ASKS_NAME = re.compile(r"(?i)(\bism|familiya|исм|фамили|\bимя\b|\bимени\b|зовут)")
    ASKS_JOB = re.compile(r"(?i)(qaysi|qaysini|какая|какую|какой|что ближе|1 или 2|1 yoki 2|vakansiya|вакансию)")

    def _asks_for(self, reply: str, still: Sequence[str], jobs: Sequence[Any] = ()) -> bool:
        """Whether a reply asks for the first missing thing itself (the vacancy — «что ближе, UI/UX или 3D?» —, the
        name, the number)."""
        reply = str(reply or "")
        if not reply or not still:
            return bool(reply) and not still
        need = still[0]
        if need != "vacancy" and any(self._asks_for(reply, [m], jobs) for m in still[1:]):
            return True                                 # the number asked first (a fake one given): the ask is there
        if need == "vacancy":
            low = reply.casefold()
            named = sum(1 for j in jobs if (clean(j.title, 60).split() or [""])[0].casefold() in low)
            return bool(self.ASKS_JOB.search(reply) or (named >= min(2, len(jobs)) and dialog.asks(reply)))
        if need == "name":
            return bool(self.ASKS_NAME.search(reply)) and bool(self.ASKS_FOR.search(reply) or dialog.asks(reply))
        return bool(self.GIVEN.search(reply)) and bool(self.ASKS_FOR.search(reply) or dialog.asks(reply))

    def _unknown(self, text: str, lang: str, chat: Optional[BotChat] = None) -> str:
        """The code's answer to a question the model's reply could not answer: what the company is, when they asked
        about it; «yes, I have your number» about their own number; else a short honest «I do not know that exactly»
        — never «I will find out and write» (the owner, 2026-11-19)."""
        if self.ABOUT.search(text or "") and self.about:
            return clean(self.about, 300)
        if chat is not None and self.GIVEN.search(text or "") and "phone" in self._have(chat):
            return say("got.phone", lang)
        return say("for.hr", lang)

    def _days(self) -> int:
        from . import limits
        return limits.retention_days()

    def _led_ask(self, still: Sequence[str], lang: str, jobs: Sequence[Any]) -> str:
        """The code's own short ask for the next missing thing; the vacancies' list goes once — shown in the last few
        messages, a short «which one?» instead (the audit 26.11: «да» got the whole list again)."""
        if "vacancy" in still:
            listed = len(jobs) > 1 and any(all(clean(j.title, 60) in line for j in jobs) for line in self._lines()[-2:])
            return say("jobs.many.again", lang) if listed else self._offer_text(jobs, lang)
        if "name" in still and "phone" in still:
            return say("ask.both", lang)
        if "name" in still:
            return say("ask.name.led", lang)
        return say("ask.phone.led", lang)

    def _led_fallback(self, text: str, lang: str, jobs: Sequence[Any], first_word: bool, missing: Sequence[str]) -> str:
        """The code's words when the model wrote nothing that may go: what the company is when they asked, else «I do
        not know that exactly» to a question; then, before the yes, what is open — never «shall we start?»."""
        bits = []
        if first_word:
            bits.append(say("hello", lang, team=self.company or say("team.plain", lang)))
        if "?" in text or self.ABOUT.search(text) or re.search(
                r"(?i)\b(nima|qanaqa|qanday|qancha|qayer|что|как|сколько|где|когда)\b", text):
            bits.append(self._unknown(text, lang))
        if "consent" in missing:
            bits.append(self._offer_text(jobs, lang))
        return dialog.sentences(*bits)                 # one message, never three fixed ones in a row (21.11 18:24)

    # ------------------------------------------------------------------ messages
    def _message(self, uid: int, chat_id: int, msg: Dict[str, Any], user: Dict[str, Any]) -> None:
        text = str(msg.get("text") or "")
        command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        chat = BotChat.objects.filter(telegram_user_id=uid).first()
        # a plain chat, as with a person (the owner 21.11 18:25: «убери нахуй тут команды»): no command is answered
        # with a fixed text. /stop still deletes what they left and stops the writing, without a word back; a bare
        # /start or /help is a «salom» and gets a live answer. Resetting a test chat: ./manage.py hr_reset_chat.
        if command == "/stop":
            self.forget(uid, chat_id, str(user.get("username") or ""), lang=self._language(uid, user), quiet=True)
            return
        if command in ("/start", "/help") and len(text.split()) == 1 and self.talk is not None and self.LED:
            msg, text, command = {**msg, "text": "salom"}, "salom", ""
        if chat is not None and not command:
            self._take_surname(chat, text)                      # «familiya Testov» after the name alone (21.11)
        if not command and self._led(uid, chat_id, msg, user, chat):
            return                                              # the model led this turn (led.py)
        if chat is None and command == "/start" and self.talk is not None and self.LED:
            self._led_start(uid, chat_id, user)
            return
        if chat is None:
            self._stranger(uid, chat_id, msg, user, command)    # /start (any payload, emp_ too) or anything: consent
            return
        if command == "/start":
            self._resume(chat)
            return
        if chat.state == "ASK_NAME":
            self._name(chat, msg)
        elif chat.state == "ASK_PHONE":
            self._phone(chat, msg, user)
        elif chat.state == "INTERVIEW":
            self._answer(chat, msg)
        elif chat.state == "ASK_JOB":
            self._choose(chat, msg)
        elif chat.state == "DONE":
            self._done(chat, msg)
        else:
            self._menu(chat, msg)

    SURNAME = re.compile(r"(?i)\b(?:familiya(?:m|si|siz)?|фамилия(?:м)?|familyam|familiyam)\s*[:\-–—]?\s*"
                         r"([^\W\d_][\w'ʻ’-]{1,39})(?!\s*\?)")
    NOT_SURNAME = {"nima", "nimaga", "nega", "kerak", "kerakmi", "kerakmas", "yoq", "yo'q", "yoʻq", "bor", "zachem",
                   "зачем", "нужна", "нужно", "нет", "не", "керак", "керакми", "нима", "нимага", "ham", "ҳам", "va"}

    def _take_surname(self, chat: BotChat, text: str) -> None:
        """A surname said in so many words («familiya Testov», «фамилия Тестов») when only the first name is kept: added
        to the name the chat holds, and to the card when it is made already with no surname (the live chat of 21.11:
        lastName stayed empty)."""
        found = self.SURNAME.search(str(text or ""))
        if not found or found.group(1).lower() in self.NOT_SURNAME:
            return
        surname = found.group(1)
        surname = surname[:1].upper() + surname[1:] if surname.islower() else surname
        if not NAME.match(surname):
            return
        data = dict(chat.data if isinstance(chat.data, dict) else {})
        name = str(data.get("name") or "").split()
        if len(name) == 1:
            data["name"] = f"{name[0]} {surname}"[:80]
            chat.data = data
            chat.save(update_fields=["data", "updated_at"])
        if chat.candidate_id:
            Candidate.objects.filter(id=chat.candidate_id, last_name="").update(last_name=surname[:80],
                                                                                 updated_at=records.now())

    def _menu(self, chat: BotChat, msg: Dict[str, Any]) -> None:
        """No question open (after a "no" to the vacancy, or none to apply to): what they wrote is answered, then the
        vacancies again — unless they only said no, wait or stop."""
        said = clean(msg.get("text") or "", 300)
        reading = None
        if said and not understand.bare(said):
            jobs = self._offer(chat.telegram_user_id)[0]
            reading = self._think(self._step(chat.language, "menu", "nothing: no question is open; the bot shows the "
                                             "open vacancies again after your reply", jobs=jobs), said)
            self._for_hr(chat, reading)
        want = self._wanted(said, reading)
        if want and want != chat.language:
            self._switch(chat, want)
            self._jobs(chat, self._in(want, reading, "lang.ok"))
            return
        if reading is not None and reading.reply and reading.intent in ("no", "wait", "stop"):
            self.send(chat.chat_id, dialog.join(reading.reply, say("stop.hint", chat.language)
                                                if reading.intent == "stop" else ""))
            return
        self._jobs(chat, reading.reply if reading is not None else "")

    def _done(self, chat: BotChat, msg: Dict[str, Any]) -> None:
        """After the interview: what they ask is answered (what happens next, when, another vacancy) — the decision is
        HR's and comes here; without the model, the fixed "it is being reviewed"."""
        from . import kochirish
        said = clean(msg.get("text") or "", 300)
        if self._place(chat, said):
            return
        reading = None
        move = kochirish.turn(chat, said, chat.language) if said else None   # another day: read by code first
        if said:
            job = Job.objects.filter(id=chat.job_id).first() if chat.job_id else None
            fixed = say(move.key, chat.language, **move.kw) if move is not None else self._waiting(chat.language)
            reading = self._think(self._step(chat.language, "done", move.needs if move is not None else
                                             "nothing: the questions are done; the company will get back to them "
                                             "later in this chat", after=fixed, jobs=[job] if job else [],
                                             job_title=job.title if job else ""), said, self._names(chat))
            self._for_hr(chat, reading)
            if move is None and reading is not None and reading.intent == "reschedule":
                move = kochirish.turn(chat, said, chat.language, intent="reschedule")
                reading = dialog.Reading("reschedule")          # its reply was for another step: the fixed text goes
        if move is not None:
            self.send(chat.chat_id, self._move_reply(chat, move, reading))
            return
        want = self._wanted(said, reading)
        if want and want != chat.language:
            self._switch(chat, want)
            self.send(chat.chat_id, dialog.join(self._in(want, reading, "lang.ok"), self._waiting(want)))
            return
        if reading is not None and reading.reply:
            self.send(chat.chat_id, dialog.join(reading.reply, say("stop.hint", chat.language)
                                                if reading.intent == "stop" else ""))
            return
        if reading is not None and reading.intent == "question":
            self.send(chat.chat_id, dialog.join(self._unknown(said, chat.language), self._waiting(chat.language)))
            return
        self.send(chat.chat_id, self._waiting(chat.language, chat))

    def _move_reply(self, chat: BotChat, move: Any, reading: Optional[dialog.Reading]) -> str:
        """The reply about another day: the model's, when it passed the checks, promises no hand-over (the owner 01.12:
        never «передам HR», «вам сообщат», «suhbatda kelishamiz») and was not said already; else the fixed one."""
        from . import kochirish
        fixed = say(move.key, chat.language, **move.kw)
        own = reading.reply if reading is not None else ""
        if own and not kochirish.HANDS_OFF.search(own) and not dialog.said_before(self._lines(), own):
            return own
        return fixed

    def _waiting(self, lang: str, chat: Optional[BotChat] = None) -> str:
        """"Thanks, HR will be in touch soon": on the bot, with the recruiter's own chat to write to (the owner,
        2026-11-19: incoming goes to the recruiter's account, the bot is the spare door); on the account itself,
        without. Once invited (taklif.py), the day, time and place instead."""
        from . import recruiter, taklif
        if chat is not None and chat.candidate_id:
            from . import kochirish
            moving = kochirish.waiting_on(chat.candidate_id)
            if moving is not None and moving.wish_day:
                return say("move.waiting", lang, day=taklif.short_day(moving.wish_day, lang))
            invite = taklif.sent_last(chat.candidate_id)
            if invite is not None and invite.day and invite.at and invite.meet_link and invite.mode == "ONLINE":
                return say("waiting.online", lang, day=taklif.nice_day(invite.day, lang),
                           time=invite.at.strftime("%H:%M"), link=invite.meet_link,
                           via=taklif.meet_name(invite) or ("ссылка" if lang == "ru" else "havola"))
            if invite is not None and invite.day and invite.at and invite.office is not None:
                return say("waiting.invited", lang, day=taklif.nice_day(invite.day, lang), time=invite.at.strftime("%H:%M"),
                           office=clean(invite.office.name, 80))
        link = recruiter.link() if self.DM_LINK else ""
        return dialog.join(say("waiting", lang), say("dm.hint", lang, link=link) if link else "")

    def _resume(self, chat: BotChat) -> None:
        if chat.state == "INTERVIEW":
            session = InterviewSession.objects.filter(candidate_id=chat.candidate_id, status="ACTIVE").first()
            if session is not None:
                lead = self._welcome_back(chat, session)
                if dialog.said_before(self._lines(), self._question(session, chat.language), dialog.RECENT_ASKED):
                    self.send(chat.chat_id, f"{lead.rsplit(chr(10) + chr(10), 1)[0]} {say('resume.above', chat.language)}")
                else:
                    self.send(chat.chat_id, f"{lead} {self._asked(session, chat.language)}".replace("\n\n ", "\n\n"))
                return
        if chat.state == "ASK_NAME":
            self.send(chat.chat_id, say("ask.name", chat.language))
            return
        if chat.state == "ASK_PHONE":
            self.send(chat.chat_id, say(self._k("ask.phone.again"), chat.language), self._phone_button(chat.language))
            return
        if chat.state == "DONE" and self._awaits_hr(chat):     # /start after the conversation: never asked again
            self.send(chat.chat_id, self._waiting(chat.language, chat))
            return
        self._jobs(chat)

    @staticmethod
    def _awaits_hr(chat: BotChat) -> bool:
        """The conversation is over and HR has not decided yet (no hire, no refusal): the person waits for HR."""
        if not chat.candidate_id:
            return False
        card = CandidateCard.objects.filter(candidate_id=chat.candidate_id).only("decision").first()
        return card is not None and not card.decision

    def _welcome_back(self, chat: BotChat, session: InterviewSession) -> str:
        """/start in the middle of the interview: a greeting, who writes, what is left and how to answer (the "text or
        voice, no rush" only when the bot has not said it yet) — then the question, as a recruiter would."""
        lang = chat.language
        team = say("team", lang, company=self.company) if self.company else say("team.plain", lang)
        left = len(session.questions) - session.position
        text = say("resume", lang, team=team, count=how_many(left, lang), minutes=minutes(left, lang))
        if not dialog.hint_given(self._lines()):
            text = f"{text} {say('hint', lang)}"
        last = len(session.questions) > 1 and session.position == len(session.questions) - 1
        return f"{text}\n\n" + ("" if last else say("resume.next" if session.position else "resume.first", lang))

    def _phone_button(self, lang: str) -> Optional[Dict[str, Any]]:
        """The one button the bot shows: Telegram's own "share my number" (request_contact); none on an account."""
        if not self.BUTTONS:
            return None
        return {"keyboard": [[{"text": say("phone.button", lang), "request_contact": True}]],
                "resize_keyboard": True, "one_time_keyboard": True}

    def _k(self, key: str) -> str:
        """A text's key on this door: without a button, the words that do not mention one."""
        from .texts import T
        return key if self.BUTTONS or f"{key}.plain" not in T else f"{key}.plain"

    def _job_of(self, chat: BotChat) -> List[Any]:
        job = Job.objects.filter(id=chat.job_id).first() if chat.job_id else None
        return [job] if job is not None else []

    def _detail(self, chat: BotChat, text: str, step: str, needs: str, again_key: str, bad_key: str,
                button: bool = False) -> None:
        """A message at the name or phone step that is not the name or phone: "на русском" switches (the phone button
        comes again in that language), "повторите" repeats, anything else is answered by the talking model and the step
        asked again; without it, the fixed "please write it so"."""
        lang = chat.language
        want = understand.wants_language(text)
        again = understand.wants_repeat(text)
        reading = None
        if not (want or again):
            jobs = self._job_of(chat)
            reading = self._think(self._step(lang, step, needs, after=say(again_key, lang), jobs=jobs,
                                             job_title=jobs[0].title if jobs else ""), text, self._names(chat))
            self._for_hr(chat, reading)
        want = self._wanted(text, reading)
        if not want and not again and self._list_asked(chat, chat.telegram_user_id, text, reading):
            lead = reading.reply if reading is not None and reading.reply else say("list.soon", lang)
            self.send(chat.chat_id, dialog.reask(lead, say(again_key, lang), self._lines(), lang=lang, nudges=False),
                      self._phone_button(lang) if button else None)
            return
        if want and want != lang:
            self._switch(chat, want)
            self.send(chat.chat_id, dialog.join(self._in(want, reading, "lang.ok"), say(again_key, want)),
                      self._phone_button(want) if button else None)
        elif want or again or (reading is not None and reading.intent == "repeat"):
            self.send(chat.chat_id, dialog.join(reading.reply if reading is not None else "", say(again_key, lang)))
        elif reading is not None and reading.reply:
            self.send(chat.chat_id, reading.reply if reading.intent == "wait"
                      else dialog.join(reading.reply, say("stop.hint", lang)) if reading.intent == "stop"
                      else dialog.reask(reading.reply, say(again_key, lang), self._lines(), lang=lang, nudges=False))
        elif reading is not None and reading.intent == "question":
            self.send(chat.chat_id, dialog.join(self._unknown(text, lang), say(again_key, lang)))
        else:
            self.send(chat.chat_id, say(bad_key, lang))

    def _name(self, chat: BotChat, msg: Dict[str, Any]) -> None:
        """The name, read by code only (understand.name: "Меня зовут …", "Ismim …"): it never reaches the model. What
        else the message says is answered (with the name taken out); a message that gives no name — a question, "на
        русском" — is answered and the name asked again."""
        text = clean(msg.get("text") or "", 200)
        who, rest = understand.name(text)
        # typed all lower case ("тимур расулов", e2e 18.11): each such word capitalised for HR's card; "McDonald" kept
        who = " ".join(w[:1].upper() + w[1:] if w.islower() else w for w in who.split())
        if who and 2 <= len(who) <= 80 and NAME.match(who):
            lead = ""
            if rest and not understand.bare(rest):
                jobs = self._job_of(chat)
                reading = self._think(self._step(chat.language, "name", "their name (just given)",
                                                 jobs=jobs, job_title=jobs[0].title if jobs else ""),
                                      rest, [*who.split(), *self._names(chat)])
                self._for_hr(chat, reading)
                lead = reading.reply if reading is not None else ""
            chat.data, chat.state = self._sticky(chat, name=who), "ASK_PHONE"
            chat.save(update_fields=["data", "state", "updated_at"])
            self.send(chat.chat_id, dialog.join(lead, say(self._k("ask.phone"), chat.language)),
                      self._phone_button(chat.language))
            return
        if not text:
            self.send(chat.chat_id, say("bad.name", chat.language))
            return
        self._detail(chat, text, "name", "their first and last name", "ask.name", "bad.name")

    def _phone(self, chat: BotChat, msg: Dict[str, Any], user: Dict[str, Any]) -> None:
        """The phone: the contact button (their own number only), typed, or inside a sentence ("мой номер …"), read by
        code only. Anything else is answered and the phone asked again (with the button)."""
        contact = msg.get("contact")
        rest = ""
        if isinstance(contact, dict):
            if contact.get("user_id") != chat.telegram_user_id:
                self.send(chat.chat_id, say("own.phone", chat.language))
                return
            raw = str(contact.get("phone_number") or "")
        else:
            text = clean(msg.get("text") or "", 300)
            raw = text[:40]
            if not PHONE.match(raw):
                found = PHONE_IN.search(text)
                if found is None or not 9 <= len(re.sub(r"\D", "", found.group(0))) <= 15:
                    if text:
                        self._detail(chat, text, "phone", "their phone number (the button below, or typed)",
                                     self._k("ask.phone.again"), "bad.phone", button=True)
                    else:
                        self.send(chat.chat_id, say("bad.phone", chat.language))
                    return
                raw = found.group(0)
                rest = " ".join((text[:found.start()] + " " + text[found.end():]).split())
        digits = re.sub(r"\D", "", raw)
        if isinstance(contact, dict):                       # Telegram's own contact: their real number, any country
            phone = ("+" + digits) if 9 < len(digits) <= 15 else uz_phone(digits)
        else:
            phone = uz_phone(digits)
        if not phone:
            self.send(chat.chat_id, say("bad.phone", chat.language))
            return
        lead = ""
        if len(re.sub(r"[\W\d_]", "", rest)) >= 8:              # a sentence around the number: answered too
            jobs = self._job_of(chat)
            reading = self._think(self._step(chat.language, "phone", "their phone number (just given)", jobs=jobs,
                                             job_title=jobs[0].title if jobs else ""), rest, self._names(chat))
            self._for_hr(chat, reading)
            lead = reading.reply if reading is not None else ""
        self._start_interview(chat, phone, str(user.get("username") or "")[:64], lead)

    def _start_interview(self, chat: BotChat, phone: str, username: str, lead: str = "") -> None:
        session = self._open_application(chat, phone, username)
        if session is None:
            self._jobs(chat, dialog.join(lead, say("jobs.closed", chat.language)))
            return
        first = session.candidate.first_name
        self.send(chat.chat_id, dialog.join(lead, say("interview.start", chat.language, name=first,
                                                      count=how_many(len(session.questions), chat.language),
                                                      minutes=minutes(len(session.questions), chat.language))),
                  {"remove_keyboard": True})
        if (chat.data or {}).get("want_list"):                # asked for every question at once, before: one list
            self._send_list(chat, session)
            return
        self._ask(chat, session)

    def _questions_for(self, chat: BotChat, job: Job) -> tuple:
        """(the interview's questions for this vacancy, the materials read): drafted once and kept on the chat
        (`data.qs`), so the model-led conversation knows the first topic before the interview begins (led.py)."""
        found = self._materials_for(job)
        kept = (chat.data or {}).get("qs") if isinstance(chat.data, dict) else None
        if isinstance(kept, dict) and kept.get("job") == job.id and kept.get("q"):
            return [interview.Question(**{k: q.get(k) for k in ("uz", "ru", "criterion", "weight")})
                    for q in kept["q"]], found
        if self.model is not None:
            self._busy()                                         # the model may draft the questions: a few seconds
        return self._without_known(interview.build_questions(job.title, job.description, found, self.model,
                                                             always=interview.always_on()), job), found

    @staticmethod
    def _materials_for(job: Optional[Job]) -> List[Any]:
        """The recruiter's materials for a vacancy, without a script or requirements written for another kind of work:
        the company's «Suhbat skripti» and «Sotuvchiga talablar» are the sellers' (Jasur 28.11: «IT texnik yordam» got
        «Qaysi doʻkon yaqin?» and was graded against a seller's requirements). A file naming no kind of work stays."""
        found = materials.for_agent(materials.AGENT, job.title if job is not None else "")
        if job is None:
            return found
        mine = vacancies._families(job.title)
        kept = []
        for m in found:
            theirs = vacancies._families(f"{m.title}\n{m.text[:3000]}")
            if m.kind in ("script", "requirements", "skills") and theirs and not (theirs & mine):
                continue
            kept.append(m)
        return kept

    PLACE_ASK = re.compile(r"(?i)(do[ʻ'’`]?kon|filial|qaysi\s+(?:joy|manzil|tuman)|qaysi\s+biri\s+yaqin|"
                           r"магазин|филиал|какой\s+(?:район|адрес)|ближе|дўкон|филиал)")

    @staticmethod
    def _place_of(job: Job) -> str:
        """Where the vacancy is: the office's place, else the part of its title after «—» («Sotuvchi — Sergeli»)."""
        place = vacancies.profile(job).place
        if place:
            return place
        tail = re.split(r"\s[—–-]\s|\(", str(job.title or ""), maxsplit=1)
        return tail[1].strip(" )") if len(tail) > 1 else ""

    def _without_known(self, questions: List[Any], job: Job) -> List[Any]:
        """The interview without what choosing the vacancy answered already: «which shop is near?» when the vacancy is
        one shop («Sotuvchi — Sergeli», picked as «сергели»: Jasur 28.11 was asked «qaysi doʻkon yaqin?» right after).
        A question that is only that goes; one that asks it with something else keeps the rest."""
        if not self._place_of(job):
            return questions
        out = []
        for q in questions:
            parts = {}
            for lang in ("uz", "ru"):
                said = [x for x in re.split(r"(?<=[?.!])\s+", str(getattr(q, lang) or "")) if x.strip()]
                parts[lang] = " ".join(x for x in said if not self.PLACE_ASK.search(x))
            if not parts["uz"] and not parts["ru"]:
                continue
            out.append(interview.Question(parts["uz"] or parts["ru"], parts["ru"] or parts["uz"], q.criterion, q.weight))
        return out if len(out) >= 1 else questions

    def _open_application(self, chat: BotChat, phone: str, username: str) -> Optional[InterviewSession]:
        """The application made (the reserve card filled, else a new card) and its interview opened, with nothing sent;
        None when the vacancy closed meanwhile."""
        job = Job.objects.filter(id=chat.job_id, status=JobStatus.ACTIVE).first()
        if job is None:
            return None
        questions, found = self._questions_for(chat, job)
        name = str((chat.data or {}).get("name") or "").split()
        first, last = (name[0] if name else "Nomzod"), " ".join(name[1:])
        from ..services import tint_for, today
        with transaction.atomic():
            cand = self._reserve_of(chat)
            if cand is not None:                                 # the company wrote to them first: their own card
                cand.job, cand.stage, cand.first_name, cand.last_name = job, records.applied_stage(), first[:80], last[:80]
                cand.phone, cand.applied_at = phone, today()
                cand.save(update_fields=["job", "stage", "first_name", "last_name", "phone", "applied_at", "updated_at"])
                from ..models import CandidateTag
                CandidateTag.objects.filter(candidate=cand, tag=records.reserve_tag()).delete()
                CandidateCard.objects.filter(candidate=cand).update(
                    language=chat.language, telegram_user_id=chat.telegram_user_id, consent_at=chat.consent_at,
                    retain_until=None, updated_at=records.now())     # on a vacancy: kept like any applicant
                records.created(cand, f"{self.CHANNEL}: {job.title[:60]}")
            else:
                cand = Candidate.objects.create(job=job, stage=records.applied_stage(), first_name=first[:80],
                                                last_name=last[:80], phone=phone, applied_at=today(),
                                                source=records.source_tag(self.SOURCE), avatar_tint=tint_for(first + last))
                CandidateCard.objects.create(candidate=cand, origin=self.NEW_ORIGIN, language=chat.language,
                                             telegram_user_id=chat.telegram_user_id, telegram_username=username,
                                             consent_at=chat.consent_at)
                records.created(cand, self.CHANNEL)
            session = InterviewSession.objects.create(
                candidate=cand, job=job, language=chat.language, questions=[q.as_dict() for q in questions],
                materials=", ".join(m.title for m in found if m.kind in ("script", "requirements", "skills"))[:400],
                started_at=records.now())
            chat.candidate, chat.state, chat.data = cand, "INTERVIEW", self._sticky(chat)   # name, phone: on the card
            chat.save(update_fields=["candidate", "state", "data", "updated_at"])
            records.event("bot.applied", candidate=cand, detail=f"job {job.id}")
        return session

    def _reserve_of(self, chat: BotChat) -> Optional[Candidate]:
        """A card of this person's to fill instead of a new one (the outbound recruiter: the reserve card the company
        wrote from). The bot has none: every application is a new card."""
        return None

    @staticmethod
    def _question(session: InterviewSession, lang: str) -> str:
        q = session.questions[session.position]
        return (q.get("ru") if lang == "ru" else q.get("uz")) or q.get("uz") or q.get("ru") or ""

    EXPERIENCE_TOPIC = re.compile(r"(?i)(ishla(?:gan|ganmisiz|di)|tajriba|sotuv\w*da|ишла(?:ган|ди)|тажриба|опыт|"
                                  r"работал|продава\w*\s+раньше)")

    def _skip_known(self, chat: BotChat, session: InterviewSession, answered: Dict[int, str],
                    said_now: str = "", exclude: str = "") -> InterviewSession:
        """The interview's topics the chat answered before it started: what the model marked (`answered`), and a «no
        experience» they said (ovoz's «ishlamaganman», «опыта нет») for a topic about work experience. The first ones
        are saved as answered (graded later, like any answer left without a grade) and the interview moves past them;
        later ones wait in `early`, saved when their turn comes. Returns the session as it is now."""
        from . import ovoz
        now = self._now()                           # the turns before the yes live only here (never kept in the chat)
        turns = list(dialog.of_chat(chat.data)) + list(now.talk if now is not None and now.chat_id == chat.chat_id
                                                        else [])
        theirs = [str(t.get("text") or "") for t in turns if t.get("by") == dialog.PERSON]
        theirs += [str(x) for x in ((chat.data or {}).get("before_yes") or []) if isinstance(chat.data, dict)]
        theirs += [said_now] if said_now else []
        if exclude:                                 # the message being answered now is that topic's answer, not history
            theirs = [t for t in theirs if clean(t, 2000) != clean(exclude, 2000) and exclude not in t]
        no_exp = next((t for t in theirs if "no_exp" in ovoz.situations(t)), "")
        texts = self._topic_texts(session, session.language or chat.language)
        known = {i: a for i, a in (answered or {}).items() if 0 <= i < len(texts)}
        if no_exp:
            for i, t in enumerate(texts):
                if i not in known and self.EXPERIENCE_TOPIC.search(t):
                    known[i] = clean(no_exp, 500)
        if not known:
            return session
        st = self._topics(chat, session)
        with transaction.atomic():
            locked = InterviewSession.objects.select_for_update().get(id=session.id)
            for i, words in sorted(known.items()):
                if i < locked.position:
                    continue
                if i == locked.position:
                    q = locked.questions[i]
                    question = (q.get("ru") if locked.language == "ru" else q.get("uz")) or q.get("uz") or ""
                    self._save_answer(locked, question, q, words, "TEXT", interview.Grade(None, "", False),
                                      interview.MAX_POINTS)
                    locked.position += 1
                else:
                    st["early"].setdefault(str(i), {"text": words, "points": None, "why": "", "via": "TEXT"})
            while locked.position < len(locked.questions) and str(locked.position) in st["early"]:
                early = st["early"].pop(str(locked.position))
                q = locked.questions[locked.position]
                question = (q.get("ru") if locked.language == "ru" else q.get("uz")) or q.get("uz") or ""
                self._save_answer(locked, question, q, str(early.get("text") or ""), str(early.get("via") or "TEXT"),
                                  interview.Grade(None, "", False), interview.MAX_POINTS)
                locked.position += 1
            if locked.position >= len(locked.questions):
                locked.status, locked.finished_at = "DONE", records.now()
            locked.save(update_fields=["position", "status", "finished_at"])
        self._keep_topics(chat, st)
        records.event("bot.topics_from_chat", candidate=locked.candidate, detail=f"{len(known)} topic(s)")
        return InterviewSession.objects.select_related("job", "candidate").get(id=locked.id)

    def _asked(self, session: InterviewSession, lang: str) -> str:
        """The current question as the bot first says it: no "1/5"; the last one said to be the last."""
        text = self._question(session, lang)
        text = text[:1].lower() + text[1:] if LOWER_QUESTIONS and text[:2].isalpha() and not text[:2].isupper() else text
        if len(session.questions) > 1 and session.position == len(session.questions) - 1:
            text = say("question.last", lang, text=text)
        return text

    def _ask(self, chat: BotChat, session: InterviewSession, lead: str = "") -> None:
        """A question asked for the first time (or on request, word for word): after an answer, a short "got it" in
        front (`lead`: texts.ack, or the talking model's reply to what they wrote)."""
        self.send(chat.chat_id, dialog.join(lead, self._asked(session, chat.language)))

    def _lines(self) -> List[str]:
        """What the bot wrote in this chat so far (the kept dialog, then this update's own messages)."""
        now = self._now()
        return dialog.bot_lines(now.talk, now.sent) if now is not None else []

    def _reask(self, chat: BotChat, session: InterviewSession, lead: str, switched: bool = False) -> None:
        """The SAME question, when the person wrote something else: the model's own message is the whole reply when it
        asks again in its words; the question itself is pasted only when the bot has not written it yet (a language
        switch: in the new language, unless just shown); otherwise a short varied nudge, never the question again."""
        lang = chat.language
        self.send(chat.chat_id, dialog.reask(lead, self._asked(session, lang), self._lines(),
                                             key=self._question(session, lang), lang=lang, switched=switched))

    # ------------------------------------------------------------------ the interview as a conversation
    # The code keeps the topics (the session's questions), which are done, how deep each went and the points; the
    # talking model says what the person meant, which topics a message answered (points 0..10 with a reason), whether
    # a follow-up is worth it, and words it. A follow-up is allowed by code only (dialog.MAX_DEEP on a topic,
    # dialog.MAX_DEEP_ALL in all); a topic a message answered ahead of time is kept (`early`) and saved when its turn
    # comes, never asked. State: chat.data["topic"] (sticky), for this session only.

    @staticmethod
    def _topics(chat: BotChat, session: InterviewSession) -> Dict[str, Any]:
        st = (chat.data or {}).get("topic") if isinstance(chat.data, dict) else None
        if not isinstance(st, dict) or st.get("session") != session.id:
            st = {"session": session.id}
        for key in ("deep", "parts", "early", "score", "again"):
            st[key] = dict(st.get(key) or {})
        st["all"] = int(st.get("all") or 0)
        st["follow"] = bool(st.get("follow"))
        return st

    @staticmethod
    def _keep_topics(chat: BotChat, st: Dict[str, Any]) -> None:
        chat.data = {**(chat.data if isinstance(chat.data, dict) else {}), "topic": st}
        chat.save(update_fields=["data", "updated_at"])

    def _topic_texts(self, session: InterviewSession, lang: str) -> List[str]:
        return [(q.get("ru") if lang == "ru" else q.get("uz")) or q.get("uz") or q.get("ru") or ""
                for q in session.questions]

    def _send_list(self, chat: BotChat, session: InterviewSession, lead: str = "") -> None:
        """Every open topic at once, as one list (the person asked for it): answered in one message or one by one."""
        lang = chat.language
        st = self._topics(chat, session)
        texts = self._topic_texts(session, lang)
        open_ = [i for i in range(session.position, len(texts)) if str(i) not in st["early"]]
        body = "\n".join(f"{n}. {texts[i]}" for n, i in enumerate(open_, 1))
        st["listed"], st["follow"] = True, False
        data = {**(chat.data if isinstance(chat.data, dict) else {}), "topic": st}
        data.pop("want_list", None)
        chat.data = data
        chat.save(update_fields=["data", "updated_at"])
        intro = dialog.join(lead, say("list.intro", lang))
        self._local.listing = True                          # they asked for every question at once: a list it is
        try:
            self.send(chat.chat_id, f"{intro}\n{body}\n\n{say('list.outro', lang)}")
        finally:
            self._local.listing = False

    def _answer(self, chat: BotChat, msg: Dict[str, Any]) -> None:
        """A message during the interview, read as a conversation (see above). A question about the job or the pay,
        "повторите", "на русском", "wait", "who writes" is answered and the SAME topic goes on (nothing saved); "all
        the questions at once" sends them as a list. Without the talking model (or when it fails) every message is
        the answer to the topic now, graded by the grader, as before."""
        session = (InterviewSession.objects.filter(candidate_id=chat.candidate_id, status="ACTIVE")
                   .select_related("job", "candidate").first())
        if session is None:
            chat.state = "DONE"
            chat.save(update_fields=["state", "updated_at"])
            self.send(chat.chat_id, self._waiting(chat.language))
            return
        via, text = ("VOICE" if msg.get("voiced") else "TEXT"), str(msg.get("text") or "")
        if msg.get("voiced"):                                  # heard already (a voice message on the company account)
            now = self._now()
            if now is not None:
                now.said = clean(f"[voice] {text}", dialog.TURN_CHARS)
        sound = msg.get("voice") or msg.get("audio") or msg.get("video_note")
        if isinstance(sound, dict):
            seconds = float(sound.get("duration") or 0)
            if seconds > MAX_VOICE_SECONDS or int(sound.get("file_size") or 0) > MAX_VOICE_BYTES:
                self.send(chat.chat_id, say("voice.long", chat.language, s=MAX_VOICE_SECONDS))
                return
            text = self._transcribe(sound, seconds)
            if not text:
                self.send(chat.chat_id, say("voice.off", chat.language))
                return
            via = "VOICE"
            now = self._now()
            if now is not None:
                now.said = clean(f"[voice] {text}", dialog.TURN_CHARS)
        answer = clean(text, 2000)
        if not answer or answer.startswith("/"):
            self.send(chat.chat_id, say("text.only", chat.language))
            return
        lang = chat.language
        # a topic they answered earlier in the chat («oldin hech qayerda ishlamaganman») is never asked (21.11 19:31)
        session = self._skip_known(chat, session, {}, "", exclude=answer)
        if session.status != "ACTIVE":
            self._finish(chat, session)
            return
        st = self._topics(chat, session)
        i = session.position
        want = understand.wants_language(answer)
        again = understand.wants_repeat(answer)
        reading = None
        if not understand.bare(answer):                         # "на русском", "tushunmadim" too: said in its words
            in_lang = want or lang
            done = [*range(i), *(int(k) for k in st["early"])]
            reading = self._think(dialog.Step(
                lang=in_lang, step="interview", needs="an answer on the topic now (a short or partial answer counts)" +
                ("; they asked to talk in this language" if want and want != lang else "") +
                ("; they did not understand the question: explain it more simply, with an example" if again else ""),
                after=self._question(session, in_lang), question=self._question(session, in_lang), position=i,
                total=len(session.questions), jobs=[session.job] if session.job else [],
                job_title=session.job.title if session.job else "", facts=self._facts() + self._known(session),
                topics=self._topic_texts(session, in_lang), done=done,
                deep_left=min(dialog.MAX_DEEP - int(st["deep"].get(str(i)) or 0), dialog.MAX_DEEP_ALL - st["all"]),
                follow=st["follow"], voiced=via == "VOICE"), answer, self._names(chat))
            self._for_hr(chat, reading)
        if reading is None and self._asks_back(answer):
            # no model to read it, and it is a short question back («bu ozi nima kompaniya», «yozdimu raqamimni»):
            # answered by code and the same topic goes on — never saved as the answer
            self._reask(chat, session, self._unknown(answer, lang, chat))
            return
        want = self._wanted(answer, reading)
        if want:
            switched = want != lang
            if switched:
                self._switch(chat, want, session)
            lead = self._in(want, reading, "lang.ok")
            if reading is not None and reading.reply and lead == reading.reply:
                self._reask(chat, session, lead, switched=True)
            else:
                self._ask(chat, session, lead=lead)             # the fixed "OK, in Russian" + the question in it
            return
        if understand.wants_list(answer) or (reading is not None and reading.intent == "list"):
            lead = reading.ack if reading is not None else ""
            self._send_list(chat, session, lead)
            return
        if again or (reading is not None and reading.intent == "repeat"):
            if reading is not None and reading.reply:
                self._reask(chat, session, reading.reply)       # explained in other words: not the original after it
            else:
                self._ask(chat, session, lead=say("repeat", lang))     # asked to repeat it: word for word
            return
        moved, off = False, False
        if reading is not None and reading.intent in dialog.NOT_AN_ANSWER and reading.intent not in (
                "wait", "stop") and self._asked_enough(st, str(i), reading.intent, answer):
            # the same question never twice (the audit 26.11: «зарплатные ожидания 10 млн» to the Figma question, «а
            # удалёнка возможна?» to a follow-up — each time the same question again, 7 replies and no end): what
            # they said is answered, the topic closes with what it has, the next one goes
            off = reading.intent == "question"
            lead = dialog.without_question(reading.reply) or (self._unknown(answer, lang, chat) if off else "") or \
                reading.ack
            reading = dataclasses.replace(reading, intent="answer", follow_up=False, asks=None, ack=lead, reply=lead)
            moved = True
        if reading is not None and reading.intent in dialog.NOT_AN_ANSWER:
            if reading.intent == "wait":
                self.send(chat.chat_id, reading.reply or say("later", lang))
            elif reading.intent == "stop":
                self.send(chat.chat_id, dialog.join(reading.reply, say("stop.hint", lang)))
            else:
                st["again"][str(i)] = int(st["again"].get(str(i)) or 0) + 1
                self._keep_topics(chat, st)
                self._reask(chat, session, reading.reply or (self._unknown(answer, lang, chat)
                                                              if reading.intent == "question"
                                                              else ""))
            return
        key = str(i)
        earlier = list(st["parts"].get(key) or [])
        # a question back is no answer: a topic closed on it keeps what they said on it before (a follow-up dodged)
        parts = earlier if moved and off and earlier else [*earlier, answer]
        mine = next((c for c in (reading.covers if reading is not None else []) if c["topic"] == i), None)
        if mine is not None and mine["points"] is not None:
            st["score"][key] = mine
        for c in (reading.covers if reading is not None else []):        # told ahead of time: kept for its turn
            if c["topic"] > i and str(c["topic"]) not in st["early"]:
                st["early"][str(c["topic"])] = {"text": answer, "points": c["points"], "why": c["why"], "via": via}
        deep = int(st["deep"].get(key) or 0)
        if (reading is not None and reading.follow_up and not reading.injection and dialog.asks(reading.reply)
                and deep < dialog.MAX_DEEP and st["all"] < dialog.MAX_DEEP_ALL):
            st["deep"][key], st["all"], st["parts"][key], st["follow"] = deep + 1, st["all"] + 1, parts, True
            self._keep_topics(chat, st)
            self.send(chat.chat_id, reading.reply)              # the follow-up: the same topic goes deeper
            return
        whole = "\n".join(parts)
        q = session.questions[i]
        question = (q.get("ru") if session.language == "ru" else q.get("uz")) or q.get("uz") or ""
        names = (session.candidate.first_name, session.candidate.last_name)
        if reading is not None and reading.injection:
            g, top = interview.Grade(0, interview.STEERED, True), interview.MAX_POINTS
        elif st["score"].get(key) is not None:
            got = st["score"][key]
            g, top = interview.Grade(int(got["points"]), without_names(str(got.get("why") or ""), *names), False), \
                dialog.POINTS_MAX
        else:
            if self.model is not None:
                self._busy()                                    # the grade: a model call
            g, top = self._grade(session, question, str(q.get("criterion") or ""), whole), interview.MAX_POINTS
        with transaction.atomic():
            locked = InterviewSession.objects.select_for_update().get(id=session.id)
            if locked.status != "ACTIVE" or locked.position != session.position:
                return                                          # answered meanwhile
            self._save_answer(locked, question, q, whole, via, g, top)
            locked.position += 1
            while locked.position < len(locked.questions) and str(locked.position) in st["early"]:
                early = st["early"].pop(str(locked.position))   # answered ahead of time: saved, never asked
                eq = locked.questions[locked.position]
                equestion = (eq.get("ru") if locked.language == "ru" else eq.get("uz")) or eq.get("uz") or ""
                points = early.get("points")
                eg = (interview.Grade(int(points), without_names(str(early.get("why") or ""), *names), False)
                      if points is not None else interview.Grade(None, "", False))
                self._save_answer(locked, equestion, eq, str(early.get("text") or ""), str(early.get("via") or via),
                                  eg, dialog.POINTS_MAX if points is not None else interview.MAX_POINTS)
                locked.position += 1
            finished = locked.position >= len(locked.questions)
            if finished:
                locked.status, locked.finished_at = "DONE", records.now()
            locked.save(update_fields=["position", "status", "finished_at"])
        for table in ("deep", "parts", "score", "again"):
            st[table].pop(key, None)
        st["follow"] = False
        self._keep_topics(chat, st)
        reply = reading.reply if reading is not None else ""
        react = (reading.ack if reading is not None else "") or ("" if dialog.asks(reply) else reply)
        if finished:                                            # their whole reply when it asks nothing more
            self._finish(chat, locked, lead=reply if reply and not dialog.asks(reply) else react)
            return
        if reply and dialog.asks(reply) and reading.asks == locked.position and not reading.follow_up:
            self.send(chat.chat_id, reply)                      # the model asked the next topic in its own words
            return
        last = locked.position == len(locked.questions) - 1
        self._ask(chat, locked, lead=react or ack(chat.language, locked.position - 1, last=last))

    def _known(self, session: InterviewSession) -> List[str]:
        """What the chat settled already, for the model: never asked again (Jasur 28.11: «qaysi doʻkon?» after
        «сергели»)."""
        if session.job is None:
            return []
        place = self._place_of(session.job)
        return [f"Known already, never ask it again: they applied to «{clean(session.job.title, 80)}»"
                + (f" at {clean(place, 60)} (the place, the shop, the branch are answered)" if place else "")
                + "; their name and phone are on the card."]

    def _told_before(self, chat: BotChat, session: InterviewSession, text: str, rest: str) -> Dict[int, str]:
        """The interview's topics their messages before it answered, when the model could not see the topics yet
        (everything in the first message: «меня зовут …, 2 года в Figma, работала в …, мой номер …» — the audit
        26.11): read once now, so that topic is never asked. {0-based topic: their words}."""
        now = self._now()
        theirs = [str(t.get("text") or "") for t in (now.talk if now is not None else []) if t.get("by") == dialog.PERSON]
        theirs += [str(x) for x in ((chat.data or {}).get("before_yes") or []) if isinstance(chat.data, dict)]
        words = "\n".join(dict.fromkeys([*[x for x in theirs if x.strip() and x != text and not x.startswith("/")],
                                          rest or text])).strip()
        if len(re.findall(r"\w+", words)) < 6:
            return {}
        lang = session.language or chat.language
        texts = self._topic_texts(session, lang)
        reading = self._think(dialog.Step(
            lang=lang, step="interview", needs="which interview topics these messages already answer (covers)",
            question=texts[0] if texts else "", position=0, total=len(texts), jobs=[session.job] if session.job else [],
            job_title=session.job.title if session.job else "", facts=self._facts(), topics=texts, done=[],
            deep_left=0), words, self._names(chat))
        if reading is None or reading.injection:
            return {}
        return {c["topic"]: clean(words, 500) for c in reading.covers if 0 <= c["topic"] < len(texts)}

    @staticmethod
    def _asked_enough(st: Dict[str, Any], key: str, intent: str, said: str = "") -> bool:
        """Whether the topic now may not be asked again after a message that is no answer to it: they told something
        else instead («зарплатные ожидания 10 млн»: intent "other", a few words, not a greeting or thanks — those
        are no answer and the topic waits), a question back on a pending follow-up (asked twice already), or a
        question back after the topic was asked again once already. «Who writes?», «repeat», a language: never."""
        if intent not in ("question", "other"):
            return False                                # asked for the question itself, or who writes: it goes on
        if intent == "other":
            told = len(re.findall(r"\w+", str(said or ""))) >= 3 and not understand.greeting(said) and \
                not understand.bare(said)
            return told
        if st.get("follow"):
            return True
        return int((st.get("again") or {}).get(key) or 0) >= 1

    @staticmethod
    def _save_answer(session: InterviewSession, question: str, q: Dict[str, Any], answer: str, via: str,
                     g: interview.Grade, top: int) -> None:
        InterviewAnswer.objects.create(session=session, position=session.position, question=question, answer=answer,
                                       criterion=str(q.get("criterion") or "")[:200], weight=int(q.get("weight") or 1),
                                       via=via, points=g.points, max_points=top, rationale=g.why, flagged=g.flagged,
                                       graded_at=records.now() if g.points is not None else None)
        live.emit("graded", candidate=session.candidate_id, q=session.position + 1, of=len(session.questions or []))


    def _transcribe(self, sound: Dict[str, Any], seconds: float) -> str:
        if self.hear is None or not sound.get("file_id"):
            return ""
        self._busy()                                            # hearing a voice message takes a few seconds
        fd, path = tempfile.mkstemp(suffix=".ogg")
        try:
            info = self.transport.call("getFile", file_id=sound["file_id"]) or {}
            if int(info.get("file_size") or 0) > MAX_VOICE_BYTES:
                return ""
            data = self.transport.fetch_file(str(info.get("file_path") or ""))
            if len(data) > MAX_VOICE_BYTES:
                return ""
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            return clean(self.hear(path, seconds) or "", 2000)
        except Exception:  # noqa: BLE001 — "please type it" instead
            return ""
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _can_grade(self) -> bool:
        """Whether a grade can be asked now (a model, and budget left today): a call that cannot be made is no try."""
        if self.model is None:
            return False
        left = getattr(self.model, "budget_left", None)
        try:
            return left is None or left() > 0
        except Exception:  # noqa: BLE001
            return False

    def _grade(self, session: InterviewSession, question: str, criterion: str, answer: str) -> interview.Grade:
        live.emit("grading", candidate=session.candidate_id)
        job_title = session.job.title if session.job else ""
        found = self._materials_for(session.job)
        # the vacancy's own requirements first (a cashier's work is no IT experience: Jasur 28.11), then the files'
        requirements = "\n\n".join(x for x in (
            interview.requirements_of(session.job.description) if session.job is not None else "",
            materials.text_of(found, "requirements", 1000), materials.text_of(found, "skills", 600)) if x)[:2500]
        return interview.grade(self.model, job_title=job_title, requirements=requirements, question=question,
                               criterion=criterion, answer=answer, lang=session.language,
                               names=(session.candidate.first_name, session.candidate.last_name))

    @staticmethod
    def _score(session: InterviewSession) -> tuple:
        """The card's total and rating from every answer (None until every answer is graded: never a partial total),
        kept on the card with the AI evaluation. Returns (score, ungraded, answers)."""
        rows = list(session.answers.values("points", "weight", "max_points"))
        score = interview.total(rows)
        rate = interview.rating(score)
        cand = session.candidate
        CandidateCard.objects.filter(candidate=cand).update(score=score, updated_at=records.now())
        if rate is not None:
            CandidateEvaluation.objects.create(
                candidate=cand, rating=rate, at=records.now(),
                note=f"AI baholash (avtomatik): {score}/100 — faqat maslahat, qarorni HR qabul qiladi.")
            records.activity(cand, ActivityKind.EVALUATED, f"AI: {rate}")
        return score, sum(1 for r in rows if r["points"] is None), len(rows)

    def _finish(self, chat: BotChat, session: InterviewSession, lead: str = "") -> None:
        """The conversation's end: the closing words said once («Rahmat! Tez orada siz bilan bogʻlanamiz.», the owner,
        2026-11-27; the model's own thanks or goodbye is left out so they are never said twice), and HR told in the HR
        bot with the summary and «Suhbatga taklif qilish» (taklif.queue: the hr-desk package's minute job sends it)."""
        from . import taklif
        cand = session.candidate
        with transaction.atomic():
            score, ungraded, n = self._score(session)
            chat.state = "DONE"
            chat.save(update_fields=["state", "updated_at"])
            records.event("bot.interview_done", candidate=cand,
                          detail=f"score {score}" + (f"; {ungraded} of {n} answers not graded" if ungraded else ""))
            taklif.queue(cand)
            from . import tajriba               # the places checked against HR's competitors, by code (04.12)
            facts = tajriba.of(cand)
            if facts.checked:
                records.event("bot.competitors", candidate=cand, detail=", ".join(facts.competitors) or "none")
            live.emit("done", candidate=cand.id)
            ask_place = self._asks_place(chat)
        if ask_place:                   # where they live and office or online (joy.py), then the closing words
            self.send(chat.chat_id, dialog.join(self._no_goodbye(lead), say("place.ask", chat.language)))
            return
        self.send(chat.chat_id, dialog.join(self._no_goodbye(lead), say("done", chat.language)))

    def _asks_place(self, chat: BotChat) -> bool:
        """Whether to ask where they live before the closing words: the company has branches on the map and the card
        does not know it yet; marked on the chat (`data.place`)."""
        from . import joy
        card = CandidateCard.objects.filter(candidate_id=chat.candidate_id).first() if chat.candidate_id else None
        if card is None or card.home_area or card.prefers or not joy.asks():
            return False
        chat.data = {**(chat.data if isinstance(chat.data, dict) else {}), "place": "ask"}
        chat.save(update_fields=["data", "updated_at"])
        return True

    def _place(self, chat: BotChat, said: str) -> bool:
        """The answer to «where do you live, office or online?» (and to the online offer for someone far away), read by
        code; then the closing words, said once. False when no such question is open."""
        from . import joy
        data = dict(chat.data if isinstance(chat.data, dict) else {})
        step = data.get("place")
        if step not in ("ask", "format") or not said:
            return False
        lang = chat.language
        card = CandidateCard.objects.filter(candidate_id=chat.candidate_id).first()
        if card is None:
            return False
        if step == "ask":
            home, pref, far, name = joy.read(said)
            joy.keep(card, home, pref)
            records.event("bot.place", candidate=card.candidate, detail=f"far {far}; prefers {pref or '-'}")
            if far and pref != "ONLINE":
                data["place"] = "format"
                chat.data = data
                chat.save(update_fields=["data", "updated_at"])
                from . import taklif
                via = taklif.meet_name()           # the company's own link (Zoom…) or a Google Meet room
                self.send(chat.chat_id, say("place.online", lang, area=(name or home).title(),
                                            via_uz=f", {via} orqali" if via else "", via_ru=f", в {via}" if via else ""))
                return True
        else:
            pref = joy.prefers(said)
            if not pref and understand.yes(said):
                pref = "ONLINE"
            elif not pref and understand.no(said):
                pref = "OFFICE"
            joy.keep(card, "", pref)
        data.pop("place", None)
        chat.data = data
        chat.save(update_fields=["data", "updated_at"])
        self.send(chat.chat_id, say("done", lang))
        return True

    CLOSING = re.compile(r"(?i)rahmat|ra[hҳ]mat|рахмат|раҳмат|спасиб|благодар|bog[ʻ'`’]?lan|боғлан|свяж|aloqa|"
                         r"yozamiz|ёзамиз|напиш|xayr|хайр|до свидан|всего добр|omad|удач")

    def _no_goodbye(self, lead: str) -> str:
        """The model's last reaction without its own thanks or goodbye (the program's closing words follow)."""
        kept = [s.strip() for s in dialog.SENTENCE.findall(str(lead or "")) if s.strip() and not self.CLOSING.search(s)]
        return " ".join(kept)

    def regrade(self, limit: int = REGRADE_BATCH) -> int:
        """Answers left without a grade (no model, the day's budget spent, a model error) are graded again on a later
        round, each at most MAX_GRADE_TRIES times; when the last one of a finished interview is graded, the card gets
        its score. Nothing is tried while no grade can be asked (no model, no budget): that is no try. Returns how many
        answers got a grade."""
        if not self._can_grade():
            return 0
        done = 0
        waiting = (InterviewAnswer.objects.filter(points__isnull=True, flagged=False, grade_tries__lt=MAX_GRADE_TRIES,
                                                  session__status__in=["ACTIVE", "DONE"])
                   .select_related("session__job", "session__candidate").order_by("id")[:limit])
        for a in list(waiting):
            if not self._can_grade():
                break
            g = self._grade(a.session, a.question, a.criterion, a.answer)
            with transaction.atomic():
                row = InterviewAnswer.objects.select_for_update().filter(id=a.id, points__isnull=True).first()
                if row is None:
                    continue                                # graded meanwhile
                if g.points is None:
                    row.grade_tries += 1
                    row.save(update_fields=["grade_tries"])
                    if row.grade_tries >= MAX_GRADE_TRIES:
                        records.event("bot.not_graded", candidate=a.session.candidate,
                                      detail=f"answer {row.position + 1}: no grade after {row.grade_tries} tries — HR reads it")
                    continue
                row.points, row.rationale, row.flagged, row.graded_at = g.points, g.why, g.flagged, records.now()
                row.save(update_fields=["points", "rationale", "flagged", "graded_at"])
                done += 1
                session = InterviewSession.objects.select_for_update().get(id=a.session_id)     # its status now
                if session.status == "DONE" and not session.answers.filter(points__isnull=True).exists():
                    score, _, _ = self._score(session)
                    records.event("bot.regraded", candidate=session.candidate, detail=f"score {score}")
        return done

    # ------------------------------------------------------------------ a person who went quiet mid-way
    REMIND_STATES = ("ASK_JOB", "ASK_NAME", "ASK_PHONE", "INTERVIEW")

    def remind_due(self, moment: Optional[Any] = None) -> int:
        """The recruiter keeps the conversation going (the owner, 2026-11-19): a person who went quiet in the middle
        (the bot spoke last, a step still open) gets ONE soft reminder REMIND_FIRST after the bot's last message, a
        second REMIND_SECOND after that, then nothing more; never in the quiet hours (the recruiting settings, with the
        hard night: limits.in_quiet), never while the company's clock is unknown, only from the door the chat talks
        through. A word from the person starts the count again (`_keep`). Decided under the caller's turn lock; the
        bubbles go out at a recruiter's pace on a thread of their own (`_deliver`), so nobody waits on them. Returns
        how many were sent."""
        from datetime import datetime, timedelta

        from hrapp.runtime.clock import company_tz, local

        from . import limits
        if company_tz() is None:
            return 0
        zone = company_tz()
        instant = moment or records.now()
        if instant.tzinfo is None:                              # a naive moment is the company's wall time
            instant = instant.replace(tzinfo=zone)
        s = records.settings()
        if limits.quiet_now(local(instant), s):
            return 0
        outbox: List[tuple] = []
        sent = 0
        for chat in BotChat.objects.filter(state__in=self.REMIND_STATES).order_by("updated_at")[:200]:
            data = chat.data if isinstance(chat.data, dict) else {}
            if data.get("door") != self.door():
                continue
            talk = dialog.of_chat(data)
            if not talk or talk[-1].get("by") != dialog.BOT:
                continue
            count = int(data.get("reminded") or 0)
            if count >= 2:
                continue
            try:
                last = datetime.fromisoformat(str(talk[-1].get("at") or ""))
            except ValueError:
                continue
            if last.tzinfo is None:
                last = last.replace(tzinfo=zone)
            wait = timedelta(seconds=REMIND_FIRST if count == 0 else REMIND_SECOND)
            if instant - last < wait:
                continue
            text = self._reminder(chat, count)
            if not text:
                continue
            self._local.outbox = outbox
            try:
                self.send(chat.chat_id, text)
            finally:
                self._local.outbox = None
            data = dict(data)
            data["reminded"] = count + 1
            data["talk"] = dialog.kept(talk + [{**dialog.turn(dialog.BOT, text),
                                                "at": local(instant).isoformat(timespec="seconds")}])
            BotChat.objects.filter(id=chat.id).update(data=data)
            records.event("bot.reminded", detail=f"{chat.state} {count + 1}")
            sent += 1
        if outbox:
            if human.enabled():
                threading.Thread(target=self._deliver, args=(outbox,), daemon=True, name="hr-remind").start()
            else:
                self._deliver(outbox)
        return sent

    def _reminder(self, chat: BotChat, count: int) -> str:
        """The reminder's words: the first names where they stopped (the open question, said again), the second lets
        them go gently."""
        lang = chat.language
        if count >= 1:
            return say("remind.2", lang)
        name = ""
        if chat.candidate_id:
            cand = Candidate.objects.filter(id=chat.candidate_id).only("first_name").first()
            name = str(getattr(cand, "first_name", "") or "").split(" ")[0] if cand is not None else ""
        hi = f"{name}, " if name.isalpha() and name.lower() not in ("nomzod",) else ""
        text = say("remind.1.step", lang, hi=hi)
        if chat.state == "INTERVIEW":
            session = InterviewSession.objects.filter(candidate_id=chat.candidate_id, status="ACTIVE").first()
            if session is not None and session.position < len(session.questions):
                text = say("remind.1", lang, hi=hi, q=self._question(session, lang))
        return text[:1].upper() + text[1:]

    # ------------------------------------------------------------------ /stop and the decisions
    def forget(self, uid: int, chat_id: int, username: str = "", lang: Optional[str] = None, quiet: bool = False) -> None:
        """The person withdraws: their chat state and every undecided or rejected application from this bot go (never a
        hire, whether decided here or on the pipeline board), and the company account never writes to them. Told in
        their language (the chat's; before a "yes", the one they were asked in)."""
        from ..models import StageKind
        from . import outreach
        self._pending.pop(uid, None)
        row = BotChat.objects.filter(telegram_user_id=uid).only("language").first()
        lang = row.language if row else (lang or "uz")
        with transaction.atomic():
            had = BotChat.objects.filter(telegram_user_id=uid).delete()[0]
            gone = Candidate.objects.filter(card__origin__in=self.ORIGINS, card__telegram_user_id=uid).exclude(
                card__decision=Decision.HIRED).exclude(stage__kind=StageKind.HIRED)
            n = gone.count()
            gone.delete()
            if had or n:
                records.event("bot.forgotten", detail=f"{n} application(s)")
            outreach.block(username, uid, "stop in the candidate bot")
        if not quiet:
            self.send(chat_id, say("stopped" if (had or n) else "declined", lang))

    def _note(self, uid: int, text: str) -> None:
        """A message the bot sent outside a conversation (a decision) onto the chat's dialog, when the chat is there."""
        try:
            row = BotChat.objects.filter(telegram_user_id=uid).first()
            if row is not None:
                data = dict(row.data or {}) if isinstance(row.data, dict) else {}
                data["talk"] = dialog.kept(dialog.of_chat(data) + [dialog.turn(dialog.BOT, text)])
                BotChat.objects.filter(id=row.id).update(data=data)
        except Exception:  # noqa: BLE001 — the dialog is a record, never a reason to fail a notice
            pass

    def _invite(self, card: CandidateCard) -> Optional[str]:
        """The onboarding bot's one-time link for a hired person (never made up: the staff list's invite, or None)."""
        if self.invite is None:
            return None
        try:
            link = self.invite(card.candidate)
        except Exception as exc:  # noqa: BLE001 — the hire stands; HR sends the Staff page's link by hand
            records.event("bot.invite_failed", candidate=card.candidate, detail=type(exc).__name__)
            return None
        return link if isinstance(link, str) and re.fullmatch(r"https://t\.me/[A-Za-z0-9_]{4,64}\?start=emp_[\w-]+",
                                                             link) else None

    def deliver_invites(self) -> int:
        """The interview invitations HR confirmed in the HR bot (taklif.py) whose candidate talks through this door:
        the date, time, place and host; the place on the map; how to get there; the branch's picture and video; the
        host's photo — in the candidate's language, each part once (`sent_parts`: a retry repeats nothing). A part this
        door cannot send (an account without media) is left out; the place then goes as a map link in the text."""
        from . import taklif
        done = 0
        for found in taklif.for_door(self.ORIGINS):
            with transaction.atomic():                   # one door's thread at a time (a second one skips it)
                invite = taklif.claim(found.id)
                if invite is None:
                    continue
                done += self._send_invite(invite)
        return done

    def _send_invite(self, invite: Any) -> int:
        from . import taklif
        card = invite.candidate.card
        chat_id, lang = int(card.telegram_user_id), card.language or "uz"
        sent = list(invite.sent_parts or [])
        error = ""
        for key, method, params in taklif.parts(invite, lang):
            if key in sent:
                continue
            try:
                self.transport.call(method, chat_id=chat_id, **dict(params))
            except Exception as exc:  # noqa: BLE001 — sorted below: the next beat tries again, a refusal stops it
                why = str(exc)
                if "not available" in why and key != "intro":            # this door cannot send that kind
                    if key == "place":
                        p = params
                        link = f"https://maps.google.com/?q={p['latitude']:.6f},{p['longitude']:.6f}"
                        try:
                            self.transport.call("sendMessage", chat_id=chat_id, text=link,
                                                disable_web_page_preview=False)
                        except Exception:  # noqa: BLE001
                            error = type(exc).__name__
                            break
                    sent.append(key)
                    continue
                error = f"{type(exc).__name__}: {why[:120]}"
                break
            sent.append(key)
            if method == "sendMessage":
                self._note(chat_id, str(params.get("text") or ""))
        invite.sent_parts = sent
        if not error:
            taklif.finished(invite, True)
            return 1
        invite.tries += 1
        lost = any(w in error.lower() for w in ("forbidden", "blocked", "not found", "deactivated", "refused"))
        if lost or invite.tries >= taklif.MAX_TRIES:
            taklif.finished(invite, False, error)
        else:
            invite.error = error[:200]
            invite.save(update_fields=["sent_parts", "tries", "error", "updated_at"])
        return 0

    def deliver_notices(self) -> int:
        """The decisions HR made on the web, told to the person in their language (and the onboarding link); then the
        interview invitations HR confirmed in the HR bot (deliver_invites)."""
        try:
            invited = self.deliver_invites()
        except Exception as exc:  # noqa: BLE001 — the decisions still go; the invitation is tried next round
            records.event("bot.invite_error", detail=type(exc).__name__)
            invited = 0
        try:
            letters = self._deliver_letters()
        except Exception as exc:  # noqa: BLE001 — a letter is tried next round; the decisions still go
            records.event("bot.letter_error", detail=type(exc).__name__)
            letters = 0
        return invited + letters + self._deliver_decisions()

    def _deliver_letters(self) -> int:
        """The letters HR sent from «Xat shablonlari» to a candidate of this door (services.letter_channel): the
        subject and the text, plain, once; a refusal marks it failed (the card shows it was not delivered)."""
        import html as _html
        from ..models import CandidateEmail
        from ..services import LETTER_FAILED, LETTER_QUEUED, LETTER_SENT
        sent = 0
        rows = (CandidateEmail.objects.filter(delivery_status=LETTER_QUEUED, candidate__card__origin__in=self.ORIGINS,
                                              candidate__card__telegram_user_id__isnull=False)
                .select_related("candidate__card").order_by("at", "id")[:20])
        for letter in rows:
            card = letter.candidate.card
            body = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h[1-6]>", "\n", letter.body or "")
            body = _html.unescape(re.sub(r"<[^>]+>", "", body))
            body = re.sub(r"\n{3,}", "\n\n", body).strip()
            text = clean(letter.subject, 300) + ("\n\n" + body[:3500] if body else "")
            try:
                self.send(int(card.telegram_user_id), text)
            except Exception as exc:  # noqa: BLE001
                CandidateEmail.objects.filter(id=letter.id).update(delivery_status=LETTER_FAILED)
                records.event("bot.letter_failed", candidate=letter.candidate, detail=type(exc).__name__)
                continue
            CandidateEmail.objects.filter(id=letter.id).update(delivery_status=LETTER_SENT)
            self._note(int(card.telegram_user_id), text)
            records.event("bot.letter_sent", candidate=letter.candidate, detail=f"letter {letter.id}")
            sent += 1
        return sent

    def _deliver_decisions(self) -> int:
        sent = 0
        for card in CandidateCard.objects.filter(origin__in=self.ORIGINS, telegram_user_id__isnull=False).exclude(
                notice="").select_related("candidate__job")[:50]:
            job = clean(card.candidate.job.title if card.candidate.job else "", 80)
            if card.notice == Decision.HIRED:
                staff_link = self._invite(card) if not card.onboarding_link else None
                text = (say("hired", card.language, job=job, link=card.onboarding_link) if card.onboarding_link
                        else say("hired.bot", card.language, job=job, link=staff_link) if staff_link
                        else say("hired.nolink", card.language, job=job))
            else:                                       # the polite no, in the person's own words (04.12)
                from . import sozlar
                from .outreach import good_name
                first = good_name(str(card.candidate.first_name or ""), card.telegram_username)
                text = polite_no(card.language, first,
                                       sozlar.address([first, card.candidate.last_name or ""], card.language) if first
                                       else "", seed=card.id)
            try:
                self.send(int(card.telegram_user_id), text)
            except Exception as exc:  # noqa: BLE001 — tried again next rounds; a refusal for good (blocked) is dropped
                why = str(exc).lower()
                tries = self._notice_tries[card.id] = self._notice_tries.get(card.id, 0) + 1
                if tries >= 5 or any(w in why for w in ("forbidden", "blocked", "not found", "deactivated")):
                    CandidateCard.objects.filter(id=card.id).update(notice="")
                    self._notice_tries.pop(card.id, None)
                    records.event("bot.notice_failed", candidate=card.candidate, detail=f"{card.notice} {type(exc).__name__}")
                continue
            self._notice_tries.pop(card.id, None)
            sent += 1
            CandidateCard.objects.filter(id=card.id).update(notice="")
            self._note(int(card.telegram_user_id), text)
            records.event("bot.notice_sent", candidate=card.candidate, detail=card.notice)
        return sent
