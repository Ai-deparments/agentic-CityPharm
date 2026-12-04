"""The records every company has kept since v0.1 (agentco/runtime/migrations/0001_core.sql): the audit log, approvals,
the usage and cost ledger, agents' memory notes, follow-ups, schedule slots and invites.

They are older than the conversations tables and keep their first shape: times as Unix seconds (`ts`), plain text,
few constraints. The usage ledger and the audit log name a run by its id without a foreign key, on purpose: both are
append-only records that must outlive the run's retention.
"""

from __future__ import annotations

from django.contrib.postgres.indexes import BrinIndex
from django.db import models
from django.db.models import Q

from agentco.apps.core.db import length_between

from .managers import (ApprovalManager, AuditManager, FollowupManager, InviteManager, MemoryManager, ScheduleRunManager,
                       SwitchManager, UsageManager)


class AuditEntry(models.Model):
    """Something the platform did or refused, for the record: tool calls, approvals, sign-ins (agent `web`, kinds
    `auth.*`), page changes (`data.*`, `people.*`), answers that failed their check (`answer_unverified`). Never a
    password, a key's value or what someone wrote."""

    id = models.BigAutoField(primary_key=True)
    ts = models.FloatField(null=True, blank=True)             # Unix seconds
    agent = models.TextField(null=True, blank=True)
    kind = models.TextField(null=True, blank=True)
    detail = models.TextField(null=True, blank=True)          # JSON
    run_id = models.BigIntegerField(null=True, blank=True)   # the run it belongs to (no foreign key: outlives runs)

    objects = AuditManager()

    class Meta:
        db_table = "audit"
        verbose_name = "audit entry"
        verbose_name_plural = "audit"
        indexes = [
            models.Index(fields=["run_id"], name="audit_run", condition=Q(run_id__isnull=False)),
            BrinIndex(fields=["ts"], name="audit_ts"),       # the retention job deletes by age
        ]

    def __str__(self) -> str:
        return f"{self.agent} · {self.kind}"


class Approval(models.Model):
    """A change an agent asked to make, waiting for a person: the exact tool call (`payload`) runs once, after
    /approve (Engine.run_approved). pending → approved | rejected → running → done | failed; interrupted by a restart.
    `asked_by`: the person whose question made it (agentco/who.py identity): an amount is never decided by them."""

    id = models.BigAutoField(primary_key=True)
    ts = models.FloatField(null=True, blank=True)
    agent = models.TextField(null=True, blank=True)
    approver = models.TextField(null=True, blank=True)
    action = models.TextField(null=True, blank=True)
    amount_uzs = models.BigIntegerField(null=True, blank=True)
    reason = models.TextField(null=True, blank=True)
    status = models.TextField(null=True, blank=True, db_default="pending")
    decided_by = models.TextField(null=True, blank=True)
    decided_ts = models.FloatField(null=True, blank=True)
    payload = models.TextField(null=True, blank=True)         # JSON: {"tool", "args"}
    asked_by = models.TextField(null=True, blank=True)        # "telegram:<id>" or "name:<name>"; NULL: nobody asked

    objects = ApprovalManager()

    class Meta:
        db_table = "approvals"
        indexes = [models.Index(fields=["status"], name="approvals_status")]

    def __str__(self) -> str:
        return f"#{self.id} {self.action} ({self.status})"


class UsageRecord(models.Model):
    """One model call (or speech, voice, image): tokens and cost. The ledger the daily budget and cost reports read."""

    id = models.BigAutoField(primary_key=True)
    ts = models.FloatField(null=True, blank=True)
    day = models.TextField(null=True, blank=True)             # the company's day (runtime/clock.py), YYYY-MM-DD
    agent = models.TextField(null=True, blank=True)
    model = models.TextField(null=True, blank=True)
    input_tokens = models.BigIntegerField(null=True, blank=True)
    output_tokens = models.BigIntegerField(null=True, blank=True)
    cache_read = models.BigIntegerField(null=True, blank=True)
    cache_write = models.BigIntegerField(null=True, blank=True)
    cost_usd = models.FloatField(null=True, blank=True)
    run_id = models.BigIntegerField(null=True, blank=True)   # no foreign key: the ledger outlives runs

    objects = UsageManager()

    class Meta:
        db_table = "usage"
        verbose_name = "usage record"
        verbose_name_plural = "usage"
        indexes = [
            models.Index(fields=["run_id"], name="usage_run", condition=Q(run_id__isnull=False)),
            BrinIndex(fields=["ts"], name="usage_ts"),
            models.Index(fields=["day"], name="usage_day_cost", include=["cost_usd"]),   # today's spending, index only
        ]

    def __str__(self) -> str:
        return f"{self.day} · {self.agent} · {self.model}"


class Memory(models.Model):
    """A note an agent keeps for later (its department's memory)."""

    id = models.BigAutoField(primary_key=True)
    ts = models.FloatField(null=True, blank=True)
    agent = models.TextField(null=True, blank=True)
    department = models.TextField(null=True, blank=True)
    text = models.TextField(null=True, blank=True)

    objects = MemoryManager()

    class Meta:
        db_table = "memory"
        verbose_name_plural = "memory"

    def __str__(self) -> str:
        return f"{self.agent}: {(self.text or '')[:60]}"


class Followup(models.Model):
    """A task an agent set itself for later (`due`), with whom the person it was set for may reach (`allowed`)."""

    id = models.BigAutoField(primary_key=True)
    ts = models.FloatField(null=True, blank=True)
    agent = models.TextField(null=True, blank=True)
    due = models.TextField(null=True, blank=True)             # ISO time
    task = models.TextField(null=True, blank=True)
    done = models.IntegerField(null=True, blank=True, db_default=0)
    allowed = models.TextField(null=True, blank=True)         # JSON

    objects = FollowupManager()

    class Meta:
        db_table = "followups"
        indexes = [models.Index(fields=["due"], name="followups_due", condition=Q(done=0))]   # the open ones due now

    def __str__(self) -> str:
        return f"{self.agent} · {self.due}"


class ScheduleRun(models.Model):
    """When a schedule (company.yaml, packages, the nightly upkeep) last ran: one row per schedule slot."""

    key = models.TextField(primary_key=True)
    last_run = models.TextField(null=True, blank=True)

    objects = ScheduleRunManager()

    class Meta:
        db_table = "schedule_runs"

    def __str__(self) -> str:
        return self.key


class Invite(models.Model):
    """A Telegram invite link's code: who it is for, what they may do, until when, and who used it."""

    code = models.TextField(primary_key=True)
    name = models.TextField(null=True, blank=True)
    role = models.TextField(null=True, blank=True)
    approver_for = models.TextField(null=True, blank=True)
    created = models.FloatField(null=True, blank=True)
    expires = models.FloatField(null=True, blank=True)
    used_by = models.BigIntegerField(null=True, blank=True)   # the Telegram user id
    used_at = models.FloatField(null=True, blank=True)
    fronts = models.TextField(null=True, blank=True)          # JSON
    can_ask = models.TextField(null=True, blank=True)         # JSON

    objects = InviteManager()

    class Meta:
        db_table = "invites"

    def __str__(self) -> str:
        return f"{self.name} ({self.role})"                   # never the code: it is the link's secret


class Switch(models.Model):
    """A company-wide switch a person flips, one row each. `freeze` (docs/permissions.md → Freeze): while it is on,
    agents answer but change, ask for money, run approved calls and spend nothing (Engine). Who flipped it last and
    when; every flip is also in the audit (`freeze_on`, `freeze_off`)."""

    id = models.BigAutoField(primary_key=True)
    name = models.TextField()
    active = models.BooleanField()
    changed_by = models.TextField()                           # a person's name, or terminal:<user>
    changed_at = models.DateTimeField()

    objects = SwitchManager()

    class Meta:
        db_table = "switches"
        constraints = [
            models.UniqueConstraint(fields=["name"], name="switches_one_per_name"),   # the switch read by its name
            models.CheckConstraint(condition=Q(name__in=["freeze", "llm_down"]), name="switches_name_check"),
            models.CheckConstraint(condition=length_between("changed_by", 1, 200), name="switches_changed_by_check"),
        ]

    def __str__(self) -> str:
        return f"{self.name}: {'on' if self.active else 'off'}"
