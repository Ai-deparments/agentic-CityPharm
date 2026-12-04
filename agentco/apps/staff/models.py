"""The company's own staff registry (docs/staff.md): who works here, at which branch, in which department, and the one
Telegram account each is bound to, and the bot's language for them. Many companies keep staff only in Excel and
Telegram; this is the platform's list, the base for roles and for check-in with live location (docs/attendance.md).

Only what a business needs to run its shifts is kept. NEVER a passport, PINFL, birth date, home address, salary or a
photo — not even here (the owner's rule, 2026-10-14: personal data never leaks; it cannot leak what is not stored).

Branches and departments are company.yaml ids (text, not foreign keys: company.yaml is their source of truth,
decisions/002); a branch named here is never deleted from company.yaml (agentco/branches.py). Binding a Telegram
account is separate from bot access (company.yaml `people:` and `can_ask`): an employee bound here may ask the agents
nothing until access is given on the Bot users page.
"""

from __future__ import annotations

from django.db import models
from django.db.models import F, Func, Q, TextField
from django.db.models.functions import Lower, Now
from django.db.models.lookups import Exact

from agentco.apps.core.db import length_at_most, length_between, null_or, same
from agentco.schema import BRANCH_ID

from .hours import DAYS, SINCE_ALWAYS
from .managers import EmployeeHoursManager, EmployeeManager

DEPARTMENT_ID = r"^[a-z0-9][a-z0-9_-]{0,63}$"
PHONE = r"^\+?[0-9]{7,15}$"
LANGUAGES = ("uz", "ru", "en")          # the bots' languages


def json_type(field: str) -> Func:
    """jsonb_typeof(field): 'object', 'array', …"""
    return Func(F(field), function="jsonb_typeof", output_field=TextField())


class Employee(models.Model):
    """One person on the staff list. `left` keeps them listed (their records name them) with no Telegram account and
    no invite. The invite link's token is shown once and kept only as its SHA-256 (`invite_token_hash`)."""

    class Status(models.TextChoices):
        ACTIVE = "active"
        LEFT = "left"

    id = models.BigAutoField(primary_key=True)
    full_name = models.TextField()
    position = models.TextField(db_default="", blank=True)              # "Sotuvchi", "Kassir"
    department = models.TextField(null=True, blank=True)                # company.yaml department id
    branch = models.TextField(null=True, blank=True)                    # company.yaml branch id (agentco/branches.py)
    phone = models.TextField(null=True, blank=True)                     # +998901234567: shown to HR, never to agents
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.TextField(choices=Status.choices, db_default="active")
    telegram_id = models.BigIntegerField(null=True, blank=True)        # the one Telegram account bound to them
    telegram_name = models.TextField(null=True, blank=True)            # as Telegram showed it when they bound it
    invite_token_hash = models.TextField(null=True, blank=True)        # SHA-256 (hex) of the one-time link's token
    invite_expires = models.DateTimeField(null=True, blank=True)
    # DEPRECATED (staff 0003): working hours live in `employee_hours`, with the date each applies from; nothing reads or
    # writes this any more. Kept one release for a `-web` unit of the previous version during an upgrade; to be dropped.
    schedule = models.JSONField(null=True, blank=True)
    roles = models.JSONField(db_default=[], blank=True)                 # role ids (the next step defines roles)
    language = models.TextField(null=True, blank=True)                  # the bot's language for them (/til, the Staff
                                                                        # page): uz | ru | en; None = the company's
    notes = models.TextField(db_default="", blank=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    objects = EmployeeManager()

    class Meta:
        db_table = "employees"
        constraints = [
            models.UniqueConstraint(fields=["telegram_id"], condition=Q(telegram_id__isnull=False),
                                    name="employees_telegram_id"),        # one account, one employee; the bot finds them
            models.UniqueConstraint(fields=["invite_token_hash"], condition=Q(invite_token_hash__isnull=False),
                                    name="employees_invite_token"),       # /start emp_… finds its employee
            models.CheckConstraint(condition=length_between("full_name", 1, 200), name="employees_full_name_check"),
            models.CheckConstraint(condition=length_at_most("position", 100), name="employees_position_check"),
            models.CheckConstraint(condition=null_or("department", Q(department__regex=DEPARTMENT_ID)),
                                   name="employees_department_check"),
            models.CheckConstraint(condition=null_or("branch", Q(branch__regex=BRANCH_ID)), name="employees_branch_check"),
            models.CheckConstraint(condition=null_or("phone", Q(phone__regex=PHONE)), name="employees_phone_check"),
            models.CheckConstraint(condition=Q(start_date__isnull=True) | Q(end_date__isnull=True)
                                   | Q(end_date__gte=F("start_date")), name="employees_dates_check"),
            models.CheckConstraint(condition=Q(status__in=["active", "left"]), name="employees_status_check"),
            models.CheckConstraint(condition=null_or("telegram_name", length_at_most("telegram_name", 200)),
                                   name="employees_telegram_name_check"),
            models.CheckConstraint(condition=null_or("invite_token_hash", Q(invite_token_hash__regex=r"^[0-9a-f]{64}$")),
                                   name="employees_invite_token_hash_check"),
            models.CheckConstraint(condition=same(Q(invite_token_hash__isnull=True), Q(invite_expires__isnull=True)),
                                   name="employees_invite_check"),
            models.CheckConstraint(condition=Q(status="active") | (Q(telegram_id__isnull=True)
                                                                   & Q(invite_token_hash__isnull=True)),
                                   name="employees_left_check"),          # someone who left has no account, no link
            models.CheckConstraint(condition=Q(schedule__isnull=True) | Q(Exact(json_type("schedule"), "object")),
                                   name="employees_schedule_check"),
            models.CheckConstraint(condition=Q(Exact(json_type("roles"), "array")), name="employees_roles_check"),
            models.CheckConstraint(condition=length_at_most("notes", 1000), name="employees_notes_check"),
            models.CheckConstraint(condition=null_or("language", Q(language__in=LANGUAGES)),
                                   name="employees_language_check"),
        ]
        indexes = [
            models.Index(fields=["branch", "full_name"], name="employees_branch_name"),   # one branch's staff, by name
            models.Index(Lower("full_name"), name="employees_name"),                     # a name as a file or HR types it
        ]

    def __str__(self) -> str:
        return self.full_name


class EmployeeHours(models.Model):
    """A person's working hours from a date on (docs/staff.md → Working hours): in force from `valid_from` until the
    next row's date, so past days keep the hours they were worked under (agentco/apps/staff/hours.py). No hours
    (start, end and days off all NULL) = the company's default hours from that date. The first row is dated
    hours.SINCE_ALWAYS and covers every earlier day.

    The database owns these rows (a foreign key to the person); deleting someone with a history of hours is refused
    (NO ACTION): nobody is deleted from the list, and the hours their lateness was counted by stay."""

    id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(Employee, on_delete=models.DO_NOTHING, related_name="hours", db_index=False)
    valid_from = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)                  # before start_time: the next morning (a night)
    days_off = models.JSONField(null=True, blank=True)                  # ["sat", "sun"]: mon … sun
    changed_at = models.DateTimeField(db_default=Now())
    changed_by = models.TextField()             # "web:<user>", "agent:<agent id> approval #12", "migration 0003": names only

    objects = EmployeeHoursManager()

    class Meta:
        db_table = "employee_hours"
        constraints = [
            # one change per person and date; its index also finds the hours in force on a day (the greatest
            # valid_from ≤ that day, per person: EmployeeHoursManager.on) and a person's history
            models.UniqueConstraint(fields=["employee", "valid_from"], name="employee_hours_in_force"),
            models.CheckConstraint(condition=Q(valid_from__gte=SINCE_ALWAYS), name="employee_hours_from_check"),
            models.CheckConstraint(condition=same(Q(start_time__isnull=True), Q(end_time__isnull=True))
                                   & same(Q(start_time__isnull=True), Q(days_off__isnull=True)),
                                   name="employee_hours_whole_check"),         # all three, or none (the company's)
            models.CheckConstraint(condition=Q(start_time__isnull=True) | ~Q(start_time=F("end_time")),
                                   name="employee_hours_span_check"),
            models.CheckConstraint(condition=null_or("days_off", Q(Exact(json_type("days_off"), "array"))
                                                     & Q(days_off__contained_by=list(DAYS))),
                                   name="employee_hours_days_off_check"),
            models.CheckConstraint(condition=length_between("changed_by", 1, 200), name="employee_hours_changed_by_check"),
        ]

    def __str__(self) -> str:
        return f"{self.employee_id} from {self.valid_from}"
