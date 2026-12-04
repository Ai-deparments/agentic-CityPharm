"""The recruiter seen live (the cabinet's «Rekruter jonli», the owner, 01.12: «visually show the recruiter's work in real
time: with whom it holds an interview now, what it does»).

The recruiter runs in the runtime's process; the cabinet is served by the web process (cheroot, WSGI: no WebSocket).
The bridge is PostgreSQL's own NOTIFY/LISTEN: `emit(...)` here, called in one line at each point of the conversation,
hands a tiny event to a background thread of THIS process, which says it on the channel `hr_recruiter_live` over its
own connection (autocommit, never a pooled one, never inside the caller's transaction); the web process LISTENs in
each open page's server-sent-events stream (live_views.stream) and pushes it to the browser at once.

- The payload is only the candidate's id, the kind of event and a short human text without personal data (no name,
  phone, Telegram id or words of the conversation); at most LIMIT bytes (PostgreSQL's NOTIFY takes 8000).
- A call site that knows only the Telegram chat passes `chat=`; the sender thread finds the candidate of that chat
  (`hr_bot_chat`) itself, so the caller never waits for the database. The chat id never leaves this process.
- Ephemeral events (thinking, typing, reading, grading) exist only as NOTIFY; real ones (a message went or came, an
  answer graded, the interview done, HR told, the invitation sent) are also in the tables, and the screen's snapshot
  (live_views.snapshot) reads those when it opens or reconnects.
- `emit` never raises and never blocks: a full queue, a database that is down, a bad argument — the event is dropped.
  `HR_LIVE=off` switches it off.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from typing import Any, Dict, Optional, Tuple

CHANNEL = "hr_recruiter_live"
LIMIT = 8000                     # bytes: PostgreSQL's NOTIFY payload limit
QUEUE_MAX = 500                  # events waiting for the sender; more are dropped (a live picture, not a record)
DOWN_PAUSE = 5.0                 # seconds without trying again after the database could not be reached
IDLE_CLOSE = 30.0                # seconds without an event: the sender's connection is closed (made again when needed)

# kind → (the short text in Uzbek for a page that cannot build its own, who it travels from → to, ephemeral)
KINDS: Dict[str, Tuple[str, str, bool]] = {
    "heard": ("Javob keldi", "candidate>recruiter", False),
    "reading": ("Javobni oʻqiyapti", "", True),
    "think": ("Oʻylayapti", "", True),
    "think_end": ("", "", True),
    "typing": ("Yozyapti", "", True),
    "sent": ("Xabar yubordi", "recruiter>candidate", False),
    "first": ("Birinchi xabar yubordi", "recruiter>candidate", False),
    "grading": ("Baholayapti", "", True),
    "graded": ("Javob baholandi", "", False),
    "done": ("Suhbat tugadi", "", False),
    "hr": ("HRga xulosa yubordi", "recruiter>hr", False),
    "invited": ("Suhbatga taklif yubordi", "recruiter>candidate", False),
    "invite_failed": ("Taklif yetib bormadi", "", False),
}


def enabled() -> bool:
    """On unless HR_LIVE says off. Under pytest off unless a test sets HR_LIVE=on: the sender's own connection would
    otherwise hold the test database open when pytest drops it."""
    value = os.environ.get("HR_LIVE", "").strip().lower()
    if value:
        return value not in ("off", "0", "false", "no")
    return "PYTEST_CURRENT_TEST" not in os.environ


def emit(kind: str, *, candidate: Any = None, chat: Any = None, q: Any = None, of: Any = None) -> None:
    """Say on the live channel that the recruiter did `kind` (KINDS) about this candidate (or the candidate of this
    Telegram chat). `q`/`of`: the question's number and how many there are. Never raises, never waits."""
    try:
        if not enabled() or kind not in KINDS or (candidate is None and chat is None):
            return
        event: Dict[str, Any] = {"k": kind, "c": _int(candidate), "at": round(time.time(), 3)}
        if _int(q) is not None:
            event["q"] = _int(q)
        if _int(of) is not None:
            event["of"] = _int(of)
        _sender().put(_alias(), event, _int(chat))
    except Exception:  # noqa: BLE001 — the live picture is never a reason to fail a conversation
        pass


def heard(update: Any) -> None:
    """A Telegram update came to the candidate bot: a person's message is «Javob keldi». Never raises."""
    try:
        msg = update.get("message") if isinstance(update, dict) else None
        chat = msg.get("chat") if isinstance(msg, dict) else None
        if isinstance(chat, dict) and chat.get("type") == "private":
            emit("heard", chat=chat.get("id"))
    except Exception:  # noqa: BLE001
        pass


def payload(event: Dict[str, Any]) -> str:
    """The NOTIFY payload: the event with its short text and direction, compact JSON, within LIMIT bytes."""
    text, way, ephemeral = KINDS.get(str(event.get("k")), ("", "", True))
    out = {k: event[k] for k in ("k", "c", "q", "of", "at") if event.get(k) is not None}
    out.update({"t": text, "way": way, "eph": ephemeral})
    body = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    if len(body.encode("utf-8")) > LIMIT:                    # never with these fields; kept as the rule
        body = json.dumps({"k": out.get("k"), "c": out.get("c")}, separators=(",", ":"))
    return body


def read(raw: str) -> Optional[Dict[str, Any]]:
    """A payload heard on the channel, checked: a dict with a known kind, else None."""
    try:
        event = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(event, dict) or event.get("k") not in KINDS:
        return None
    event["c"] = _int(event.get("c"))
    return event


def conn_params(alias: str = "default") -> Dict[str, Any]:
    """psycopg.connect() arguments for the database behind this Django alias (Django's own, without its cursor and
    adapters, never pooled)."""
    from django.db import connections
    params = dict(connections[alias].get_connection_params())
    for key in ("cursor_factory", "context", "prepare_threshold"):
        params.pop(key, None)
    return params


def connect(alias: str = "default"):
    """A connection of its own (autocommit) to the database behind `alias`: the sender's, or one live page's LISTEN."""
    import psycopg
    params = conn_params(alias)
    params.setdefault("connect_timeout", 5)
    params["autocommit"] = True
    return psycopg.connect(**params)


def flush(timeout: float = 5.0) -> bool:
    """Wait until every event queued so far was said (tests). True when the queue emptied in time."""
    sender = _SENDER
    if sender is None:
        return True
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with sender.queue.all_tasks_done:
            if not sender.queue.unfinished_tasks:
                return True
        time.sleep(0.02)
    return False


def close() -> None:
    """The sender's connections closed now (tests; they are made again for the next event)."""
    if _SENDER is not None:
        flush()
        _SENDER.put("", {"k": "__close__"}, None)
        flush()


# ------------------------------------------------------------------ the sender (one thread per process)

def _int(value: Any) -> Optional[int]:
    try:
        return int(value) if value is not None and str(value).strip() != "" else None
    except (TypeError, ValueError):
        return None


def _alias() -> str:
    """The database the recruiter's own queries reach in this thread (a test's scratch alias, else `default`)."""
    try:
        from django.db import router

        from ..models import Candidate
        return router.db_for_write(Candidate) or "default"
    except Exception:  # noqa: BLE001
        return "default"


CHAT_SQL = ("SELECT candidate_id FROM hr_bot_chat WHERE telegram_user_id = %s OR chat_id = %s "
            "ORDER BY (candidate_id IS NULL), updated_at DESC LIMIT 1")


class _Sender:
    def __init__(self) -> None:
        self.queue: "queue.Queue[Tuple[str, Dict[str, Any], Optional[int]]]" = queue.Queue(QUEUE_MAX)
        self.conns: Dict[str, Any] = {}
        self.down_until: Dict[str, float] = {}
        self.thread = threading.Thread(target=self._run, name="hr-live-notify", daemon=True)
        self.thread.start()

    def put(self, alias: str, event: Dict[str, Any], chat: Optional[int]) -> None:
        try:
            self.queue.put_nowait((alias, event, chat))
        except queue.Full:
            pass

    def _run(self) -> None:
        while True:
            try:
                alias, event, chat = self.queue.get(timeout=IDLE_CLOSE)
            except queue.Empty:
                self.close()
                continue
            try:
                self._say(alias, event, chat)
            except Exception:  # noqa: BLE001 — dropped; the connection is made again for the next one
                self._drop(alias)
            finally:
                self.queue.task_done()

    def _conn(self, alias: str):
        conn = self.conns.get(alias)
        if conn is not None and not conn.closed:
            return conn
        if time.monotonic() < self.down_until.get(alias, 0.0):
            return None
        try:
            conn = connect(alias)
        except Exception:  # noqa: BLE001 — no database now: try again after a pause, drop meanwhile
            self.down_until[alias] = time.monotonic() + DOWN_PAUSE
            return None
        self.conns[alias] = conn
        return conn

    def close(self) -> None:
        for alias in list(self.conns):
            self._drop(alias)

    def _drop(self, alias: str) -> None:
        conn = self.conns.pop(alias, None)
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def _say(self, alias: str, event: Dict[str, Any], chat: Optional[int]) -> None:
        if event.get("k") == "__close__":
            self.close()
            return
        conn = self._conn(alias)
        if conn is None:
            return
        if event.get("c") is None and chat is not None:
            row = conn.execute(CHAT_SQL, (chat, chat)).fetchone()
            event["c"] = row[0] if row else None
        conn.execute("SELECT pg_notify(%s, %s)", (CHANNEL, payload(event)))


_SENDER: Optional[_Sender] = None
_LOCK = threading.Lock()


def _sender() -> _Sender:
    global _SENDER
    if _SENDER is None or not _SENDER.thread.is_alive():
        with _LOCK:
            if _SENDER is None or not _SENDER.thread.is_alive():
                _SENDER = _Sender()
    return _SENDER
