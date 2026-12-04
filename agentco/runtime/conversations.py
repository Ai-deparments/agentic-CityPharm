"""Conversations: every message people exchange with the company's agents, kept in the company's database.

    participants ──< participant_identities          a person (or app) and their accounts on each channel
    chats ──< conversations ──< messages              a chat's conversation with one agent, message by message
    inbox                                             incoming updates, journaled before they are answered

What it gives (docs/conversations.md):
- memory: an agent sees the recent messages of its conversation with this chat (history), and can search older ones
  (the `search_history` tool) — read from the database, so it survives restarts and needs no model to "remember";
- analytics: questions, answers, failures, response times and cost per agent, person and day (stats);
- privacy: /new starts a fresh context, /forget deletes a private chat's messages, `agentco conversations forget`
  deletes a person, and everything older than `retention.messages` days is deleted every day (maintain);
- reliability: the Inbox journals each incoming update before it is answered, so nothing is lost on a restart, a
  repeated delivery is answered once, and an API retry with the same Idempotency-Key gets the same answer.

The queries are the models' (agentco/apps/conversations/managers.py and agentco/apps/people/managers.py,
decisions/015); this module is the runtime's side of them: the ids it has resolved (cached), where each conversation's
context starts, how much history an agent sees, and what a person's commands do. Every read of `messages` goes through
an index on conversation and time (or on time alone), so its cost depends on how many rows match, not on how many
there are; retention deletes old rows every night in small batches (docs/decisions/008: why not monthly partitions).
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

BATCH = 5000                           # rows per retention DELETE: short transactions, no long locks
INBOX_DAYS = 7                         # the inbox is a journal, not an archive
STALE_RUN_MINUTES = 60                 # far longer than any run can take (MAX_STEPS model calls)
CONTACT_DAYS = 90                      # someone who wrote to a bot without access is forgotten after this long
CHARS_PER_TOKEN = 3                    # a front's memory given in tokens: Uzbek and Russian text runs about 3 a token

# A query from what a person typed, split into words exactly the way messages are indexed, each word a prefix
# (the same as agentco/apps/conversations/managers.TSQUERY; scripts/loadtest.py measures it).
TSQUERY = ("(SELECT to_tsquery('simple', string_agg(quote_literal(lexeme) || ':*', ' & ')) "
           "FROM unnest(to_tsvector('simple', %s)))")


# ------------------------------------------------------------------------------------------------ references

@dataclass(frozen=True)
class ChatRef:
    """Where a message was written: a front's chat (Telegram chat id, or the conversation an app names)."""
    front: str
    external_id: str
    kind: str                           # private | group | api
    title: Optional[str] = None


@dataclass(frozen=True)
class SenderRef:
    """Who wrote it: their account on a channel, and the company.yaml person when they are a member."""
    channel: str                        # telegram | api
    external_id: str                    # Telegram user id; the user name an app sends; "app:<front>" for the app itself
    display_name: str
    username: Optional[str] = None
    member_name: Optional[str] = None   # company.yaml people[].name
    app: bool = False

    @property
    def kind(self) -> str:
        return "member" if self.member_name else ("app" if self.app else "guest")


@dataclass
class Exchange:
    """One question in a conversation: what open() recorded and answered()/failed() complete."""
    conversation_id: int
    chat_id: int
    participant_id: int
    agent: str
    inbound_id: int
    inbound_at: datetime
    context_from: Optional[datetime] = None


@dataclass(frozen=True)
class MessageRef:
    id: int
    created_at: datetime


# ------------------------------------------------------------------------------------------------ repository

class Conversations:
    """The runtime's side of the conversation tables. Thread-safe: ids it has resolved (participants, chats,
    conversations) are cached; everything else goes to the database through the store (its models' managers)."""

    def __init__(self, store, settings: Optional[Dict[str, Any]] = None):
        self.store = store
        s = settings or {}
        self.enabled = bool(s.get("enabled", True))
        self.context_messages = int(s.get("context_messages", 20))     # recent messages an agent sees …
        self.context_days = float(s.get("context_days", 7))            # … from at most this far back …
        self.context_chars = int(s.get("context_chars", 24000))        # … and at most this much text
        self.people_can_delete = bool(s.get("people_can_delete", False))   # /forget for everyone, not only the owner
        self._ids: Dict[tuple, int] = {}
        self._context: Dict[int, Optional[datetime]] = {}
        self._lock = threading.Lock()

    def _cached(self, key: tuple) -> Optional[int]:
        with self._lock:
            return self._ids.get(key)

    def _remember(self, key: tuple, value: int) -> int:
        with self._lock:
            if len(self._ids) > 50000:                 # a bound, not an LRU: a busy year of chats fits easily
                self._ids.clear()
            self._ids[key] = value
        return value

    def forget_cache(self) -> None:
        with self._lock:
            self._ids.clear()
            self._context.clear()

    @staticmethod
    def _models() -> Tuple[Any, Any, Any, Any]:
        from agentco.apps.conversations.models import Chat, Conversation, Message
        from agentco.apps.people.models import Participant
        return Participant, Chat, Conversation, Message

    # ---------------------------------------------------------------- who and where
    def participant(self, sender: SenderRef) -> int:
        """The participant behind this account, made on first sight (Participant.objects.for_sender)."""
        key = ("p", sender.channel, sender.external_id, sender.member_name)
        pid = self._cached(key)
        if pid is not None:
            return pid
        Participant = self._models()[0]
        with self.store.using():
            pid = self.store.manager(Participant).for_sender(sender.channel, sender.external_id, sender.display_name,
                                                              sender.username, sender.member_name, sender.kind)
        return self._remember(key, pid)

    def chat(self, chat: ChatRef) -> int:
        key = ("c", chat.front, chat.external_id)
        cid = self._cached(key)
        if cid is not None:
            return cid
        Chat = self._models()[1]
        with self.store.using():
            cid = self.store.manager(Chat).place(chat.front, chat.external_id, chat.kind, chat.title)
        return self._remember(key, cid)

    def conversation(self, chat_id: int, agent: str) -> int:
        key = ("v", chat_id, agent)
        vid = self._cached(key)
        if vid is not None:
            return vid
        Conversation = self._models()[2]
        with self.store.using():
            vid, context_from = self.store.manager(Conversation).place(chat_id, agent)
        with self._lock:
            self._context[vid] = context_from
        return self._remember(key, vid)

    # ---------------------------------------------------------------- one question and its answer
    def open(self, chat: ChatRef, sender: SenderRef, agent: str, body: str, external_id: Optional[str] = None,
             media: Optional[Dict[str, Any]] = None) -> Exchange:
        """Record an incoming message (status received) in this chat's conversation with `agent`. Ids remembered from
        before that another process deleted meanwhile (`agentco conversations forget`) are looked up again."""
        from django.db import IntegrityError
        from psycopg import errors
        Message = self._models()[3]
        for attempt in (1, 2):
            chat_id = self.chat(chat)
            pid = self.participant(sender)
            vid = self.conversation(chat_id, agent)
            try:
                with self.store.using():
                    mid, at = self.store.manager(Message).receive(vid, pid, body, media, external_id)
                break
            except IntegrityError as exc:
                if attempt == 2 or not isinstance(exc.__cause__, errors.ForeignKeyViolation):
                    raise
                self.forget_cache()
        with self._lock:
            context_from = self._context.get(vid)
        return Exchange(vid, chat_id, pid, agent, int(mid), at, context_from)

    def refused(self, chat: ChatRef, sender: SenderRef, agent: str, body: str, reason: str,
                external_id: Optional[str] = None) -> int:
        """A request refused because of whom it asked (reason: forbidden | reach), kept with status 'refused'. It never
        enters an agent's history (only answered questions do)."""
        chat_id = self.chat(chat)
        pid = self.participant(sender)
        vid = self.conversation(chat_id, agent)
        with self.store.using():
            return int(self.store.manager(self._models()[3]).refuse(vid, pid, body, reason, external_id))

    def answered(self, ex: Exchange, body: str, run_id: Optional[int], media: Optional[List[Dict[str, Any]]] = None) -> Optional[MessageRef]:
        """The agent's answer, and the question marked answered — together, in one transaction. No answer to keep
        (an empty text and nothing made) only closes the question."""
        with self.store.using():
            made = self.store.manager(self._models()[3]).answer(ex.inbound_id, ex.conversation_id, body, run_id, media)
        return MessageRef(int(made[0]), made[1]) if made else None

    def failed(self, ex: Exchange, error: str, run_id: Optional[int] = None) -> None:
        with self.store.using():
            self.store.manager(self._models()[3]).fail(ex.inbound_id, error, run_id)

    def undelivered(self, ref: MessageRef, error: str) -> None:
        """The front could not hand the answer over (Telegram refused, the caller went away)."""
        with self.store.using():
            self.store.manager(self._models()[3]).undelivered(ref.id, error)

    # ---------------------------------------------------------------- reading
    def limits(self, memory: Optional[Dict[str, Any]] = None) -> Tuple[int, float, int]:
        """(messages, days, characters) of the window: the company's (conversations: in company.yaml), or a front's
        own `memory` for its conversations — {"messages", "days", "tokens" | "chars"}, each optional; tokens are
        counted as CHARS_PER_TOKEN characters (the seller desk: docs/seller-desk.md → Memory)."""
        n, days, chars = self.context_messages, self.context_days, self.context_chars
        m = memory or {}
        if m.get("messages") is not None:
            n = max(0, min(int(m["messages"]), 500))
        if m.get("days") is not None:
            days = max(0.01, min(float(m["days"]), 3650.0))
        if m.get("chars") is not None:
            chars = int(m["chars"])
        elif m.get("tokens") is not None:
            chars = int(float(m["tokens"]) * CHARS_PER_TOKEN)
        return n, days, max(1000, min(chars, 1_000_000))

    def history(self, ex: Exchange, now: Optional[datetime] = None,
                memory: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """The recent messages an agent sees before this question, oldest first: answered questions and delivered
        answers of this conversation since its context start (/new), within context_days.

        The window grows to 2 × context_messages (or context_chars of text), then jumps forward to the newest
        context_messages at once (the context start moves). So the history the model sees changes only at the
        end, question after question, and the prompt cache keeps it; a window sliding by one message every time
        would make every request start differently and never hit the cache. The time bound keeps the read to a short
        range of the conversation's index. `memory`: a front's own limits for its conversations (limits())."""
        n, days, chars = self.limits(memory)
        if n <= 0:
            return []
        since = (now or ex.inbound_at) - timedelta(days=days)
        if ex.context_from and ex.context_from > since:
            since = ex.context_from
        with self.store.using():
            rows = self.store.manager(self._models()[3]).recent(ex.conversation_id, since, ex.inbound_at, ex.inbound_id, 2 * n)
        each = max(500, chars // 2)                            # one long paste never fills the whole window
        for r in rows:
            if len(r["body"]) > each:
                r["body"] = r["body"][:each] + " …(cut)"
        if len(rows) >= 2 * n or sum(len(r["body"]) for r in rows) > chars:
            keep, size = [], 0
            for r in rows:
                if len(keep) >= n or (keep and size + len(r["body"]) > chars // 2):
                    break
                keep.append(r)
                size += len(r["body"])
            self._advance(ex.conversation_id, keep[-1]["created_at"])
            rows = keep
        return rows[::-1]

    def _advance(self, conversation_id: int, at: datetime) -> None:
        with self.store.using():
            moved = self.store.manager(self._models()[2]).advance(conversation_id, at)
        if moved is not None:
            with self._lock:
                self._context[conversation_id] = moved

    def search(self, conversation_id: int, words: str = "", days: float = 30, limit: int = 10) -> List[Dict[str, Any]]:
        """Messages of one conversation that contain all the words (prefixes: "burger" finds "burgerlar"), newest
        first; without words, the latest ones."""
        since = datetime.now(timezone.utc) - timedelta(days=max(1.0, min(float(days or 30), 3650)))
        with self.store.using():
            return self.store.manager(self._models()[3]).search_in(conversation_id, words, since, limit)

    def find(self, words: str, days: float = 30, limit: int = 20, front: Optional[str] = None) -> List[Dict[str, Any]]:
        """Search every conversation (the operator's `agentco conversations search`)."""
        since = datetime.now(timezone.utc) - timedelta(days=max(1.0, float(days or 30)))
        with self.store.using():
            return self.store.manager(self._models()[3]).search_all(words, since, limit, front)

    def page(self, conversation_id: int, before: Optional[str] = None, limit: int = 50) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Messages newest first, `limit` at a time, by keyset (a cursor "<created_at>|<id>" from the last page):
        every page costs the same however deep it is, unlike OFFSET."""
        limit = max(1, min(int(limit), 200))
        keyset = None
        if before:
            at, _, mid = before.partition("|")
            keyset = (datetime.fromisoformat(at), int(mid))
        with self.store.using():
            rows = self.store.manager(self._models()[3]).page(conversation_id, keyset, limit)
        more = len(rows) > limit
        rows = rows[:limit]
        cursor = f"{rows[-1]['created_at'].isoformat()}|{rows[-1]['id']}" if more and rows else None
        return rows, cursor

    def close_interrupted(self) -> List[Dict[str, Any]]:
        """At startup: questions still marked received were being answered when the runtime stopped. They are closed
        as failed (interrupted) and returned, so each front can tell its chats to send them again."""
        with self.store.using():
            return self.store.manager(self._models()[3]).close_interrupted()

    def find_conversation(self, chat: ChatRef, agent: str) -> Optional[int]:
        with self.store.using():
            found = self.store.manager(self._models()[2]).find(chat.front, chat.external_id, agent)
        return int(found) if found is not None else None

    # ---------------------------------------------------------------- the person's own controls
    def reset(self, chat: ChatRef, agent: str) -> bool:
        """/new: the agent's recent memory of this chat starts now (the messages stay, and stay searchable)."""
        vid = self.find_conversation(chat, agent)
        if vid is None:
            return False
        with self.store.using():
            started = self.store.manager(self._models()[2]).restart(vid)
        with self._lock:
            self._context[vid] = started
        return True

    def forget_chat(self, chat: ChatRef) -> int:
        """/forget in a private chat: every message of this chat, with every agent, and its journal entries. Returns
        how many messages were deleted."""
        with self.store.using():
            n = self.store.manager(self._models()[3]).forget_chat(chat.front, chat.external_id)
        self.forget_cache()
        return n

    def forget_member(self, member_name: str) -> Dict[str, int]:
        """Everything of one person (the owner's `agentco conversations forget`): their private chats whole, their
        own messages in groups, their accounts and their journal entries."""
        with self.store.using():
            out = self.store.manager(self._models()[3]).forget_member(member_name)
        self.forget_cache()
        return out

    # ---------------------------------------------------------------- retention and upkeep
    def maintain(self, keep_days: int = 365, audit_days: int = 730, now: Optional[datetime] = None) -> Dict[str, Any]:
        """The daily upkeep: everything older than the retention deleted (messages and runs after `keep_days`, the audit
        log after `audit_days`, the inbox after INBOX_DAYS; 0 = keep forever), in batches of BATCH rows so no
        transaction holds locks for long, and runs left running by a stopped runtime closed."""
        from agentco.apps.conversations.models import InboxItem, Run
        from agentco.apps.operations.models import AuditEntry
        now = now or datetime.now(timezone.utc)
        out: Dict[str, Any] = {}
        with self.store.using():
            if keep_days > 0:
                cutoff = now - timedelta(days=keep_days)
                out["messages_deleted"] = self.store.manager(self._models()[3]).delete_older(cutoff)
                out["runs_deleted"] = self.store.manager(Run).delete_older(cutoff)
            if audit_days > 0:
                out["audit_deleted"] = self.store.manager(AuditEntry).delete_older((now - timedelta(days=audit_days)).timestamp())
            out["inbox_deleted"] = self.store.manager(InboxItem).delete_older(now - timedelta(days=INBOX_DAYS))
        out["runs_interrupted"] = self.store.interrupt_stale_runs(STALE_RUN_MINUTES)
        if out.get("messages_deleted"):
            self.forget_cache()
        return out

    # ---------------------------------------------------------------- analytics
    def stats(self, days: int = 30) -> Dict[str, Any]:
        """Questions, answers, failures, response times and cost: per day, per agent and per person."""
        from agentco.apps.conversations.models import InboxItem
        since = datetime.now(timezone.utc) - timedelta(days=days)
        with self.store.using():
            out = self.store.manager(self._models()[3]).stats(since)
            inbox = self.store.manager(InboxItem).counts(since)
        return {"days": days, **out, "inbox": inbox}


# ------------------------------------------------------------------------------------------------ inbox

class Inbox:
    """Incoming updates journaled before they are answered (at-least-once delivery into the journal, at-most-once
    answering): a crash loses nothing silently, a repeated delivery is answered once, and a failed one stays visible.

    Telegram: the key is the update_id. A restart re-answers updates journaled but never started (pending), and tells
    the chat about ones it was answering when it stopped (interrupted) instead of running them again: the work may
    already have cost money or changed something. The HTTP API: the key is the caller's Idempotency-Key."""

    def __init__(self, store):
        self.store = store

    def _items(self) -> Any:
        from agentco.apps.conversations.models import InboxItem
        return self.store.manager(InboxItem)

    def journal(self, front: str, items: Sequence[Tuple[str, Dict[str, Any]]]) -> List[str]:
        """Write updates; returns the keys that were new (a key seen before is a repeated delivery)."""
        if not items:
            return []
        with self.store.using():
            return self._items().journal(front, items)

    def start(self, front: str, key: str) -> None:
        with self.store.using():
            self._items().start(front, key)

    def finish(self, front: str, key: str, status: str = "done", error: Optional[str] = None,
               reply_id: Optional[int] = None) -> None:
        with self.store.using():
            self._items().finish(front, key, status, error, reply_id)

    def unfinished(self, front: str) -> List[Dict[str, Any]]:
        """What a stopped runtime left: pending (never started) and processing (started, not finished), in order."""
        with self.store.using():
            return self._items().unfinished(front)

    # the HTTP API's idempotency keys
    @staticmethod
    def fingerprint(*parts: Any) -> str:
        return hashlib.sha256(json.dumps(parts, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:32]

    def claim(self, front: str, key: str, fingerprint: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        """("new", None) — run it; ("done", row) — answered before: send row's answer again; ("busy", row) — still
        being answered; ("mismatch", row) — the key was used for another request; ("failed", row) — it failed
        before (the caller may retry with a new key)."""
        with self.store.using():
            new, row = self._items().claim(front, key, fingerprint)
        if new:
            return "new", None
        if row["fingerprint"] != fingerprint:
            return "mismatch", row
        return {"done": "done", "failed": "failed", "interrupted": "failed"}.get(row["status"], "busy"), row

    def answer(self, reply_id: int) -> Optional[Dict[str, Any]]:
        from agentco.apps.conversations.models import Message
        with self.store.using():
            return self.store.manager(Message).reply_of(reply_id)


class Contacts:
    """Who has written to the company's bots in a private chat (telegram_contacts, migration 0008): the Telegram id,
    @username and the name Telegram shows, when and how often — never what they wrote. The Bot users page (apps/pages/services/people.py)
    lists them, so access goes to the right account; someone without access is forgotten CONTACT_DAYS after their last
    message (forget_quiet, from the nightly upkeep)."""

    def __init__(self, store):
        self.store = store

    def _contacts(self) -> Any:
        from agentco.apps.people.models import TelegramContact
        return self.store.manager(TelegramContact)

    def saw(self, front: str, user: Dict[str, Any]) -> None:
        """One private message from a Telegram account (Telegram's `from`: id, username, first_name, …) to the bot
        `front`. A hidden account stays hidden."""
        with self.store.using():
            self._contacts().saw(front, user)

    def all(self, limit: int = 2000) -> List[Dict[str, Any]]:
        """Everyone, the latest to write first."""
        with self.store.using():
            return self._contacts().everyone(limit)

    def get(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        with self.store.using():
            return self._contacts().one(telegram_id)

    def hide(self, telegram_id: int, by: Optional[str]) -> bool:
        """Off the waiting list ("not ours"), or back on it with by=None. False when there is no such account."""
        with self.store.using():
            return self._contacts().hide(telegram_id, by)

    def tell_waiting(self, telegram_id: int, hours: int = 24) -> bool:
        """Whether the bot should tell this account now that its request is waiting: not hidden, and not told in the
        last `hours`. Marks it told in the same statement, so messages arriving together get one reply."""
        with self.store.using():
            return self._contacts().tell_waiting(telegram_id, hours)

    def forget_quiet(self, members: Iterable[int], days: int = CONTACT_DAYS) -> int:
        """Forget the accounts without access that have not written for `days`; the company's people are kept (their
        row is how the page shows their @username)."""
        with self.store.using():
            return self._contacts().forget_quiet(members, days)


# ------------------------------------------------------------------------------------------------ helpers

def _batched(conn: Any, sql: str, cutoff: Any) -> int:
    """Batched deletes on a plain psycopg connection (scripts/loadtest.py measures retention with it)."""
    total = 0
    while True:
        n = conn.execute(sql, (cutoff, BATCH)).rowcount
        total += max(n, 0)
        if n < BATCH:
            return total
