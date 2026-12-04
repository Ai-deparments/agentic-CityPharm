"""Schedules from the org ("hourly", "daily@09:00", "weekly@MON@09:00" or 5-field cron) → agent turns, and the
packages' jobs (App.schedule, the same formats: "* * * * *" runs every minute; the loop looks twice a minute).

Single instance by design (like Open Executive's runner): each (schedule, minute) is claimed once in the store,
so a restart never runs the same slot twice.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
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


SENT_DAYS = 7                   # a photo or video a chat sent the targetologist is kept this long (the owner's choice, 2026-11-09)


def forget_sent_videos(company_dir, now: float) -> int:
    """The photos and videos people sent in a chat (CompanyAPI.keep_sent_file into videos/: on our disk, up to 2 GB
    each), deleted SENT_DAYS after they came, and pieces of a fetch that never finished after a day. Files people put
    in videos/ themselves are never touched. How many went."""
    from .api import CompanyAPI
    if not company_dir:
        return 0
    folder = Path(company_dir) / CompanyAPI.CHAT_FOLDER
    if not folder.is_dir():
        return 0
    gone = 0
    for path in folder.iterdir():
        try:
            if path.is_symlink() or not path.is_file():
                continue
            sent = CompanyAPI.SENT_PATTERN.fullmatch(path.name)
            piece = path.name.startswith(".sent-") and path.name.endswith(".part")
            age = now - path.stat().st_mtime
            if (sent and age > SENT_DAYS * 86400) or (piece and age > 86400):
                path.unlink()
                gone += 1
        except OSError:
            continue
    return gone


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
            from agentco.apps.operations.models import Memory
            with engine.store.using():
                done["memory"] = engine.store.manager(Memory).forget_before(time.time() - days * 86400)
        except Exception:  # noqa: BLE001 — tomorrow tries again
            pass
    try:                                                  # web sign-ins that ended a month ago (agentco/auth)
        from agentco.apps.accounts.services import Sessions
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
    try:                                                  # photos and videos a chat sent: SENT_DAYS
        done["sent_videos"] = forget_sent_videos(engine.company_dir, time.time())
    except Exception:  # noqa: BLE001 — tomorrow tries again
        pass
    try:                                                  # the business page's history: 400 days (docs/business-home.md)
        from ..apps.pulse.models import PulseReading
        with engine.store.using():
            done["pulse_readings"] = engine.store.manager(PulseReading).purge(now.astimezone() - timedelta(days=400))
    except Exception:  # noqa: BLE001 — a database before pulse.0001: nothing to clean
        pass
    done = {k: (len(v) if isinstance(v, list) else v) for k, v in done.items()}
    done = {k: v for k, v in done.items() if v}
    if not done:
        return None
    engine.store.audit("system", "maintenance_done", done)
    return "maintenance: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in done.items())


def provider_watch(engine, now: datetime) -> Optional[str]:
    """At most every 15 minutes, a free check (provider.state: no model call) that the Claude subscription or API key
    is connected. The owner is told on Telegram the moment it goes down and again every 12 hours until it is back
    (MESSAGES['llm_down']); once it is, a note that the agents work again (MESSAGES['llm_back']). The down-state is the
    `llm_down` switch, so the business page's indicator reads it (docs/business-home.md)."""
    from .. import provider
    from ..apps.operations.models import Switch
    from ..setup_text import MESSAGES
    slot15 = now.strftime("%Y-%m-%dT%H:") + f"{(now.minute // 15) * 15:02d}"
    if not engine.store.claim_schedule("llm:probe", slot15):
        return None
    with engine.store.using():
        down = engine.store.manager(Switch).state("llm_down")
    was_down = bool(down and down.get("active"))
    lang = engine.lang if engine.lang in ("uz", "ru", "en") else "en"
    resets = provider.limited(down)
    if resets is not None:                                   # down for the usage limit: signed in says nothing about it
        return _limit_watch(engine, now, resets, lang)
    st = provider.state(engine)                              # free: never a model call
    if st.connected and provider.rejected(down):             # a refused token still says "signed in": one tiny call
        st = provider.probe(engine)
    if st.connected:
        if was_down:
            with engine.store.using():
                engine.store.manager(Switch).flip("llm_down", False, "system")
            try:
                engine.notifier("owner", MESSAGES["llm_back"][lang])
            except Exception:  # noqa: BLE001 — a front away for a moment never breaks the tick
                return "provider: back up, owner not reachable"
            return "provider: back up, owner told"
        return None
    if not was_down:                                         # just went down: record since, tell the owner now
        with engine.store.using():
            engine.store.manager(Switch).flip("llm_down", True, "system")
    half = "A" if now.hour < 12 else "B"                     # one reminder per 12-hour window while it stays down
    if engine.store.claim_schedule("llm:down:reminder", f"{now.date().isoformat()}{half}"):
        try:
            engine.notifier("owner", MESSAGES["llm_down"][lang])
        except Exception:  # noqa: BLE001
            return "provider: down, owner not reachable"
        return "provider: down, owner told"
    return "provider: down"


def _limit_watch(engine, now: datetime, resets: str, lang: str) -> Optional[str]:
    """While the usage limit holds: nothing before the reset time the provider gave; after it (or every look when it
    gave none) one tiny model call, the only way to know. It answers → the switch off and the owner told the agents
    work again; still the limit → a reminder once per 12-hour window."""
    from .. import provider
    from ..apps.operations.models import Switch
    from ..setup_text import MESSAGES
    from .llm import cost_usd
    tz = ((getattr(engine, "org", None) or {}).get("company") or {}).get("timezone")
    when = provider.reset_time(resets)
    if when is None or datetime.now(timezone.utc) >= when:
        try:
            reply = engine.llm.complete(provider.PROBE_MODEL, "T1", [{"type": "text", "text": "Reply with the word ok."}],
                                        [{"role": "user", "content": "ok"}], [])
        except Exception as exc:  # noqa: BLE001 — still the limit, or something else: it stays down either way
            if provider.limit_of(exc) is None:
                return "provider: usage limit, probe failed"
        else:
            cost = reply.cost if reply.cost is not None else cost_usd(provider.PROBE_MODEL, reply.usage)
            engine.store.record_usage("provider", provider.PROBE_MODEL, reply.usage, cost)
            with engine.store.using():
                engine.store.manager(Switch).flip("llm_down", False, "system")
            try:
                engine.notifier("owner", MESSAGES["llm_back"][lang])
            except Exception:  # noqa: BLE001
                return "provider: limit over, owner not reachable"
            return "provider: limit over, owner told"
    half = "A" if now.hour < 12 else "B"
    if engine.store.claim_schedule("llm:down:reminder", f"{now.date().isoformat()}{half}"):
        try:
            engine.notifier("owner", provider.limit_message(lang, resets, tz))
        except Exception:  # noqa: BLE001
            return "provider: usage limit, owner not reachable"
        return "provider: usage limit, owner told"
    return "provider: usage limit"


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
    for job in (daily_backup, daily_maintenance, provider_watch):   # before the license check: the data is kept safe anyway
        try:
            line = job(engine, now)
        except Exception as exc:  # noqa: BLE001
            line = f"{job.__name__}: error {type(exc).__name__}"
        if line:
            yield line
    if gate is not None and gate.stopped(now.date()):
        return                                              # nothing else runs on an ended or missing license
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
