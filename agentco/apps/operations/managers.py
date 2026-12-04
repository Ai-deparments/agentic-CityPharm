"""The queries on the operational records (models.py): every read and write the runtime makes on them, in one place.

Each manager works on the database it was given (`Model.objects.db_manager(alias)`, the Store's connection: see
agentco/runtime/store.py), with the ORM where it writes the same SQL, and raw SQL where one statement must decide and
change at once (`UPDATE … RETURNING`, a conditional upsert): an approval runs exactly once, an invite is used once,
a schedule slot is claimed by one runtime even when several share the database. The reads that read-only commands
make (`agentco status`, `agentco people`) are `SELECT *`: those commands also read a database that an older runtime
is still using, whose tables may have fewer columns than these models.
"""

from __future__ import annotations

import json
import secrets
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from django.db import models
from django.db.models import Sum
from django.db.models.functions import Coalesce

from agentco.apps.core.db import fetch, fetch_one


class AuditManager(models.Manager):
    def record(self, agent: str, kind: str, detail: Any, run_id: Optional[int] = None) -> None:
        """One audit row: detail as JSON (at most 20 000 characters). Never a password or a key's value."""
        self.create(ts=time.time(), agent=agent, kind=kind, run_id=run_id,
                    detail=json.dumps(detail, ensure_ascii=False, default=str)[:20000])

    def latest(self, limit: int = 100) -> List[Dict[str, Any]]:
        return fetch(self.db, "SELECT * FROM audit ORDER BY id DESC LIMIT %s", (limit,))

    def delete_older(self, ts: float) -> int:
        """Retention: audit rows older than `ts` (Unix seconds), in short batches (audit_ts)."""
        from agentco.apps.conversations.managers import batched_delete
        return batched_delete(self.db, "DELETE FROM audit WHERE id IN (SELECT id FROM audit WHERE ts < %s LIMIT %s)", ts)


class ApprovalManager(models.Manager):
    def ask(self, agent: str, approver: str, action: str, amount_uzs: int, reason: str,
            payload: Optional[str] = None, asked_by: Optional[str] = None) -> int:
        """`payload`: the exact tool call ({"tool", "args"}) that runs once a person approves (Engine.run_approved);
        `asked_by`: the person whose question made it (who.identity)."""
        return self.create(ts=time.time(), agent=agent, approver=approver, action=action, amount_uzs=amount_uzs,
                           reason=reason, payload=payload, asked_by=asked_by).id

    def decide(self, approval_id: int, approved: bool, decided_by: str) -> Optional[Dict[str, Any]]:
        """The decided approval — or None when it was not pending any more (someone decided it a moment ago)."""
        return fetch_one(self.db, "UPDATE approvals SET status=%s, decided_by=%s, decided_ts=%s WHERE id=%s "
                                  "AND status='pending' RETURNING *",
                         ("approved" if approved else "rejected", decided_by, time.time(), approval_id))

    def approved_like(self, agent: str, action: str, since: float,
                      amount_uzs: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """This agent's request for the same action (no tool call in it) that a person approved since `since`: asking
        again for what is already allowed gets that answer instead of a new request. With `amount_uzs`: only for that
        same amount (a small sum approved never approves a bigger one)."""
        found = self.filter(agent=agent, action=action, status="approved", payload__isnull=True, decided_ts__gte=since)
        if amount_uzs:
            found = found.filter(amount_uzs=amount_uzs)
        elif amount_uzs is not None:                      # no amount: one without an amount
            found = found.filter(models.Q(amount_uzs=0) | models.Q(amount_uzs__isnull=True))
        row = found.order_by("-id").values("id", "decided_by").first()
        return dict(row) if row else None

    def done_calls(self, action: str, since: float, limit: int = 200) -> List[Dict[str, Any]]:
        """The tool calls of this action that ran (status done) since `since`, newest first: id, when decided, the call
        ({"tool", "args"} as saved). For what the agents did, e.g. the posts the targetologist promoted."""
        return list(self.filter(action=action, status="done", ts__gte=since).order_by("-id")
                    .values("id", "decided_ts", "payload")[:limit])

    def calls(self, actions: List[str], since: float, limit: int = 200) -> List[Dict[str, Any]]:
        """The tool calls of these actions asked since `since`, whatever became of them (pending, done, failed,
        rejected, expired…), newest first: id, when asked, status, who decided and when, the call ({"tool", "args"}).
        For what an agent asked and what came of it: the ad changes meta-ads' campaign_stats shows."""
        return list(self.filter(action__in=list(actions), ts__gte=since, payload__isnull=False).order_by("-id")
                    .values("id", "ts", "status", "decided_by", "decided_ts", "payload")[:limit])

    def interrupt_running(self) -> List[Dict[str, Any]]:
        """At startup: approved changes that were running when the runtime stopped. Nobody knows whether they
        happened, so they are not run again: marked interrupted, for the owner to check."""
        return fetch(self.db, "UPDATE approvals SET status='interrupted' WHERE status='running' RETURNING id, agent, action")

    def claim(self, approval_id: int) -> Optional[Dict[str, Any]]:
        """An approved request that holds a tool call, taken for running exactly once (approved → running)."""
        return fetch_one(self.db, "UPDATE approvals SET status='running' WHERE id=%s AND status='approved' "
                                  "AND payload IS NOT NULL RETURNING *", (approval_id,))

    def finish(self, approval_id: int, status: str) -> None:
        """After running an approved call: done | failed | expired."""
        self.filter(id=approval_id).update(status=status)

    def interrupted(self) -> int:
        """Approved changes a restart cut off, waiting for the owner to check them (`agentco doctor`)."""
        return self.filter(status="interrupted").count()

    def pending(self, approver: Optional[str] = None) -> List[Dict[str, Any]]:
        if approver:
            return fetch(self.db, "SELECT * FROM approvals WHERE status='pending' AND approver=%s ORDER BY id", (approver,))
        return fetch(self.db, "SELECT * FROM approvals WHERE status='pending' ORDER BY id")


class UsageManager(models.Manager):
    def record(self, day: str, agent: str, model: str, usage: Dict[str, int], cost_usd: float,
               run_id: Optional[int] = None) -> None:
        """One model call (or a tool's price), on the company's day."""
        self.create(ts=time.time(), day=day, agent=agent, model=model, input_tokens=usage.get("input_tokens", 0),
                    output_tokens=usage.get("output_tokens", 0), cache_read=usage.get("cache_read_input_tokens", 0),
                    cache_write=usage.get("cache_creation_input_tokens", 0), cost_usd=cost_usd, run_id=run_id)

    def spent_on(self, day: str) -> float:
        """What the company spent on one of its days (usage_day_cost: read from the index alone)."""
        return float(self.filter(day=day).aggregate(s=Coalesce(Sum("cost_usd"), 0.0))["s"])

    def cost_by_agent(self, days: int = 30) -> List[Dict[str, Any]]:
        return fetch(self.db, "SELECT agent, ROUND(SUM(cost_usd)::numeric, 4)::float AS cost_usd, COUNT(*) AS calls "
                              "FROM usage WHERE ts > %s GROUP BY agent ORDER BY cost_usd DESC", (time.time() - days * 86400,))


class MemoryManager(models.Manager):
    def remember(self, agent: str, department: str, text: str) -> int:
        return self.create(ts=time.time(), agent=agent, department=department, text=text).id

    def recall(self, query: str, department: Optional[str] = None, limit: int = 8,
               agents: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
        """Notes matching any of the query's words (a % or _ in them is a plain character). `agents`: only notes these
        agents wrote (a person's limit, applied before the newest `limit` are taken)."""
        words = [w for w in query.lower().split() if len(w) > 2][:6] or [query.lower()]
        notes = self.filter(models.Q(*[models.Q(text__icontains=w) for w in words], _connector=models.Q.OR))
        if department:
            notes = notes.filter(department=department)
        if agents is not None:
            notes = notes.filter(agent__in=list(agents))
        return list(notes.order_by("-id").values("agent", "department", "text", "ts")[:limit])

    def forget_before(self, ts: float) -> int:
        """Notes older than `ts` (company.yaml retention.memory): what was said long ago stops being repeated."""
        return self.filter(ts__lt=ts).delete()[0]


class FollowupManager(models.Manager):
    def add(self, agent: str, due: str, task: str, allowed: Optional[Iterable[str]] = None) -> int:
        """`allowed`: whom the person it was scheduled for may reach; it runs with the same limit (None = no limit)."""
        return self.create(ts=time.time(), agent=agent, due=due, task=task,
                           allowed=None if allowed is None else json.dumps(sorted(allowed))).id

    def due(self, now_iso: str) -> List[Dict[str, Any]]:
        return fetch(self.db, "SELECT * FROM followups WHERE done=0 AND due<=%s ORDER BY due", (now_iso,))

    def close(self, followup_id: int) -> None:
        self.filter(id=followup_id).update(done=1)

    def claim(self, followup_id: int) -> bool:
        """Take a due follow-up for running, once, even with several runtimes on one database."""
        return self.filter(id=followup_id, done=0).update(done=1) == 1


class ScheduleRunManager(models.Manager):
    def claim(self, key: str, slot: str) -> bool:
        """True once per (schedule, time slot), even with several runtimes on one database."""
        return bool(fetch(self.db, "INSERT INTO schedule_runs (key, last_run) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE "
                                   "SET last_run=excluded.last_run WHERE schedule_runs.last_run IS DISTINCT FROM "
                                   "excluded.last_run RETURNING key", (key, slot)))


class InviteManager(models.Manager):
    def make(self, name: str, role: str = "", approver_for: Iterable[str] = (), days: float = 7,
             fronts: Optional[Iterable[str]] = None, can_ask: Any = None) -> str:
        """A single-use invite. `fronts`: the only fronts the person will be able to use (None = every members front);
        `can_ask`: whom they may ask ("*", or departments / agents). Returns its code (the link's secret)."""
        code, now = secrets.token_urlsafe(9), time.time()
        self.create(code=code, name=name, role=role, approver_for=json.dumps(list(approver_for)), created=now,
                    expires=now + days * 86400, fronts=None if fronts is None else json.dumps(list(fronts)),
                    can_ask=None if can_ask is None else json.dumps(can_ask))
        return code

    def take(self, code: str, telegram_id: int) -> Optional[Dict[str, Any]]:
        """The invite, marked used by this person — or None when unknown, already used or expired (single use)."""
        now = time.time()
        invite = fetch_one(self.db, "UPDATE invites SET used_by=%s, used_at=%s WHERE code=%s AND used_by IS NULL "
                                    "AND expires > %s RETURNING *", (telegram_id, now, code, now))
        if invite is None:
            return None
        invite["approver_for"] = json.loads(invite["approver_for"] or "[]")
        invite["fronts"] = None if invite.get("fronts") is None else json.loads(invite["fronts"])
        invite["can_ask"] = None if invite.get("can_ask") is None else json.loads(invite["can_ask"])
        return invite

    def open(self) -> List[Dict[str, Any]]:
        return list(self.filter(used_by__isnull=True, expires__gt=time.time()).order_by("created")
                    .values("code", "name", "role", "expires"))


class SwitchManager(models.Manager):
    def state(self, name: str) -> Optional[Dict[str, Any]]:
        """The switch as it is, or None when nobody ever flipped it (SELECT *: `agentco status` reads it too)."""
        return fetch_one(self.db, "SELECT * FROM switches WHERE name = %s", (name,))

    def flip(self, name: str, active: bool, by: str) -> Tuple[Dict[str, Any], bool]:
        """Switch it on or off: (its row, whether that changed it). Already so: nothing changes, so its time and who
        stay those of the person who first did it."""
        now = self.state(name)
        if bool(now and now["active"]) == bool(active):
            return now or {"name": name, "active": False, "changed_by": None, "changed_at": None}, False
        row = fetch_one(self.db, "INSERT INTO switches (name, active, changed_by, changed_at) VALUES (%s, %s, %s, now()) "
                                 "ON CONFLICT (name) DO UPDATE SET active = EXCLUDED.active, changed_by = EXCLUDED.changed_by, "
                                 "changed_at = EXCLUDED.changed_at RETURNING *", (name, bool(active), str(by)[:200] or "?"))
        return row or {}, True
