"""The queries on the staff list (models.py): the Staff page's, the bot's when someone opens their invite link, and
the `registry` connector's (what the agents may read: never a phone or a Telegram account) — and on each person's
working hours over time (EmployeeHoursManager: the hours in force on a day, a history, a dated change).

Each manager works on the database it was given (`Employee.objects.db_manager(alias)`: see agentco/runtime/store.py).
The invite token itself never reaches the database: only its SHA-256.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from django.db import IntegrityError, models, transaction
from django.db.models import BooleanField, ExpressionWrapper, Q
from django.db.models.functions import Lower, Now
from django.utils import timezone

from agentco.apps.core.db import fetch

from . import hours as H

# What the Staff page reads of a person (never the invite's hash). Their working hours are not here: they have a
# history of their own (EmployeeHoursManager); the old `schedule` column is read by nothing.
COLUMNS = ("id", "full_name", "position", "department", "branch", "phone", "start_date", "end_date", "status",
           "telegram_id", "telegram_name", "invite_expires", "roles", "language", "notes", "created_at", "updated_at")
# What may be written from the page or an import (an import never names roles or a language).
EDITABLE = ("full_name", "position", "department", "branch", "phone", "start_date", "end_date", "notes", "roles",
            "language")


def token_hash(token: str) -> str:
    """The SHA-256 (hex) of an invite link's token: all the database ever keeps of it."""
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


class EmployeeManager(models.Manager):
    # ---------------------------------------------------------------- reading
    def everyone(self) -> List[Dict[str, Any]]:
        """The whole list, people still working first, by name."""
        return list(self.order_by("status", Lower("full_name"), "id").values(*COLUMNS))

    def names(self) -> List[str]:
        """Everyone's full name, working or not: the names masked before anything reaches the model
        (runtime/masking.py), never shown."""
        return list(self.values_list("full_name", flat=True))

    def one(self, employee_id: int) -> Optional[Dict[str, Any]]:
        return self.filter(id=int(employee_id)).values(*COLUMNS).first()

    def bound_to(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        """The employee this Telegram account is bound to (the bot's check-in, next), or None."""
        return self.filter(telegram_id=int(telegram_id)).values(*COLUMNS).first()

    def holding(self, role_ids: Sequence[str]) -> List[Dict[str, Any]]:
        """The people working here who hold any of these roles (company.yaml `roles:` ids; the attendance package: who
        is expected at work), by name."""
        if not role_ids:
            return []
        return list(self.filter(status="active", roles__has_any_keys=[str(r) for r in role_ids])
                    .order_by(Lower("full_name"), "id").values(*COLUMNS))

    def role_counts(self) -> Dict[str, int]:
        """How many people working here hold each role (the Roles page)."""
        out: Dict[str, int] = {}
        for held in self.filter(status="active").exclude(roles=[]).values_list("roles", flat=True):
            for rid in set(r for r in held or [] if isinstance(r, str)):
                out[rid] = out.get(rid, 0) + 1
        return out

    def drop_role(self, role_id: str) -> int:
        """A role the company forgot: nobody on the list holds it any more (working or not). How many held it."""
        n = 0
        with transaction.atomic(using=self.db):
            for row in self.select_for_update().filter(roles__contains=[str(role_id)]).values("id", "roles"):
                self.filter(id=row["id"]).update(roles=[r for r in row["roles"] if r != role_id], updated_at=Now())
                n += 1
        return n

    def uses_branch(self, branch: str) -> int:
        """How many people on the list (working or not) name this branch."""
        return self.filter(branch=str(branch)).count()

    def for_agents(self, status: Optional[str] = "active") -> List[Dict[str, Any]]:
        """What the agents may read (the `registry` connector): name, position, department, branch, dates, status, and
        only whether a Telegram account is bound and a phone is known — never the phone or the account. (The id is for
        the connector's own lookups — their hours — and is never in an answer.)"""
        rows = self.all() if status in (None, "", "all") else self.filter(status=status)
        return list(rows.annotate(
            telegram_bound=ExpressionWrapper(Q(telegram_id__isnull=False), output_field=BooleanField()),
            has_phone=ExpressionWrapper(Q(phone__isnull=False), output_field=BooleanField()),
        ).order_by("status", Lower("full_name"), "id").values(
            "id", "full_name", "position", "department", "branch", "start_date", "end_date", "status", "telegram_bound",
            "has_phone"))

    # ---------------------------------------------------------------- the page's changes
    def add(self, fields: Dict[str, Any], changed_by: str = "web") -> Dict[str, Any]:
        """Someone new. `fields["schedule"]`: their own working hours ({start, end, days_off}, or None = the company's),
        kept as the first row of their history, covering every earlier day (hours.SINCE_ALWAYS)."""
        from .models import EmployeeHours
        with transaction.atomic(using=self.db):
            made = self.create(**{k: v for k, v in fields.items() if k in EDITABLE})
            if fields.get("schedule"):
                EmployeeHours.objects.db_manager(self.db).set(made.id, fields["schedule"], H.SINCE_ALWAYS, changed_by)
        return self.one(made.id)

    def change(self, employee_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        done = self.filter(id=int(employee_id)).update(**{k: v for k, v in fields.items() if k in EDITABLE},
                                                        updated_at=Now())
        return self.one(employee_id) if done else None

    def leave(self, employee_id: int, end_date: date) -> Optional[Dict[str, Any]]:
        """They left: listed still, with the day they left; their Telegram account and any open link are let go."""
        done = self.filter(id=int(employee_id)).update(status="left", end_date=end_date, telegram_id=None,
                                                        telegram_name=None, invite_token_hash=None, invite_expires=None,
                                                        updated_at=Now())
        return self.one(employee_id) if done else None

    def back(self, employee_id: int) -> Optional[Dict[str, Any]]:
        """Working here again (marked as left by mistake, or back): no end date."""
        done = self.filter(id=int(employee_id), status="left").update(status="active", end_date=None, updated_at=Now())
        return self.one(employee_id) if done else None

    def invite(self, employee_id: int, token: str, expires: datetime) -> Optional[Dict[str, Any]]:
        """A new one-time link for someone working here with no Telegram account bound (an older link stops working).
        Only the token's hash is kept. None when they are not on the list, left, or are bound already."""
        done = self.filter(id=int(employee_id), status="active", telegram_id__isnull=True).update(
            invite_token_hash=token_hash(token), invite_expires=expires, updated_at=Now())
        return self.one(employee_id) if done else None

    def set_language(self, employee_id: int, language: Optional[str]) -> Optional[Dict[str, Any]]:
        """The bot's language for someone working here (/til from their bound account): uz | ru | en, None = the
        company's. None when they are not on the list or have left."""
        done = self.filter(id=int(employee_id), status="active").update(language=language, updated_at=Now())
        return self.one(employee_id) if done else None

    def unbind(self, employee_id: int) -> Optional[Dict[str, Any]]:
        """Their Telegram account is let go (a lost phone, a new account): they can be invited again."""
        done = self.filter(id=int(employee_id)).update(telegram_id=None, telegram_name=None, invite_token_hash=None,
                                                        invite_expires=None, updated_at=Now())
        return self.one(employee_id) if done else None

    def apply_import(self, adds: Sequence[Dict[str, Any]], updates: Iterable[Tuple[int, Dict[str, Any]]]) -> Tuple[int, int]:
        """A file's rows, all or nothing: new people added, the fields a file gives written over those it matched.
        Nothing is ever deleted. (added, updated)."""
        added = changed = 0
        with transaction.atomic(using=self.db):
            for fields in adds:
                self.create(**{k: v for k, v in fields.items() if k in EDITABLE})
                added += 1
            for employee_id, fields in updates:
                changed += self.filter(id=int(employee_id)).update(
                    **{k: v for k, v in fields.items() if k in EDITABLE}, updated_at=Now())
        return added, changed

    # ---------------------------------------------------------------- the bot: /start emp_<token>
    def bind(self, token: str, telegram_id: int, telegram_name: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        """Someone opened their invite link in Telegram. (outcome, employee):
            bound     the link's employee now has this account (the link is used up)
            already   this account is that employee's already, or another's while the link is not good any more
            taken     the link is good, but this account belongs to another employee: nothing changes
            bad       the link is unknown, used, expired, or for someone who left
        One account per employee, one employee per account (employees_telegram_id)."""
        wanted = token_hash(token)
        with transaction.atomic(using=self.db):
            mine = self.select_for_update().filter(invite_token_hash=wanted).first()
            good = mine is not None and mine.status == "active" and mine.invite_expires is not None \
                and mine.invite_expires > timezone.now()
            holder = self.filter(telegram_id=int(telegram_id)).values(*COLUMNS).first()
            if holder is not None:
                if good and holder["id"] != mine.id:
                    return "taken", holder
                if good:                                             # theirs already: the link is used up all the same
                    self.filter(id=mine.id).update(invite_token_hash=None, invite_expires=None, updated_at=Now())
                return "already", holder
            if not good:
                return "bad", None
            try:
                with transaction.atomic(using=self.db):
                    self.filter(id=mine.id).update(telegram_id=int(telegram_id), telegram_name=str(telegram_name)[:200] or None,
                                                   invite_token_hash=None, invite_expires=None, updated_at=Now())
            except IntegrityError:                                   # bound to someone else a moment ago
                return "taken", self.filter(telegram_id=int(telegram_id)).values(*COLUMNS).first()
        return "bound", self.one(mine.id)


def _time(value: Any) -> Optional[time]:
    if value is None:
        return None
    hh, mm = str(value).split(":")
    return time(int(hh), int(mm))


def _hours(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A row's hours as everyone reads them ({start: "09:00", end, days_off}), or None: the company's."""
    if row.get("start_time") is None:
        return None
    return {"start": row["start_time"].strftime("%H:%M"), "end": row["end_time"].strftime("%H:%M"),
            "days_off": [d for d in H.DAYS if d in set(row.get("days_off") or [])]}


class EmployeeHoursManager(models.Manager):
    """Each person's working hours over time (docs/staff.md → Working hours, hours.py). A row holds the hours from its
    date until the next row's; the hours in force on a day are the row with the greatest valid_from ≤ that day (none,
    or a row without hours: the company's default hours). Nothing here deletes the past: a change is a row from its
    date, and only a change that turns out to change nothing (or a cancelled one ahead) is removed."""

    FIELDS = ("employee_id", "valid_from", "start_time", "end_time", "days_off", "changed_at", "changed_by")

    def history(self, employee_ids: Optional[Iterable[int]] = None) -> Dict[int, List[Dict[str, Any]]]:
        """{employee id: [{from, hours (None = the company's), changed_at, changed_by}, …]}, oldest first."""
        rows = self.all() if employee_ids is None else self.filter(employee_id__in=[int(i) for i in employee_ids])
        out: Dict[int, List[Dict[str, Any]]] = {}
        for r in rows.order_by("employee_id", "valid_from").values(*self.FIELDS):
            out.setdefault(r["employee_id"], []).append({"from": r["valid_from"], "hours": _hours(r),
                                                         "changed_at": r["changed_at"], "changed_by": r["changed_by"]})
        return out

    def on(self, day: date, employee_ids: Iterable[int]) -> Dict[int, Optional[Dict[str, Any]]]:
        """The hours in force on `day` for each person who has a row by then (others keep the company's hours):
        {employee id: hours or None}. One query through employee_hours_in_force."""
        ids = sorted({int(i) for i in employee_ids})
        if not ids:
            return {}
        rows = fetch(self.db, "SELECT DISTINCT ON (employee_id) employee_id, start_time, end_time, days_off "
                              "FROM employee_hours WHERE employee_id = ANY(%s) AND valid_from <= %s "
                              "ORDER BY employee_id, valid_from DESC", (ids, day))
        return {r["employee_id"]: _hours(r) for r in rows}

    def set(self, employee_id: int, hours: Optional[Dict[str, Any]], valid_from: date, changed_by: str) -> Dict[str, Any]:
        """`hours` (None = the company's) from `valid_from` until the next dated change, which stays. One person's
        changes one at a time (their employees row is locked). {changed, before (the hours in force on that day until
        now), after, from, until (the last day it holds, or None)}. A change to what was in force the day before
        removes the row of that day (the change is undone); a change to what is in force already writes nothing."""
        after = H.clean(hours["start"], hours["end"], hours.get("days_off") or []) if hours else None
        with transaction.atomic(using=self.db):
            fetch(self.db, "SELECT id FROM employees WHERE id = %s FOR UPDATE", (int(employee_id),))
            rows = list(self.filter(employee_id=int(employee_id)).order_by("valid_from").values(*self.FIELDS))
            earlier = [r for r in rows if r["valid_from"] < valid_from]
            mine = next((r for r in rows if r["valid_from"] == valid_from), None)
            previous = _hours(earlier[-1]) if earlier else None
            before = _hours(mine) if mine else previous
            out = {"changed": not H.same(before, after), "before": before, "after": after, "from": valid_from,
                   "until": H.until([{"from": r["valid_from"]} for r in rows], valid_from)}
            if not out["changed"]:
                return out
            if H.same(previous, after):                     # back to what the day before had: no change from that day
                self.filter(employee_id=int(employee_id), valid_from=valid_from).delete()
                return out
            values = {"start_time": _time(after["start"]) if after else None,
                      "end_time": _time(after["end"]) if after else None,
                      "days_off": after["days_off"] if after else None, "changed_at": Now(),
                      "changed_by": str(changed_by)[:200] or "?"}
            if mine:
                self.filter(employee_id=int(employee_id), valid_from=valid_from).update(**values)
            else:
                self.create(employee_id=int(employee_id), valid_from=valid_from, **values)
        return out

    def cancel(self, employee_id: int, valid_from: date) -> bool:
        """A change dated `valid_from` taken back (the caller allows it only for one ahead). True when there was one."""
        with transaction.atomic(using=self.db):
            fetch(self.db, "SELECT id FROM employees WHERE id = %s FOR UPDATE", (int(employee_id),))
            gone, _ = self.filter(employee_id=int(employee_id), valid_from=valid_from).delete()
        return bool(gone)
