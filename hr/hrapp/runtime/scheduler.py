"""Schedules from the org ("hourly", "daily@09:00", "weekly@MON@09:00" or 5-field cron) → agent turns, and the
packages' jobs (App.schedule, the same formats: "* * * * *" runs every minute; the loop looks twice a minute).

Single instance by design (like Open Executive's runner): each (schedule, minute) is claimed once in the store,
so a restart never runs the same slot twice.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from typing import Iterable, List, Optional, Tuple

DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def _field_match(expr: str, value: int, lo: int) -> bool:
    for part in expr.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/")
            step = int(s)
        if part == "*":
            if (value - lo) % step == 0:
                return True
            continue
        if "-" in part:
            a, b = map(int, part.split("-"))
            if a <= value <= b and (value - a) % step == 0:
                return True
            continue
        if int(part) == value:
            return True
    return False


def to_cron(spec: str) -> str:
    spec = spec.strip()
    if spec == "hourly":
        return "0 * * * *"
    if spec.startswith("daily@"):
        h, m = spec[6:].split(":")
        return f"{int(m)} {int(h)} * * *"
    if spec.startswith("weekly@"):
        _, day, hm = spec.split("@")
        h, m = hm.split(":")
        return f"{int(m)} {int(h)} * * {(DAYS.index(day.upper()) + 1) % 7}"
    if len(spec.split()) == 5:
        return spec
    raise ValueError(f"Unknown schedule '{spec}'. Use hourly, daily@HH:MM, weekly@MON@HH:MM or a 5-field cron.")


def is_due(spec: str, now: datetime) -> bool:
    minute, hour, dom, month, dow = to_cron(spec).split()
    cron_dow = (now.weekday() + 1) % 7          # cron: 0 = Sunday
    return (_field_match(minute, now.minute, 0) and _field_match(hour, now.hour, 0) and _field_match(dom, now.day, 1)
            and _field_match(month, now.month, 1) and _field_match(dow, cron_dow, 0))


def due_jobs(org: dict, now: datetime) -> List[Tuple[str, int, str]]:
    """(agent id, schedule index, task) for every schedule due at `now` (minute resolution). A schedule written in a
    way nobody can read is skipped (the plan warns about it), never a reason for the others to stop."""
    out = []
    for aid, a in org["agents"].items():
        for i, s in enumerate(a.get("schedules") or []):
            try:
                due = is_due(s["cron"], now)
            except (ValueError, IndexError):
                continue
            if due:
                out.append((aid, i, s["task"]))
    return out


def daily_backup(engine, now: datetime) -> Optional[str]:
    """Once a day, from company.yaml `backup.time` (catching up after a restart), no model involved: the database and
    the folder (docs/backups.md). A failure is told to the owner the same day."""
    from ..companydata import is_live
    plan = engine.org.get("backup") or {}
    if not plan.get("enabled", True) or getattr(engine, "company_dir", None) is None or is_live(engine.company_dir):
        return None                                   # two servers: the company's own server backs its database up
    if now.strftime("%H:%M") < plan.get("time", "03:30") or not engine.store.claim_schedule("backup", now.strftime("%Y-%m-%d")):
        return None
    from ..backup import BackupError, make
    from ..licensing import message
    try:
        file = make(engine.company_dir, now)
    except BackupError as exc:
        engine.store.audit("system", "backup_failed", {"code": exc.code, "error": str(exc)[:300]})
        engine.notifier("owner", message("backup_failed", engine.lang, {"error": str(exc)[:200]}))
        return f"backup: failed ({exc.code})"
    engine.store.audit("system", "backup_done", {"file": file.name, "bytes": file.stat().st_size})
    return f"backup: {file.name}"


def daily_maintenance(engine, now: datetime) -> Optional[str]:
    """Once a day, from 04:00: the next months' message partitions, every record past its retention (company.yaml
    `retention:`) deleted, runs a stopped runtime left open closed (docs/conversations.md). Says something only when
    it did something or failed."""
    if now.strftime("%H:%M") < "04:00" or not engine.store.claim_schedule("maintenance", now.strftime("%Y-%m-%d")):
        return None
    keep = engine.org.get("retention") or {}
    try:
        done = engine.conversations.maintain(int(keep.get("messages", 365)), int(keep.get("audit", 730)))
    except Exception as exc:  # noqa: BLE001 — tomorrow tries again; the owner sees it in doctor
        engine.store.audit("system", "maintenance_failed", {"error": f"{type(exc).__name__}: {str(exc)[:300]}"})
        return f"maintenance: failed ({type(exc).__name__})"
    days = int(keep.get("memory", 90))
    if days:                                              # agents' notes past their retention (0 = kept for ever)
        try:
            from hrapp.apps.operations.models import Memory
            with engine.store.using():
                done["memory"] = engine.store.manager(Memory).forget_before(time.time() - days * 86400)
        except Exception:  # noqa: BLE001 — tomorrow tries again
            pass
    try:                                                  # web sign-ins that ended a month ago (hrapp/auth)
        from hrapp.apps.accounts.services import Sessions
        done["web_sessions"] = Sessions(engine.store).purge()
    except Exception:  # noqa: BLE001 — a database from before migration 0007: nothing to clean
        pass
    try:                                                  # strangers who wrote to a bot and went quiet (Bot users page)
        from ..people import people
        from .conversations import Contacts
        members = [p.get("telegram_id") for p in (people(engine.company_dir) if engine.company_dir else engine.org.get("people") or [])]
        done["telegram_contacts"] = Contacts(engine.store).forget_quiet(members)
    except Exception:  # noqa: BLE001 — a database from before migration 0008: nothing to clean
        pass
    done = {k: (len(v) if isinstance(v, list) else v) for k, v in done.items()}
    done = {k: v for k, v in done.items() if v}
    if not done:
        return None
    engine.store.audit("system", "maintenance_done", done)
    return "maintenance: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in done.items())


def timepay_sync(engine, now: datetime) -> Optional[str]:
    """TimePay's turnstile passes pulled into attendance every TIMEPAY_SYNC_MINUTES (default 10) while
    TIMEPAY_API_TOKEN is set (hrapp/apps/hr/attendance/timepay.py); each slot claimed once. No model involved."""
    try:
        from hrapp.apps.hr.attendance import timepay
        slot = timepay.slot(now)
    except Exception:  # noqa: BLE001 — Django not set up in this process (a bare engine): nothing to pull into
        return None
    if slot is None or not engine.store.claim_schedule("timepay:sync", slot):
        return None
    try:
        with engine.store.using():
            results = timepay.scheduled(now)
    except Exception as exc:  # noqa: BLE001 — the next slot tries again
        return f"timepay: error {type(exc).__name__}"
    said = []
    for r in results:
        if not r.get("ok"):
            said.append(f"{r['day']} failed ({r.get('error', '?')})")
        elif r.get("new") or r.get("days"):
            said.append(f"{r['day']} {r['new']} new, {r['days']} days")
    return ("timepay: " + "; ".join(said)) if said else None


def run_due(engine, now: datetime, agents: bool = True) -> Iterable[str]:
    """Everything due at `now` (the company's local time). agents=False runs only work without model calls (package
    jobs, backups, upkeep): used while agent schedules are paused. One failing job never stops the others."""
    slot = now.strftime("%Y-%m-%dT%H:%M")
    gate = getattr(engine, "license", None)                 # docs/licenses.md: the owner hears about the end in time
    note = gate.reminder(now.date()) if gate is not None else None
    if note and engine.store.claim_schedule("license:reminder", now.strftime("%Y-%m-%d")):
        from ..licensing import message
        try:
            engine.notifier("owner", message(note[0], engine.lang, note[1]))
            yield f"license: {note[0]} sent to the owner"
        except Exception as exc:  # noqa: BLE001
            yield f"license: reminder not sent ({type(exc).__name__})"
    for job in (daily_backup, daily_maintenance):           # before the license check: the data is kept safe anyway
        try:
            line = job(engine, now)
        except Exception as exc:  # noqa: BLE001
            line = f"{job.__name__}: error {type(exc).__name__}"
        if line:
            yield line
    if gate is not None and gate.stopped(now.date()):
        return                                              # nothing else runs on an ended or missing license
    line = timepay_sync(engine, now)
    if line:
        yield line
    for aid, i, task in (due_jobs(engine.org, now) if agents else []):
        if engine.store.claim_schedule(f"{aid}#{i}", slot):
            try:
                turn = engine.run(aid, task, context="Scheduled task", kind="schedule")
                yield f"{aid}: done ({len(turn.text)} characters, run {turn.run_id})"
            except Exception as exc:  # noqa: BLE001 — one failing agent never stops the others
                engine.store.audit(aid, "schedule_error", {"task": task, "error": str(exc)})
                yield f"{aid}: error {type(exc).__name__}"
    for pid, cron, fn in engine.hub.schedules:           # jobs registered by packages
        try:
            due = is_due(cron, now)
        except (ValueError, IndexError):
            continue
        if due and engine.store.claim_schedule(f"package:{pid}:{cron}:{getattr(fn, '__name__', '')}", slot):
            try:
                said = fn()
                if said is not None:                        # a job that did nothing (one that runs every minute)
                    yield f"package {pid}: {str(said)[:200]}"     # says nothing
            except Exception as exc:  # noqa: BLE001
                engine.store.audit(f"package:{pid}", "schedule_error", {"error": str(exc)})
                yield f"package {pid}: error {exc}"
    for f in (engine.store.due_followups(slot) if agents else []):
        if f["agent"] not in engine.agents or not engine.store.claim_followup(f["id"]):
            continue                                        # taken by another runtime, or its agent is gone
        limit = json.loads(f["allowed"]) if f.get("allowed") else None      # the person it was scheduled for
        try:
            turn = engine.run(f["agent"], f["task"], context="Follow-up you scheduled", allowed=limit, kind="followup")
            yield f"{f['agent']}: follow-up done (run {turn.run_id})"
        except Exception as exc:  # noqa: BLE001 — a follow-up runs once, even when it fails
            engine.store.audit(f["agent"], "followup_error", {"id": f["id"], "error": f"{type(exc).__name__}: {str(exc)[:300]}"})
            yield f"{f['agent']}: follow-up error {type(exc).__name__}"
