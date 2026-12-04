"""TimePay (Hikvision Face ID turnstiles through the TimePay cloud) → attendance, 24.11 — the old HR's timepay.py and
turniket.py (in production until 23.11) on this module's own tables.

Two ways in, one pipeline (`ingest`), so with both on a pass is never counted twice:
  - pull: every TIMEPAY_SYNC_MINUTES (default 10) the scheduler asks the TimePay Integration API for today's passes:
        GET {TIMEPAY_API_BASE}/checkinouts/?date=YYYY-MM-DD&limit=100&offset=…     Authorization: Bearer <TIMEPAY_API_TOKEN>
    (default base https://api.app.time-pay.uz/api/v1/integration; the token needs read_checkinout and read_employee).
    The list has no phone: /employees/ gives it, fetched only when an unmatched user needs it (kept 30 min);
  - push: POST /api/webhook/timepay with `Authorization: Bearer <TIMEPAY_TOKEN>` or `X-Api-Key: <TIMEPAY_TOKEN>`, one
    event or a list. Always answered 200 (TimePay must not resend), except 404 while TIMEPAY_TOKEN is empty (off).

Every pass is kept raw (TimePayEvent), once: the key is "<user id>|<day>|<HH:MM:SS>". Who it is (TimePayUser): the
mapping when there is one; else the phone (last 9 digits, exactly one employee); else the name (the old HR's rule: the
same spelling-blind tokens, ≥ 0.95 on at least two words, 0.08 ahead of the next one, and only for an employee without a
TimePay user yet). Not found → the pass stays unmatched (employee empty, `reason`), never lost; a mapping made later
(`hrapp timepay link`, or a match on a later pass) attaches every earlier pass and rebuilds those days.

A matched person's day: ONE session with source TURNIKET — in at the day's first pass that is not an exit, out at the
day's last pass when that one is an exit (the last is an entry: back from lunch, unseen at the exit → the session stays
open and auto_close shuts it at the scheduled end, as for the Mini App). Only exits that day: present, time of coming
unknown, never late. The record is the module's own rebuild_record: late from the person's schedule (schedule_of), a day
off never late, payroll told (`_payroll_reads`). A day HR corrected (an approved AttendanceCorrection) is left alone.
Nothing changes when nothing new came: pulling the same day again writes nothing.

Tokens are never printed, logged, journaled or returned.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time as _time
from datetime import date, datetime, time, timedelta
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from hrapp.apps.core.middleware import accepts_upload
from hrapp.apps.hr.core.models import EmployeeProfile

from . import services as svc
from .models import (AttendanceCorrection, AttendanceJournal, AttendanceRecord, AttendanceSession, RecordKind,
                     RecordStatus, SessionSource, TimePayEvent, TimePayMatch, TimePayUser)

log = logging.getLogger("hrapp.timepay")

DEFAULT_BASE = "https://api.app.time-pay.uz/api/v1/integration"
DEFAULT_SYNC_MINUTES = 10
API_TIMEOUT = 30
PAGE = 100                       # the API's largest page
MAX_PAGES = 200                  # never an endless loop
PHONES_TTL = 1800                # /employees/ phones kept this long (seconds)
WEBHOOK_BODY_LIMIT = 2 * 1024 * 1024
SYNC_EVENT = "timepay_sync"      # the journal's line for each pull (status reads the last one)
UNMATCHED = "xodim topilmadi (id, telefon va ism mos kelmadi)"
UNREADABLE = "payload to'liq emas (user.id yoki vaqt yo'q)"
NOTE = "Turniket (TimePay)"
ACTIVE = ("ACTIVE", "PROBATION", "ON_LEAVE", "ONBOARDING", "OFFBOARDING")


# ------------------------------------------------------------------ settings (the company's .env)
def _setting(name: str) -> str:
    from .tma import setting
    return (setting(name) or "").strip()


def api_token() -> str:
    return _setting("TIMEPAY_API_TOKEN")


def api_base() -> str:
    return (_setting("TIMEPAY_API_BASE") or DEFAULT_BASE).rstrip("/")


def webhook_token() -> str:
    return _setting("TIMEPAY_TOKEN")


def sync_minutes() -> int:
    """Minutes between two pulls; 0 = the scheduler does not pull (the CLI still can)."""
    raw = _setting("TIMEPAY_SYNC_MINUTES")
    if not raw:
        return DEFAULT_SYNC_MINUTES
    try:
        return max(0, min(int(raw), 1440))
    except ValueError:
        return DEFAULT_SYNC_MINUTES


# ------------------------------------------------------------------ parsing (the old timepay.py, field for field)
def _digits(value: Any) -> str:
    """Phones compared by their last 9 digits: 998999666799, +998 99 966-67-99 and 999666799 are one person."""
    raw = re.sub(r"\D", "", str(value or ""))
    return raw[-9:] if len(raw) >= 9 else raw


_CLOCK = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?")
_ISO_RE = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::(\d{2}))?")


def _clock(text: str) -> str:
    """'10:14' | '10:14:51' | '10:14:51.123' → 'HH:MM:SS', else ''."""
    m = _CLOCK.match(text.strip())
    if not m:
        return ""
    h, mi, se = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    return f"{h:02d}:{mi:02d}:{se:02d}" if h < 24 and mi < 60 and se < 60 else ""


def _day(text: str) -> str:
    try:
        return date.fromisoformat(str(text).strip()[:10]).isoformat()
    except ValueError:
        return ""


def _split_dt(payload: dict) -> Tuple[str, str]:
    """(day, HH:MM:SS) of a webhook event: TimePay's local_date + local_time ('YYYY-MM-DD HH:MM:SS' or just the
    clock) or local_time_only, else the ISO `timestamp` (2026-01-23T10:14:51+05:00, its wall clock as written)."""
    day = _day(payload.get("local_date") or "")
    clock = str(payload.get("local_time") or "").strip()
    for sep in (" ", "T"):
        if sep in clock:
            clock = clock.split(sep, 1)[1]
            break
    clock = _clock(clock) or _clock(str(payload.get("local_time_only") or ""))
    if day and clock:
        return day, clock
    m = _ISO_RE.match(str(payload.get("timestamp") or "").strip())
    if m:
        return m.group(1), f"{m.group(2)}:{m.group(3) or '00'}"
    return "", ""


def _name(user: dict) -> str:
    return " ".join(str(user.get(k) or "").strip() for k in ("first_name", "last_name")).strip()


def parse_event(payload: dict) -> Optional[dict]:
    """A webhook-shaped TimePay event → {timepay_id, name, phone, day, clock, direction, branch, mode}; None without
    user.id or a time. Fields: user{id, first_name, last_name, phone_number}, action IN | OUT, local_date, local_time
    (local_time_only, timestamp), branch_name, source (FACE_ID)."""
    if not isinstance(payload, dict):
        return None
    user = payload.get("user") or {}
    if not isinstance(user, dict):
        return None
    timepay_id = str(user.get("id") or "").strip()
    if not timepay_id:
        return None
    day, clock = _split_dt(payload)
    if not day or not clock:
        return None
    action = str(payload.get("action") or "").strip().upper()
    return {
        "timepay_id": timepay_id[:64],
        "name": _name(user)[:160],
        "phone": str(user.get("phone_number") or "").strip()[:40],
        "day": day,
        "clock": clock,
        "direction": "in" if action == "IN" else "out" if action == "OUT" else "",
        "branch": str(payload.get("branch_name") or "").strip()[:80],
        "mode": str(payload.get("source") or "TIMEPAY").strip()[:40],
    }


def _pick(rec: dict, *names: str, default: Any = "") -> Any:
    """A field by one of several names ('employee.id' reaches inside) — the old `_tanla`."""
    for name in names:
        cur: Any = rec
        for part in name.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
            if cur is None:
                break
        if cur not in (None, "", []):
            return cur
    return default


def _when_parts(value: Any) -> Tuple[str, str]:
    """'2026-09-26T18:25:36+05:00' → ('2026-09-26', '18:25:36'). A moment with an offset is put on the company's
    clock first (+05:00 stays as written; a UTC 'Z' moves to Tashkent); one without is taken as written."""
    text = str(value or "").strip()
    if not text:
        return "", ""
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        moment = None
    if moment is not None and moment.tzinfo is not None:
        local = moment.astimezone(svc.zone(svc.company_zone_name()))
        return local.date().isoformat(), local.strftime("%H:%M:%S")
    m = _ISO_RE.search(text)
    if not m:
        return (text[:10], "") if len(text) >= 10 else ("", "")
    return m.group(1), f"{m.group(2)}:{m.group(3) or '00'}"


def api_to_payload(rec: dict, phones: Optional[Callable[[str], str]] = None) -> Optional[dict]:
    """A TimePay API /checkinouts/ row → the webhook's shape (the old `api_to_payload`). The real row (checked
    26.09): id, employee{id, first_name, last_name, middle_name}, action IN/OUT, status, source (FACE_ID),
    branch{id, name}, work_date (the shift's day, its clock always 09:00 — not the pass), created_at (the real pass),
    late_minutes, comment. No phone here: `phones(user id)` gives it from /employees/ when asked. Tracking pings
    (type …TRACK…) and refused tries (status REJECTED / DENIED / FAILED) → None."""
    if not isinstance(rec, dict):
        return None
    kind = str(_pick(rec, "type", "event_type", "record_type", default="")).upper()
    if "TRACK" in kind:
        return None
    status = str(_pick(rec, "status", "result", default="")).upper()
    if status in {"REJECTED", "DENIED", "FAILED"}:
        return None
    user_id = _pick(rec, "employee.id", "employee_id", "user.id", "user_id")
    if not user_id:
        return None
    action = str(_pick(rec, "action", "direction", "in_out", "type", default="")).upper()
    action = "IN" if "IN" in action and "OUT" not in action else ("OUT" if "OUT" in action else action)
    day_c, clock = _when_parts(_pick(rec, "created_at", "local_time", "timestamp", "datetime"))
    day_w, clock_w = _when_parts(_pick(rec, "work_date", "local_date", "date"))
    day = day_w or day_c
    clock = clock or clock_w
    when = f"{day} {clock}".strip() if day and clock else day
    phone = _pick(rec, "employee.phone_number", "user.phone_number", "phone_number", "phone")
    if not phone and phones is not None:
        phone = phones(str(user_id)) or ""
    return {
        "event_type": "check_in_out",
        "action": action,
        "user": {"id": user_id,
                 "first_name": _pick(rec, "employee.first_name", "user.first_name", "first_name"),
                 "last_name": _pick(rec, "employee.last_name", "user.last_name", "last_name"),
                 "phone_number": phone},
        "timestamp": when,
        "local_time": when,
        "local_date": day,
        "source": _pick(rec, "source", "device_type", default="TIMEPAY"),
        "branch_name": _pick(rec, "branch_name", "branch.name", default=""),
        "late_minutes": _pick(rec, "late_minutes", "late", default=0),
        "_api_raw": rec,
    }


# ------------------------------------------------------------------ names (the old turniket.py's rule)
_CYR = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшъыьэюяўқғҳ",
    ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o",
     "p", "r", "s", "t", "u", "f", "x", "ts", "ch", "sh", "", "i", "", "e", "yu", "ya",
     "o", "q", "g", "h"]))
_PATRONYMIC = {"ogli", "ugli", "qizi", "kizi"}
SUGGEST_MIN = 0.85               # below: not suggested
SURE_MIN = 0.95                  # "sure": linked on its own
SUGGEST_MARGIN = 0.08            # not this far ahead of the second: ambiguous, nothing


def name_tokens(name: str) -> List[str]:
    text = "".join(_CYR.get(ch, ch) for ch in str(name or "").lower())
    text = re.sub(r"['`ʻʼ‘’´]", "", text)
    out = []
    for tok in re.sub(r"[^a-z0-9]+", " ", text).split():
        if tok in _PATRONYMIC or (len(tok) > 6 and tok.endswith(("vich", "vna"))):
            continue
        tok = tok.replace("x", "h").replace("q", "k")
        tok = re.sub(r"yev(a?)$", r"ev\1", tok)
        out.append(re.sub(r"(.)\1+", r"\1", tok))
    return out


def name_score(device: List[str], employee: List[str]) -> float:
    """0..1: how well each word on the device matches the closest word of the employee's name."""
    if not device or not employee:
        return 0.0
    free = list(employee)
    total = 0.0
    for tok in sorted(device, key=len, reverse=True):
        best_i, best = -1, 0.0
        for i, cand in enumerate(free):
            score = 1.0 if tok == cand else SequenceMatcher(None, tok, cand).ratio()
            if score > best:
                best_i, best = i, score
        if best_i >= 0:
            free.pop(best_i)
        total += best
    return total / len(device) * (0.9 + 0.1 * min(1.0, len(device) / len(employee)))


def _candidates() -> List[Tuple[int, List[List[str]]]]:
    """(profile id, [tokens of each of their names]) of the people at work: the HR name and the staff list's."""
    out = []
    for p in EmployeeProfile.objects.filter(status__in=ACTIVE).select_related("employee"):
        names = [name_tokens(p.full_name)]
        staff = getattr(p.employee, "full_name", "") if p.employee_id else ""
        if staff:
            names.append(name_tokens(staff))
        names = [t for t in names if t]
        if names:
            out.append((p.id, names))
    return out


def suggest(name: str, candidates: Optional[List[Tuple[int, List[List[str]]]]] = None) -> Optional[dict]:
    """{"employee_id", "score", "sure"} — only a confident and unambiguous match; None otherwise."""
    tokens = name_tokens(name)
    cands = _candidates() if candidates is None else candidates
    if not tokens or not cands:
        return None
    scored = sorted(((max(name_score(tokens, t) for t in names), pid) for pid, names in cands), reverse=True)
    best, employee_id = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    if best >= SUGGEST_MIN and best - second >= SUGGEST_MARGIN:
        return {"employee_id": employee_id, "score": round(best, 2), "sure": best >= SURE_MIN and len(tokens) >= 2}
    return None


# ------------------------------------------------------------------ who is it
def find_by_phone(phone: Any) -> Optional[EmployeeProfile]:
    """The one employee with this phone (last 9 digits); two or more → nobody (never a wrong person)."""
    key = _digits(phone)
    if len(key) < 9:
        return None
    found = [p for p in EmployeeProfile.objects.select_related("employee").filter(employee__phone__isnull=False)
             if _digits(p.employee.phone) == key]
    return found[0] if len(found) == 1 else None


def _user(timepay_id: str, name: str, phone: str) -> TimePayUser:
    tp, made = TimePayUser.objects.get_or_create(timepay_id=timepay_id, defaults={"full_name": name, "phone": phone})
    if not made:
        changed = []
        if name and name != tp.full_name:
            tp.full_name = name
            changed.append("full_name")
        if phone and phone != tp.phone:
            tp.phone = phone
            changed.append("phone")
        if changed:
            tp.save(update_fields=changed + ["updated_at"])
    return tp


class _Matcher:
    """Auto-matching for one batch: the people's names read once."""

    def __init__(self) -> None:
        self._cands: Optional[List[Tuple[int, List[List[str]]]]] = None

    def cands(self) -> List[Tuple[int, List[List[str]]]]:
        if self._cands is None:
            self._cands = _candidates()
        return self._cands

    def resolve(self, tp: TimePayUser) -> Set[Tuple[int, date]]:
        """Links `tp` by phone, else by name, when it has no employee and the owner never said «nobody». Returns the
        days to rebuild."""
        if tp.employee_id or tp.matched_by == TimePayMatch.MANUAL:
            return set()
        emp = find_by_phone(tp.phone)
        how = TimePayMatch.PHONE
        if emp is None:
            match = suggest(tp.full_name, self.cands())
            if not match or not match["sure"]:
                return set()
            if TimePayUser.objects.filter(employee_id=match["employee_id"]).exists():
                return set()            # two people of one name must not land on one employee quietly
            emp = EmployeeProfile.objects.filter(id=match["employee_id"]).first()
            how = TimePayMatch.NAME
            if emp is None:
                return set()
        log.info("TimePay: user %s matched to employee %s (%s)", tp.timepay_id, emp.id, how)
        return _set_employee(tp, emp, how)


def _set_employee(tp: TimePayUser, emp: Optional[EmployeeProfile], how: str) -> Set[Tuple[int, date]]:
    """tp → emp (None: nobody); every pass of tp follows; the days of the old and the new employee to rebuild."""
    days: Set[Tuple[int, date]] = set()
    events = TimePayEvent.objects.filter(timepay_id=tp.timepay_id, work_date__isnull=False)
    for emp_id, day in events.exclude(employee__isnull=True).values_list("employee_id", "work_date").distinct():
        days.add((emp_id, day))                       # the previous employee's days lose these passes
    tp.employee = emp
    tp.matched_by = how
    tp.save(update_fields=["employee", "matched_by", "updated_at"])
    if emp is not None:
        events.update(employee=emp, reason="")
        days |= {(emp.id, d) for d in events.values_list("work_date", flat=True).distinct()}
    else:
        events.update(employee=None, reason=UNMATCHED)
    return days


# ------------------------------------------------------------------ the day's session
def _aware(day: str, clock: str) -> datetime:
    t = time.fromisoformat(clock)
    return datetime.combine(date.fromisoformat(day), t).replace(tzinfo=svc.zone(svc.company_zone_name()))


def apply_day(emp: EmployeeProfile, day: date) -> Optional[str]:
    """The day's TURNIKET session from its passes, and the record from it. Returns what happened, None = nothing."""
    from .checkin import auto_close
    if AttendanceCorrection.objects.filter(employee=emp, work_date=day, status=RecordStatus.APPROVED).exists():
        return None                                   # HR decided this day: the turnstile does not overwrite it
    auto_close(emp)                                   # a session nobody closed on an earlier day: closed first
    tz = svc.zone_name_for(emp)
    with transaction.atomic():
        emp = EmployeeProfile.objects.select_for_update(of=("self",)).select_related("office", "work_schedule").get(id=emp.id)
        evs = list(TimePayEvent.objects.filter(employee=emp, work_date=day, at__isnull=False).order_by("at", "id"))
        mine = list(AttendanceSession.objects.select_for_update()
                    .filter(employee=emp, work_date=day, source=SessionSource.TURNIKET).order_by("clock_in_at", "id"))
        if not evs:
            if not mine:
                return None
            svc._payroll_reads(day)
            AttendanceSession.objects.filter(id__in=[s.id for s in mine]).delete()
            if AttendanceSession.objects.filter(employee=emp, work_date=day).exists():
                svc.rebuild_record(emp, day, tz)
            else:
                AttendanceRecord.objects.filter(employee=emp, work_date=day, adjustments__isnull=True).delete()
            svc.journal(emp, "turniket_removed", "TimePay", day=day.isoformat())
            return "removed"
        first_in = next((e for e in evs if e.direction != "out"), None)
        last_out = evs[-1] if evs[-1].direction == "out" else None
        only_out = first_in is None
        cin = (first_in or last_out).at
        cout = last_out.at if last_out else None
        keep = mine[0] if mine else None
        if cout is None:
            if keep is not None and keep.auto_closed and keep.clock_in_at == cin and keep.clock_out_at is not None:
                cout = keep.clock_out_at              # closed at the scheduled end already: not opened again
            else:
                others = AttendanceSession.objects.filter(employee=emp, clock_out_at__isnull=True)
                if keep is not None:
                    others = others.exclude(id=keep.id)
                if others.exists():
                    cout = cin                        # open elsewhere (the Mini App): never two open sessions
        in_place = (first_in or last_out).branch_name
        out_place = last_out.branch_name if last_out else ""
        if (keep is not None and len(mine) == 1 and keep.clock_in_at == cin and keep.clock_out_at == cout
                and keep.clock_in_place == in_place and keep.clock_out_place == out_place):
            return None                               # nothing new: the same pull twice writes nothing
        svc._payroll_reads(day)
        note = NOTE + (" — faqat chiqish, kelish vaqti nomaʼlum" if only_out else "")
        if keep is None:
            keep = AttendanceSession(employee=emp, work_date=day, source=SessionSource.TURNIKET)
        keep.clock_in_at, keep.clock_out_at = cin, cout
        keep.clock_in_place, keep.clock_out_place = in_place, out_place
        keep.auto_closed = bool(keep.auto_closed and cout is not None and last_out is None)
        keep.note = note
        keep.save()
        if len(mine) > 1:
            AttendanceSession.objects.filter(id__in=[s.id for s in mine[1:]]).delete()
        record = svc.rebuild_record(emp, day, tz)
        if only_out and record.kind == RecordKind.LATE and not AttendanceSession.objects.filter(
                employee=emp, work_date=day).exclude(source=SessionSource.TURNIKET).exists():
            AttendanceRecord.objects.filter(id=record.id).update(kind=RecordKind.ON_TIME)   # coming unknown: never late
        late = 0 if only_out else svc.late_minutes(emp, cin, tz)
        svc.journal(emp, "turniket", "TimePay", session=keep.id, day=day.isoformat(), clockIn=svc.hhmm(cin, tz),
                    clockOut=svc.hhmm(cout, tz) if last_out else None, lateMin=late, onlyOut=only_out)
    auto_close(emp)                                   # a past day left open: shut at its scheduled end
    return "written"


# ------------------------------------------------------------------ the pipeline
def _raw_key(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return "raw:" + hashlib.sha256(text.encode()).hexdigest()


def _jsonable(payload: Any) -> Any:
    try:
        return json.loads(json.dumps(payload, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return {"unreadable": str(payload)[:2000]}


def ingest(payloads: Iterable[Any], via: str = "pull") -> dict:
    """Webhook-shaped events → raw passes, matched people, their days. Never raises for one bad event."""
    stats = {"received": 0, "new": 0, "duplicate": 0, "matched": 0, "unmatched": 0, "unreadable": 0, "days": 0,
             "errors": 0}
    matcher = _Matcher()
    users: Dict[str, TimePayUser] = {}
    days: Set[Tuple[int, date]] = set()
    for payload in payloads:
        stats["received"] += 1
        try:
            evt = parse_event(payload)
            if evt is None:
                _, made = TimePayEvent.objects.get_or_create(
                    key=_raw_key(payload), defaults={"via": via, "reason": UNREADABLE, "raw": _jsonable(payload)})
                stats["unreadable" if made else "duplicate"] += 1
                continue
            tp = users.get(evt["timepay_id"])
            if tp is None:
                tp = _user(evt["timepay_id"], evt["name"], evt["phone"])
                days |= matcher.resolve(tp)
                users[evt["timepay_id"]] = tp
            key = f"{evt['timepay_id']}|{evt['day']}|{evt['clock']}"
            row, made = TimePayEvent.objects.get_or_create(key=key, defaults={
                "timepay_id": evt["timepay_id"], "employee_id": tp.employee_id, "work_date": date.fromisoformat(evt["day"]),
                "at": _aware(evt["day"], evt["clock"]), "direction": evt["direction"], "full_name": evt["name"],
                "branch_name": evt["branch"], "mode": evt["mode"], "via": via,
                "reason": "" if tp.employee_id else UNMATCHED, "raw": _jsonable(payload)})
            if not made:
                stats["duplicate"] += 1
                if row.employee_id is None and tp.employee_id:       # a pass from before the mapping
                    TimePayEvent.objects.filter(id=row.id).update(employee_id=tp.employee_id, reason="")
                    days.add((tp.employee_id, row.work_date))
                continue
            stats["new"] += 1
            if tp.employee_id:
                stats["matched"] += 1
                days.add((tp.employee_id, row.work_date))
            else:
                stats["unmatched"] += 1
        except Exception as exc:  # noqa: BLE001 — one event never stops the rest; it is kept raw when it can be
            stats["errors"] += 1
            log.warning("TimePay: event not taken (%s)", type(exc).__name__)
            try:
                TimePayEvent.objects.get_or_create(key=_raw_key(payload), defaults={
                    "via": via, "reason": f"xato: {type(exc).__name__}"[:200], "raw": _jsonable(payload)})
            except Exception:  # noqa: BLE001
                pass
    stats["days"] = rebuild_days(days)
    return stats


def rebuild_days(days: Iterable[Tuple[int, date]]) -> int:
    days = set(days)
    done = 0
    people = {p.id: p for p in EmployeeProfile.objects.filter(id__in={e for e, _ in days})}
    for emp_id, day in sorted(days, key=lambda x: (x[0], x[1])):
        emp = people.get(emp_id)
        if emp is None or day is None:
            continue
        try:
            if apply_day(emp, day):
                done += 1
        except Exception as exc:  # noqa: BLE001 — one person's day never stops the others
            log.warning("TimePay: day %s of employee %s not rebuilt (%s)", day, emp_id, type(exc).__name__)
    return done


# ------------------------------------------------------------------ mapping by hand (the CLI)
def link(timepay_id: str, employee: Optional[EmployeeProfile]) -> dict:
    """The owner's mapping: `employee` None = «nobody» (never matched automatically again)."""
    tp = TimePayUser.objects.filter(timepay_id=str(timepay_id).strip()).first()
    if tp is None:
        raise LookupError(f"no TimePay user {timepay_id}")
    days = _set_employee(tp, employee, TimePayMatch.MANUAL)
    return {"timepay_id": tp.timepay_id, "employee_id": employee.id if employee else None, "days": rebuild_days(days)}


def forget_manual(timepay_id: str) -> dict:
    """Undo «nobody»/a hand mapping: back to automatic matching (tried at once)."""
    tp = TimePayUser.objects.filter(timepay_id=str(timepay_id).strip()).first()
    if tp is None:
        raise LookupError(f"no TimePay user {timepay_id}")
    days = _set_employee(tp, None, TimePayMatch.NONE)
    tp.refresh_from_db()
    days |= _Matcher().resolve(tp)
    tp.refresh_from_db()
    return {"timepay_id": tp.timepay_id, "employee_id": tp.employee_id, "days": rebuild_days(days)}


def rematch() -> dict:
    """Automatic matching again for every TimePay user without an employee (after new people joined HR)."""
    matcher = _Matcher()
    days: Set[Tuple[int, date]] = set()
    linked = 0
    for tp in TimePayUser.objects.filter(employee__isnull=True).exclude(matched_by=TimePayMatch.MANUAL):
        got = matcher.resolve(tp)
        tp.refresh_from_db()
        if tp.employee_id:
            linked += 1
        days |= got
    return {"linked": linked, "days": rebuild_days(days)}


# ------------------------------------------------------------------ TimePay API (pull)
class TimePayError(RuntimeError):
    pass


def _api(path: str, **params: Any) -> Any:
    token = api_token()
    if not token:
        raise TimePayError("TIMEPAY_API_TOKEN is empty")
    query = urlencode({k: v for k, v in params.items() if v not in (None, "")})
    url = f"{api_base()}/{path.lstrip('/')}" + (f"?{query}" if query else "")
    req = Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                "User-Agent": "hrapp/1.0 (HR attendance)"})
    try:
        with urlopen(req, timeout=API_TIMEOUT) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as exc:
        if exc.code == 401:
            raise TimePayError("TimePay: token not accepted (401)") from None
        if exc.code == 403:
            raise TimePayError("TimePay: no permission (403): the token needs read_checkinout, read_employee") from None
        if exc.code == 429:
            raise TimePayError("TimePay: rate limit (429), next round tries again") from None
        raise TimePayError(f"TimePay: HTTP {exc.code}") from None
    except TimePayError:
        raise
    except Exception as exc:  # noqa: BLE001 — never the URL or the token in the message
        raise TimePayError(f"TimePay: request failed ({type(exc).__name__})") from None


def _pages(path: str, **params: Any) -> List[dict]:
    out: List[dict] = []
    offset = 0
    for _ in range(MAX_PAGES):
        d = _api(path, limit=PAGE, offset=offset, **params)
        if isinstance(d, list):
            out.extend(x for x in d if isinstance(x, dict))
            break
        part = (d.get("results") or d.get("items") or []) if isinstance(d, dict) else []
        out.extend(x for x in part if isinstance(x, dict))
        if len(part) < PAGE or not d.get("next"):
            break
        offset += PAGE
    return out


_PHONES: Dict[str, Any] = {"at": 0.0, "map": {}}


def employee_phones(refresh: bool = False) -> Dict[str, str]:
    """TimePay user id → phone, from /employees/ (kept PHONES_TTL); {} or the last map when it cannot be read."""
    if not refresh and _PHONES["map"] and _time.time() - _PHONES["at"] < PHONES_TTL:
        return _PHONES["map"]
    try:
        rows = _pages("employees/")
    except TimePayError as exc:
        log.warning("TimePay: employees not read: %s", exc)
        return _PHONES["map"]
    found = {str(x["id"]): str(x.get("phone_number") or "").strip() for x in rows if x.get("id") and x.get("phone_number")}
    _PHONES.update(at=_time.time(), map=found)
    return found


def _phone_lookup() -> Callable[[str], str]:
    """Phones only for users not matched yet (one /employees/ read per PHONES_TTL, and only then)."""
    linked = set(TimePayUser.objects.filter(employee__isnull=False).values_list("timepay_id", flat=True))
    state: Dict[str, Any] = {}

    def look(user_id: str) -> str:
        if user_id in linked:
            return ""
        if "map" not in state:
            state["map"] = employee_phones()
        return state["map"].get(user_id, "")
    return look


def sync(day: Optional[date] = None) -> dict:
    """One day's passes from the TimePay API into attendance (default: today on the company's clock). Journaled."""
    day = day or svc.today_in(svc.company_zone_name())
    out: Dict[str, Any] = {"ok": False, "day": day.isoformat()}
    if not api_token():
        out["error"] = "TIMEPAY_API_TOKEN is empty"
        return out
    try:
        records = _pages("checkinouts/", date=day.isoformat())
    except TimePayError as exc:
        out["error"] = str(exc)
        _journal_sync(out)
        return out
    look = _phone_lookup()
    payloads, skipped = [], 0
    for rec in records:
        p = api_to_payload(rec, look)
        if p is None:
            skipped += 1
        else:
            payloads.append(p)
    out.update(ok=True, total=len(records), skipped=skipped, **ingest(payloads, via="pull"))
    _journal_sync(out)
    log.info("TimePay: %s — %s rows, %s new, %s matched, %s unmatched", day, len(records), out["new"], out["matched"],
             out["unmatched"])
    return out


def _journal_sync(out: dict) -> None:
    try:
        svc.journal(None, SYNC_EVENT, "system", **{k: v for k, v in out.items() if k != "received"})
    except Exception:  # noqa: BLE001 — the pull's result is never lost for want of a journal line
        pass


def slot(now: datetime) -> Optional[str]:
    """This minute's pull slot ("YYYY-MM-DD#n"), or None when no pull is due now (no token, off, not on the grid)."""
    every = sync_minutes()
    if not every or not api_token():
        return None
    minute = now.hour * 60 + now.minute
    if minute % every:
        return None
    return f"{now.date().isoformat()}#{minute // every}"


def scheduled(now: datetime) -> List[dict]:
    """The scheduler's turn (now on the company's clock), its slot already claimed: today, and in the first hour of a
    day also yesterday (its last passes after the last round)."""
    days = [now.date()]
    if now.hour == 0:
        days.insert(0, now.date() - timedelta(days=1))
    return [sync(d) for d in days]


# ------------------------------------------------------------------ status
def status() -> dict:
    today = svc.today_in(svc.company_zone_name())
    last = AttendanceJournal.objects.filter(event=SYNC_EVENT).order_by("-at").first()
    events = TimePayEvent.objects
    return {
        "apiToken": bool(api_token()),
        "webhookToken": bool(webhook_token()),
        "apiBase": api_base(),
        "syncMinutes": sync_minutes(),
        "lastSync": {"at": last.at.isoformat(), **(last.detail or {})} if last else None,
        "today": today.isoformat(),
        "eventsToday": events.filter(work_date=today).count(),
        "matchedToday": events.filter(work_date=today, employee__isnull=False).count(),
        "unmatchedToday": events.filter(work_date=today, employee__isnull=True).count(),
        "unmatched": events.filter(employee__isnull=True).count(),
        "events": events.count(),
        "users": TimePayUser.objects.count(),
        "usersMatched": TimePayUser.objects.filter(employee__isnull=False).count(),
        "usersUnmatched": TimePayUser.objects.filter(employee__isnull=True).exclude(matched_by=TimePayMatch.MANUAL).count(),
    }


# ------------------------------------------------------------------ webhook
def _given_token(request: HttpRequest) -> str:
    auth = request.headers.get("Authorization", "")
    if auth[:7].lower() == "bearer ":
        given = auth[7:].strip()
        if given:
            return given
    return request.headers.get("X-Api-Key", "").strip()


def token_ok(request: HttpRequest, expected: str) -> bool:
    given = _given_token(request)
    return bool(expected) and bool(given) and hmac.compare_digest(given.encode(), expected.encode())


def _ok(**extra: Any) -> JsonResponse:
    return JsonResponse({"status": "success", "message": "Attendance recorded", **extra}, status=200)


@csrf_exempt
@accepts_upload(WEBHOOK_BODY_LIMIT)          # any Content-Type: TimePay's request is answered 200 whatever it sent
def webhook(request: HttpRequest) -> HttpResponse:
    """POST /api/webhook/timepay — no session, no CSRF: the token is the check. Off (404) without TIMEPAY_TOKEN;
    otherwise always 200, and only a request with the right token is taken."""
    expected = webhook_token()
    if not expected:
        return JsonResponse({"error": "not found"}, status=404)
    if request.method != "POST":
        return _ok(taken=0)
    if not token_ok(request, expected):
        log.warning("TimePay webhook: wrong or missing token — ignored")
        return _ok(taken=0)
    try:
        body = json.loads(request.body.decode("utf-8") or "null")
    except (UnicodeDecodeError, ValueError):
        body = None
    if body is None:
        return _ok(taken=0)
    events = body if isinstance(body, list) else [body]
    try:
        stats = ingest(events, via="webhook")
    except Exception as exc:  # noqa: BLE001 — still 200: TimePay must not resend in a loop
        log.warning("TimePay webhook: %s", type(exc).__name__)
        return _ok(taken=0)
    return _ok(taken=stats["new"])
