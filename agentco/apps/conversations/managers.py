"""The queries on conversations (models.py): every read and write the runtime makes on chats, conversations, messages,
runs and the inbox, in one place (docs/conversations.md).

Each manager works on the database it was given (`Model.objects.db_manager(alias)`: see agentco/runtime/store.py).
Simple reads and writes are the ORM. The queries that carry the platform's load are SQL kept as they were measured
(docs/load-testing.md, decisions/008): every read of `messages` goes through an index on conversation and time (or on
time alone), deep pages by keyset, search through the full-text index, deletes in short batches.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from django.db import models, transaction
from django.db.models import F, Value
from django.db.models.functions import Coalesce, Now

from agentco.apps.core.db import fetch, fetch_one, run

BATCH = 5000                    # rows per retention DELETE: short transactions, no long locks

# A query from what a person typed, split into words exactly the way messages are indexed, each word a prefix.
TSQUERY = ("(SELECT to_tsquery('simple', string_agg(quote_literal(lexeme) || ':*', ' & ')) "
           "FROM unnest(to_tsvector('simple', %s)))")
ANSWERED = "((m.direction = 'in' AND m.status = 'answered') OR (m.direction = 'out' AND m.status = 'sent'))"


def as_json(value: Any) -> Optional[str]:
    return None if value is None else json.dumps(value, ensure_ascii=False, default=str)


def batched_delete(using: str, sql: str, cutoff: Any) -> int:
    """Delete in batches of BATCH rows (`sql` takes the cutoff and the batch size) until fewer are left."""
    total = 0
    while True:
        n = run(using, sql, (cutoff, BATCH))
        total += n
        if n < BATCH:
            return total


class ChatManager(models.Manager):
    def place(self, front: str, external_id: str, kind: str, title: Optional[str] = None) -> int:
        """The chat's id, made on first sight."""
        chat, _ = self.get_or_create(front=front, external_id=external_id,
                                     defaults={"kind": kind, "title": (title or "")[:200] or None})
        return chat.id


class ConversationManager(models.Manager):
    def place(self, chat_id: int, agent: str) -> Tuple[int, Optional[datetime]]:
        """The conversation of this chat with this agent, made on first sight; with where its context starts."""
        conversation, _ = self.get_or_create(chat_id=chat_id, agent=agent)
        return conversation.id, conversation.context_from

    def find(self, front: str, external_id: str, agent: str) -> Optional[int]:
        return self.filter(chat__front=front, chat__external_id=external_id, agent=agent).values_list("id", flat=True).first()

    def advance(self, conversation_id: int, at: datetime) -> Optional[datetime]:
        """Move the context start forward to `at` (never back). The new start, or None when it was already later."""
        row = fetch_one(self.db, "UPDATE conversations SET context_from = %s WHERE id = %s "
                                 "AND (context_from IS NULL OR context_from < %s) RETURNING context_from",
                        (at, conversation_id, at))
        return row["context_from"] if row else None

    def restart(self, conversation_id: int) -> Optional[datetime]:
        """/new: the context starts now."""
        row = fetch_one(self.db, "UPDATE conversations SET context_from = now() WHERE id = %s RETURNING context_from",
                        (conversation_id,))
        return row["context_from"] if row else None


class RunManager(models.Manager):
    STATUSES = ("done", "refused", "stopped", "failed", "interrupted")

    def start(self, agent: str, kind: str, parent_id: Optional[int] = None, root_id: Optional[int] = None,
              conversation_id: Optional[int] = None, task: Optional[str] = None) -> int:
        return self.create(agent=agent, kind=kind, parent_id=parent_id, root_id=root_id, conversation_id=conversation_id,
                           task=task[:4000] if task else None).id

    def finish(self, run_id: int, status: str, steps: int = 0, tools: Sequence[str] = (), error: Optional[str] = None) -> None:
        """Close a run: its status, and its tokens and cost summed from the usage it recorded."""
        if status not in self.STATUSES:
            raise ValueError(f"unknown run status {status!r}")
        run(self.db, "UPDATE runs SET status=%s, finished_at=now(), steps=%s, tools=%s, error=%s, input_tokens=u.i, "
                     "output_tokens=u.o, cost_usd=u.c FROM (SELECT COALESCE(SUM(input_tokens),0) AS i, "
                     "COALESCE(SUM(output_tokens),0) AS o, COALESCE(SUM(cost_usd),0)::numeric(14,6) AS c FROM usage "
                     "WHERE run_id=%s) u WHERE runs.id=%s",
            (status, steps, list(tools), error[:1000] if error else None, run_id, run_id))

    def interrupt_stale(self, older_than_minutes: int = 60) -> int:
        """Runs still marked running long after any run could take (the runtime stopped while they ran)."""
        return run(self.db, "UPDATE runs SET status='interrupted', finished_at=now(), error='the runtime stopped' "
                            "WHERE status='running' AND started_at < now() - make_interval(mins => %s)",
                   (older_than_minutes,))

    def delete_older(self, cutoff: datetime) -> int:
        """Retention: questions' runs started before `cutoff` (their delegations go with them)."""
        return batched_delete(self.db, "DELETE FROM runs WHERE id IN (SELECT id FROM runs WHERE started_at < %s "
                                       "AND parent_id IS NULL LIMIT %s)", cutoff)


class MessageManager(models.Manager):
    # ---------------------------------------------------------------- one question and its answer
    def receive(self, conversation_id: int, participant_id: int, body: str, media: Any = None,
                external_id: Optional[str] = None) -> Tuple[int, datetime]:
        """An incoming message, being answered (status received)."""
        message = self.create(conversation_id=conversation_id, participant_id=participant_id, direction="in",
                              status="received", body=body[:200000], media=media, external_id=external_id)
        return message.id, message.created_at

    def refuse(self, conversation_id: int, participant_id: int, body: str, reason: str,
               external_id: Optional[str] = None) -> int:
        """A request refused because of whom it asked (forbidden | reach), kept with status 'refused'."""
        return self.create(conversation_id=conversation_id, participant_id=participant_id, direction="in",
                           status="refused", body=body[:200000], error=reason[:500], external_id=external_id).id

    def answer(self, inbound_id: int, conversation_id: int, body: str, run_id: Optional[int],
               media: Any = None) -> Optional[Tuple[int, datetime]]:
        """The question marked answered and the answer kept — together, in one transaction. No answer to keep (an
        empty text and nothing made) only closes the question."""
        if not (body or media):
            self.filter(id=inbound_id).update(status="answered", run_id=run_id)
            return None
        with transaction.atomic(using=self.db):
            self.filter(id=inbound_id).update(status="answered", run_id=run_id)
            message = self.create(conversation_id=conversation_id, direction="out", status="sent", body=(body or "")[:200000],
                                  media=media or None, run_id=run_id)
        return message.id, message.created_at

    def fail(self, inbound_id: int, error: str, run_id: Optional[int] = None) -> None:
        self.filter(id=inbound_id).update(status="failed", error=error[:500],
                                          run_id=Coalesce(Value(run_id, output_field=models.BigIntegerField()), F("run_id")))

    def undelivered(self, message_id: int, error: str) -> None:
        """The front could not hand the answer over (Telegram refused, the caller went away)."""
        self.filter(id=message_id).update(status="undelivered", error=error[:500])

    # ---------------------------------------------------------------- reading
    def recent(self, conversation_id: int, since: datetime, before_at: datetime, before_id: int,
               limit: int) -> List[Dict[str, Any]]:
        """Answered questions and delivered answers of a conversation from `since` up to a message, newest first
        (through messages_conversation: the conversation, then time)."""
        return fetch(self.db,
                     "SELECT m.direction, m.body, m.media, m.created_at, p.display_name AS sender FROM messages m "
                     "LEFT JOIN participants p ON p.id = m.participant_id "
                     "WHERE m.conversation_id = %s AND m.created_at >= %s AND m.created_at <= %s "
                     f"AND (m.created_at, m.id) < (%s, %s) AND {ANSWERED} "
                     "ORDER BY m.created_at DESC, m.id DESC LIMIT %s",
                     (conversation_id, since, before_at, before_at, before_id, limit))

    def search_in(self, conversation_id: int, words: str, since: datetime, limit: int = 10) -> List[Dict[str, Any]]:
        """Messages of one conversation with all the words (prefixes), newest first; without words, the latest."""
        base = ("SELECT m.direction, m.body, m.created_at, p.display_name AS sender FROM messages m "
                "LEFT JOIN participants p ON p.id = m.participant_id WHERE m.conversation_id = %s AND m.created_at >= %s "
                "AND m.status IN ('answered', 'sent')")
        if not words.strip():
            return fetch(self.db, base + " ORDER BY m.created_at DESC LIMIT %s", (conversation_id, since, limit))
        # `search || ''` keeps the full-text index out of this query on purpose: one conversation is small, so walking
        # its rows newest first and stopping at `limit` matches is always cheap, while a bitmap of a common word over
        # the whole table is not (measured: 0.2 ms vs up to 180 ms, docs/load-testing.md)
        return fetch(self.db, base + f" AND (m.search || ''::tsvector) @@ {TSQUERY} ORDER BY m.created_at DESC LIMIT %s",
                     (conversation_id, since, words[:500], limit))

    def search_all(self, words: str, since: datetime, limit: int = 20, front: Optional[str] = None) -> List[Dict[str, Any]]:
        """Every conversation (the operator's `agentco conversations search`), through the full-text index."""
        return fetch(self.db,
                     "SELECT m.created_at, m.direction, m.body, c.agent, ch.front, ch.kind AS chat_kind, ch.title AS chat, "
                     "p.display_name AS sender FROM messages m JOIN conversations c ON c.id = m.conversation_id "
                     "JOIN chats ch ON ch.id = c.chat_id LEFT JOIN participants p ON p.id = m.participant_id "
                     f"WHERE m.created_at >= %s AND m.search @@ {TSQUERY} AND (%s::text IS NULL OR ch.front = %s) "
                     "ORDER BY m.created_at DESC LIMIT %s", (since, words[:500], front, front, limit))

    def page(self, conversation_id: int, before: Optional[Tuple[datetime, int]], limit: int) -> List[Dict[str, Any]]:
        """A conversation's messages newest first, after the keyset `before` (created_at, id): every page costs the
        same however deep it is, unlike OFFSET. `limit` + 1 rows, so the caller knows whether there are more."""
        where, args = "", [conversation_id]
        if before is not None:
            where, args = " AND (m.created_at, m.id) < (%s, %s)", args + [before[0], before[1]]
        return fetch(self.db,
                     "SELECT m.id, m.created_at, m.direction, m.status, m.body, m.media, p.display_name AS sender "
                     f"FROM messages m LEFT JOIN participants p ON p.id = m.participant_id WHERE m.conversation_id = %s{where} "
                     "ORDER BY m.created_at DESC, m.id DESC LIMIT %s", (*args, limit + 1))

    def reply_of(self, message_id: int) -> Optional[Dict[str, Any]]:
        """An answer with its agent (what an API retry with the same Idempotency-Key gets again)."""
        return fetch_one(self.db, "SELECT m.id, m.body, m.media, c.agent FROM messages m JOIN conversations c "
                                  "ON c.id = m.conversation_id WHERE m.id = %s", (message_id,))

    # ---------------------------------------------------------------- after a stop, and the company's controls
    def close_interrupted(self) -> List[Dict[str, Any]]:
        """At startup: questions still marked received were being answered when the runtime stopped. They are closed
        as failed (interrupted) and returned, so each front can tell its chats to send them again."""
        return fetch(self.db,
                     "UPDATE messages m SET status = 'failed', error = 'interrupted' FROM conversations c JOIN chats ch "
                     "ON ch.id = c.chat_id WHERE m.conversation_id = c.id AND m.status = 'received' "
                     "RETURNING ch.front, ch.external_id AS chat, ch.kind, m.external_id AS message, "
                     "extract(epoch FROM now() - m.created_at)::float / 60 AS age_minutes")

    def forget_chat(self, front: str, external_id: str) -> int:
        """/forget in a private chat: every message of this chat, with every agent, and its journal entries. Returns
        how many messages were deleted."""
        db = self.db
        with transaction.atomic(using=db):
            chat = fetch_one(db, "SELECT id FROM chats WHERE front = %s AND external_id = %s", (front, external_id))
            if chat is None:
                return 0
            n = fetch_one(db, "SELECT count(*) AS n FROM messages m JOIN conversations c ON c.id = m.conversation_id "
                              "WHERE c.chat_id = %s", (chat["id"],))["n"]
            run(db, "DELETE FROM chats WHERE id = %s", (chat["id"],))                  # → conversations → messages
            run(db, "DELETE FROM inbox WHERE front = %s AND payload #>> '{message,chat,id}' = %s", (front, external_id))
        return int(n)

    def forget_member(self, member_name: str) -> Dict[str, int]:
        """Everything of one person (the owner's `agentco conversations forget`): their private chats whole, their own
        messages in groups, their accounts and their journal entries."""
        db = self.db
        with transaction.atomic(using=db):
            who = fetch_one(db, "SELECT id FROM participants WHERE member_name = %s", (member_name,))
            if who is None:
                return {"messages": 0, "chats": 0}
            pid = who["id"]
            accounts = fetch(db, "SELECT channel, external_id FROM participant_identities WHERE participant_id = %s", (pid,))
            telegram = [a["external_id"] for a in accounts if a["channel"] == "telegram"]
            private = [r["id"] for r in fetch(db,                    # chats only they wrote in: theirs whole
                "SELECT ch.id FROM chats ch WHERE ch.kind IN ('private', 'api') "
                "AND EXISTS (SELECT 1 FROM conversations c JOIN messages m ON m.conversation_id = c.id "
                "            WHERE c.chat_id = ch.id AND m.participant_id = %s) "
                "AND NOT EXISTS (SELECT 1 FROM conversations c JOIN messages m ON m.conversation_id = c.id "
                "                WHERE c.chat_id = ch.id AND m.participant_id <> %s)", (pid, pid))]
            n = fetch_one(db, "SELECT count(*) AS n FROM messages m JOIN conversations c ON c.id = m.conversation_id "
                              "WHERE c.chat_id = ANY(%s::bigint[]) OR m.participant_id = %s", (private, pid))["n"]
            run(db, "DELETE FROM chats WHERE id = ANY(%s::bigint[])", (private,))
            run(db, "DELETE FROM participants WHERE id = %s", (pid,))               # → accounts, their group messages
            if telegram:
                run(db, "DELETE FROM inbox WHERE payload #>> '{message,from,id}' = ANY(%s)", (telegram,))
        return {"messages": int(n), "chats": len(private)}

    def delete_older(self, cutoff: datetime) -> int:
        """Retention: messages written before `cutoff`, in short batches (messages_created)."""
        return batched_delete(self.db, "DELETE FROM messages WHERE id IN (SELECT id FROM messages "
                                       "WHERE created_at < %s LIMIT %s)", cutoff)

    # ---------------------------------------------------------------- analytics
    def last_day(self) -> Dict[str, int]:
        """The last 24 hours as people lived them (`agentco doctor`): questions, failed ones, undelivered answers."""
        return fetch_one(self.db, "SELECT count(*) FILTER (WHERE direction = 'in' AND status <> 'refused') AS q, "
                                  "count(*) FILTER (WHERE direction = 'in' AND status = 'failed') AS failed, "
                                  "count(*) FILTER (WHERE direction = 'out' AND status = 'undelivered') AS undelivered "
                                  "FROM messages WHERE created_at > now() - interval '24 hours'")

    def stats(self, since: datetime) -> Dict[str, Any]:
        """Questions, answers, failures, response times and cost: per day, per agent and per person."""
        db = self.db
        totals = fetch_one(db,
            "SELECT count(*) FILTER (WHERE direction = 'in' AND status <> 'refused') AS questions, "
            "count(*) FILTER (WHERE direction = 'out') AS answers, "
            "count(*) FILTER (WHERE direction = 'in' AND status = 'failed') AS failed, "
            "count(*) FILTER (WHERE direction = 'in' AND status = 'refused') AS refused, "
            "count(*) FILTER (WHERE direction = 'out' AND status = 'undelivered') AS undelivered, "
            "count(DISTINCT participant_id) AS people, count(DISTINCT conversation_id) AS conversations "
            "FROM messages WHERE created_at >= %s", (since,))
        per_day = fetch(db,
            "SELECT (created_at AT TIME ZONE 'UTC')::date AS day, count(*) FILTER (WHERE direction = 'in') AS questions, "
            "count(*) FILTER (WHERE direction = 'out') AS answers FROM messages WHERE created_at >= %s "
            "GROUP BY 1 ORDER BY 1", (since,))
        per_agent = fetch(db,
            "WITH pairs AS (SELECT i.conversation_id, extract(epoch FROM o.created_at - i.created_at) AS seconds "
            "  FROM messages i JOIN messages o ON o.run_id = i.run_id AND o.direction = 'out' AND o.created_at >= %s "
            "  WHERE i.direction = 'in' AND i.created_at >= %s), "
            "times AS (SELECT c.agent, percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) AS p50, "
            "  percentile_cont(0.95) WITHIN GROUP (ORDER BY seconds) AS p95 FROM pairs JOIN conversations c ON c.id = pairs.conversation_id "
            "  GROUP BY c.agent), "
            "counts AS (SELECT c.agent, count(*) FILTER (WHERE m.direction = 'in' AND m.status <> 'refused') AS questions, "
            "  count(*) FILTER (WHERE m.direction = 'in' AND m.status = 'failed') AS failed FROM messages m "
            "  JOIN conversations c ON c.id = m.conversation_id WHERE m.created_at >= %s GROUP BY c.agent), "
            "cost AS (SELECT c.agent, sum(r.cost_usd)::float AS cost_usd FROM runs r JOIN conversations c ON c.id = r.conversation_id "
            "  WHERE r.started_at >= %s GROUP BY c.agent) "
            "SELECT counts.agent, counts.questions, counts.failed, times.p50, times.p95, COALESCE(cost.cost_usd, 0) AS cost_usd "
            "FROM counts LEFT JOIN times USING (agent) LEFT JOIN cost USING (agent) ORDER BY counts.questions DESC",
            (since, since, since, since))
        people = fetch(db,
            "WITH cost AS (SELECT COALESCE(root_id, id) AS question, sum(cost_usd) AS usd FROM runs WHERE started_at >= %s GROUP BY 1) "
            "SELECT p.display_name AS name, p.kind, count(*) AS questions, COALESCE(sum(cost.usd), 0)::float AS cost_usd "
            "FROM messages m JOIN participants p ON p.id = m.participant_id LEFT JOIN cost ON cost.question = m.run_id "
            "WHERE m.direction = 'in' AND m.status <> 'refused' AND m.created_at >= %s GROUP BY p.id ORDER BY questions DESC "
            "LIMIT 15", (since, since))
        return {"totals": totals, "per_day": per_day, "per_agent": per_agent, "people": people}


class InboxItemManager(models.Manager):
    def journal(self, front: str, items: Sequence[Tuple[str, Dict[str, Any]]]) -> List[str]:
        """Write updates before they are answered; returns the keys that were new (a key seen before is a repeated
        delivery). One statement for the whole batch."""
        if not items:
            return []
        return [r["key"] for r in fetch(self.db,
            "INSERT INTO inbox (front, key, payload) SELECT %s, k, p FROM unnest(%s::text[], %s::jsonb[]) AS t(k, p) "
            "ON CONFLICT (front, key) DO NOTHING RETURNING key",
            (front, [k for k, _ in items], [json.dumps(p, ensure_ascii=False, default=str) for _, p in items]))]

    def start(self, front: str, key: str) -> None:
        self.filter(front=front, key=key).update(status="processing", attempts=F("attempts") + 1, started_at=Now())

    def finish(self, front: str, key: str, status: str = "done", error: Optional[str] = None,
               reply_id: Optional[int] = None) -> None:
        self.filter(front=front, key=key).update(
            status=status, finished_at=Now(), error=error[:500] if error else None,
            reply_id=Coalesce(Value(reply_id, output_field=models.BigIntegerField()), F("reply_id")))

    def unfinished(self, front: str) -> List[Dict[str, Any]]:
        """What a stopped runtime left: pending (never started) and processing (started, not finished), in order."""
        return list(self.filter(front=front, status__in=("pending", "processing")).order_by("id")
                    .values("key", "payload", "status", "received_at"))

    def claim(self, front: str, key: str, fingerprint: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
        """The HTTP API's Idempotency-Key: (True, None) when this key is new and now being answered here; else
        (False, the row as it is)."""
        db = self.db
        if fetch(db, "INSERT INTO inbox (front, key, fingerprint, status, attempts, started_at) "
                     "VALUES (%s, %s, %s, 'processing', 1, now()) ON CONFLICT (front, key) DO NOTHING RETURNING id",
                 (front, key, fingerprint)):
            return True, None
        return False, fetch_one(db, "SELECT * FROM inbox WHERE front = %s AND key = %s", (front, key))

    def delete_older(self, cutoff: datetime) -> int:
        """Retention: journal entries finished before `cutoff` (never ones still pending or being answered)."""
        return batched_delete(self.db, "DELETE FROM inbox WHERE id IN (SELECT id FROM inbox WHERE received_at < %s "
                                       "AND status NOT IN ('pending', 'processing') LIMIT %s)", cutoff)

    def failed_last_day(self) -> int:
        return self.filter(status="failed", received_at__gt=Now() - Value(timedelta(hours=24))).count()

    def counts(self, since: datetime) -> Dict[str, int]:
        return {r["status"]: r["n"] for r in fetch(self.db, "SELECT status, count(*) AS n FROM inbox WHERE received_at >= %s "
                                                            "GROUP BY status", (since,))}
