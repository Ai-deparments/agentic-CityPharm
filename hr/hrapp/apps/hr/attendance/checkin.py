"""Check-in and check-out from the HR bot's Telegram Mini App (owner 20.11), and what the app shows: one's own day and
month (with the payroll sheet's own numbers), correction requests, and for HR the «Bugun» board and the requests to
decide. The views (tma.py) only check who is asking; every rule is here.

Rules, each in code:
- the time of a mark is the server's (`services.now_utc`, the company's clock), never the phone's;
- a mark is accepted only at the person's branch when the branch has a point and a radius (Settings → Davomat →
  Joylashuvlar: an AttendanceLocation of their office with geofencing on): distance ≤ radius and the phone's accuracy ≤
  radius, else refused with the distance in words; policy ALLOW_WITH_NOTE keeps the mark with a note, ALLOW_ANYWHERE
  does not ask. Only the distance and the accuracy are kept, never the position;
- late is counted from the person's own schedule (WorkSchedule, else the settings' `late_after`): services.schedule_of;
- one open session at a time (the table's unique rule; the employee's row is locked while marking): a second «Keldim»
  is refused with the time of the first, «Ketdim» without «Keldim» too;
- a session nobody closed is closed at the scheduled end, `auto_close_hours` after it (or on any later day), marked
  `auto_closed` and noted on the day's record;
- «belgilashni unutdim»: the person asks with times and a reason; HR (never the person themself: decides_for) approves —
  the day's sessions are rewritten from it, source MANUAL, and the record is APPROVED — or rejects with a note;
- a selfie at «Keldim» and «Ketdim» while the settings ask for it (`photo_required`, on by default; owner 21.11): the
  phone sends one JPEG (made smaller on the phone, about 1280 px) with the mark, checked here (a real JPEG, at most
  PHOTO_MAX bytes) and kept as a file in the company's HR files (`files.keep`, never in the database, never in the
  repository); the session holds only its stored name. Without it nothing is marked (400 `photo_required`);
- a day off (the person's schedule, holidays) is never late, whatever the hour (services.late_minutes);
- every mark, refusal, auto-close and decision goes to the attendance journal (AttendanceJournal) — the photo only as
  "there was one", never the photo itself;
- every change marks the payroll periods holding that day stale (services._payroll_reads), and the payroll sheet reads
  the same AttendanceRecord rows: an absent day is «Kelmagan» there.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import math
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple

from django.db import IntegrityError, transaction
from django.db.models import Q

from hrapp.apps.hr import files
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile

from . import services as svc
from .models import (AttendanceCorrection, AttendanceLocation, AttendanceRecord, AttendanceSession, CorrectionKind,
                     LocationPolicy, RecordKind, RecordStatus, SessionSource)

WEEKDAYS_UZ = ("Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya")
MONTHS_UZ = ("Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr")
REASON_MAX = 300
PHOTO_MAX = 3 * 1024 * 1024                 # the photo's bytes; the phone sends ~1280 px JPEG, a few hundred KB
PHOTO_BODY_LIMIT = PHOTO_MAX * 4 // 3 + 64 * 1024     # that photo as base64 in the JSON, and the rest of the body
JPEG = b"\xff\xd8\xff"
ACTIVE = ("ACTIVE", "PROBATION", "ON_LEAVE", "ONBOARDING", "OFFBOARDING")


# ------------------------------------------------------------------ small helpers
def _tz(employee: EmployeeProfile) -> str:
    return svc.zone_name_for(employee)


def _local(moment: Optional[datetime], tz: str) -> Optional[str]:
    return svc.hhmm(moment, tz)


def _at(day: date, clock: time, tz: str) -> datetime:
    return datetime.combine(day, clock).replace(tzinfo=svc.zone(tz))


def _fmt_distance(meters: int) -> str:
    if meters >= 1000:
        return f"{meters / 1000:.1f}".replace(".", ",") + " km"
    return f"{meters} m"


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    """Great-circle distance in whole meters (haversine, the Earth as a 6 371 km sphere)."""
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return int(round(2 * r * math.asin(min(1.0, math.sqrt(a)))))


def employee_json(e: EmployeeProfile) -> dict:
    return {"id": e.id, "name": e.full_name, "office": e.office.name if e.office_id else "",
            "job": e.job_title.name if e.job_title_id else ""}


def _employee(employee_id: int) -> EmployeeProfile:
    return EmployeeProfile.objects.select_related("office", "work_schedule", "job_title").get(id=employee_id)


# ------------------------------------------------------------------ where: the branch's geofence
def branch_points(employee: EmployeeProfile) -> List[AttendanceLocation]:
    """The places of the person's office that check a position (geofencing on, a point set)."""
    if not employee.office_id:
        return []
    return list(AttendanceLocation.objects.filter(office_id=employee.office_id, deleted_at__isnull=True, geofencing=True,
                                                  latitude__isnull=False, longitude__isnull=False).order_by("id"))


def geofence_json(employee: EmployeeProfile) -> dict:
    points = branch_points(employee)
    strict = [p for p in points if p.policy != LocationPolicy.ALLOW_ANYWHERE]
    if not strict:
        return {"required": False, "branch": employee.office.name if employee.office_id else None, "radiusM": None}
    return {"required": True, "branch": strict[0].name, "radiusM": int(strict[0].radius_km * 1000)}


def _number(value: Any) -> Optional[float]:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def place_check(employee: EmployeeProfile, body: dict) -> Tuple[Optional[AttendanceLocation], Optional[int], Optional[int], Optional[str]]:
    """(the place, distance m, accuracy m, a note) for a mark sent with {lat, lon, accuracy}; raises the refusal the
    person reads. No checking place for the office: accepted as is (no distance kept)."""
    points = [p for p in branch_points(employee) if p.policy != LocationPolicy.ALLOW_ANYWHERE]
    if not points:
        loose = branch_points(employee)
        return (loose[0] if loose else None), None, None, None
    lat, lon, acc = _number(body.get("lat")), _number(body.get("lon")), _number(body.get("accuracy"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HrError("Joylashuvingiz kelmadi. Telegramga joylashuvga ruxsat bering va qayta bosing.", "location_required", 400)
    accuracy = int(round(acc)) if acc is not None and acc >= 0 else None
    best: Optional[Tuple[int, AttendanceLocation]] = None
    for p in points:
        d = distance_m(lat, lon, float(p.latitude), float(p.longitude))
        if best is None or d < best[0]:
            best = (d, p)
    assert best is not None
    dist, place = best
    radius = int(place.radius_km * 1000)
    if dist <= radius and (accuracy is None or accuracy <= radius):
        return place, dist, accuracy, None
    if place.policy == LocationPolicy.ALLOW_WITH_NOTE:
        return place, dist, accuracy, f"filialdan tashqarida: {_fmt_distance(dist)}"
    if dist <= radius:          # inside, but the phone is not sure enough
        raise _refuse_accuracy(accuracy or 0, radius)
    raise _Outside(dist, radius, place.name)


def _refuse_accuracy(accuracy: int, radius: int) -> HrError:
    return HrError(f"Telefon joylashuvni aniq bilmayapti (±{_fmt_distance(accuracy)}, kerak: {_fmt_distance(radius)} gacha). "
                   "GPS ni yoqib, ochiqroq joyda qayta bosing.", "accuracy", 400)


class _Outside(HrError):
    def __init__(self, dist: int, radius: int, branch: str):
        super().__init__(f"Siz «{branch}» filialidan {_fmt_distance(dist)} uzoqdasiz. Belgilash faqat filial yonida "
                         f"({_fmt_distance(radius)} ichida) mumkin.", "outside", 403)
        self.extra = {"distanceM": dist, "radiusM": radius, "branch": branch}


# ------------------------------------------------------------------ the selfie
def photo_required() -> bool:
    return bool(svc.settings().photo_required)


def read_photo(body: dict, required: bool) -> Optional[bytes]:
    """The JPEG sent with a mark (`photo`: base64, a `data:image/jpeg;base64,` prefix allowed), or None when none was
    sent and none is required; raises the refusal the person reads."""
    raw = body.get("photo")
    if raw in (None, ""):
        if required:
            raise HrError("Selfi kerak: «Keldim» va «Ketdim» faqat old kameradan olingan rasm bilan belgilanadi.",
                          "photo_required", 400)
        return None
    text = str(raw)
    if text.startswith("data:"):
        head, _, text = text.partition(",")
        if not head.startswith("data:image/jpeg;base64"):
            raise HrError("Rasm JPEG boʻlsin. Qayta suratga oling.", "photo_invalid", 400)
    if len(text) > PHOTO_MAX * 4 // 3 + 8:
        raise HrError("Rasm juda katta. Qayta suratga oling.", "photo_too_big", 413)
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise HrError("Rasm buzilgan. Qayta suratga oling.", "photo_invalid", 400) from None
    if len(data) > PHOTO_MAX:
        raise HrError("Rasm juda katta. Qayta suratga oling.", "photo_too_big", 413)
    if len(data) < 64 or not data.startswith(JPEG):
        raise HrError("Rasm buzilgan. Qayta suratga oling.", "photo_invalid", 400)
    return data


def _keep_photo(employee: EmployeeProfile, side: str, data: Optional[bytes]) -> str:
    """Writes the photo under the HR files folder and returns its stored name ("" without a photo). The name is the
    server's: who, which side and the bytes' hash — never anything the phone sent."""
    if not data:
        return ""
    name = f"attphoto-{employee.id}-{side}-{hashlib.sha256(data).hexdigest()[:20]}.jpg"
    files.keep(name, [data])
    return name


def photo_path(session: AttendanceSession, side: str):
    """The file of a session's photo (side "in" | "out"), or HrError 404."""
    name = session.in_photo if side == "in" else session.out_photo if side == "out" else ""
    return files.path_of(name)


# ------------------------------------------------------------------ auto-close
def auto_close(employee: Optional[EmployeeProfile] = None) -> int:
    """Closes every session nobody closed: on a past day, or `auto_close_hours` after today's scheduled end — at the
    scheduled end (never before the check-in), marked auto_closed, noted on the record, journaled. Returns how many."""
    conf = svc.settings()
    hours = int(conf.auto_close_hours or 0)
    now = svc.now_utc()
    qs = AttendanceSession.objects.filter(clock_out_at__isnull=True).select_related("employee", "employee__office",
                                                                                   "employee__work_schedule")
    if employee is not None:
        qs = qs.filter(employee=employee)
    done = 0
    for s in qs:
        emp = s.employee
        tz = svc.zone_name_for(emp, s.clock_in_location)
        end = _at(s.work_date, svc.schedule_of(emp)[1], tz)
        today = now.astimezone(svc.zone(tz)).date()
        if not (s.work_date < today or now >= end + timedelta(hours=hours)):
            continue
        with transaction.atomic():
            fresh = AttendanceSession.objects.select_for_update().filter(id=s.id, clock_out_at__isnull=True).first()
            if fresh is None:
                continue
            svc._payroll_reads(s.work_date)
            fresh.clock_out_at = max(end, fresh.clock_in_at)
            fresh.auto_closed = True
            fresh.note = "Ketish belgilanmagan — ish vaqti oxirida avtomatik yopildi"
            fresh.save(update_fields=["clock_out_at", "auto_closed", "note"])
            svc.rebuild_record(emp, s.work_date, tz, note="ketish belgilanmagan (avto)")
            svc.journal(emp, "auto_closed", "system", session=fresh.id, day=s.work_date.isoformat())
        done += 1
    return done


# ------------------------------------------------------------------ marks
def _locked(employee: EmployeeProfile) -> EmployeeProfile:
    """The employee's row locked for the mark: two taps at once are taken one after the other."""
    return EmployeeProfile.objects.select_for_update(of=("self",)).select_related("office", "work_schedule", "job_title").get(id=employee.id)


def check_in(employee: EmployeeProfile, body: dict, via: str = "TMA") -> dict:
    auto_close(employee)
    photo = read_photo(body, photo_required())          # before anything: no photo, no mark (and no journal line)
    try:
        place, dist, acc, note = place_check(employee, body)
    except _Outside as exc:
        svc.journal(employee, "refused_outside", employee.full_name, via=via, distanceM=exc.extra["distanceM"],
                    radiusM=exc.extra["radiusM"])
        raise
    tz = svc.zone_name_for(employee, place)
    stored = ""
    try:
        with transaction.atomic():
            emp = _locked(employee)
            open_one = svc.open_session(emp)
            if open_one is not None:
                raise HrError(f"Siz allaqachon {svc.hhmm(open_one.clock_in_at, tz)} da «Keldim» bosgansiz.", "already_in", 409)
            moment = svc.now_utc()
            day = moment.astimezone(svc.zone(tz)).date()
            svc._payroll_reads(day)
            stored = _keep_photo(emp, "in", photo)
            s = AttendanceSession.objects.create(employee=emp, work_date=day, clock_in_at=moment, clock_in_location=place,
                                                 clock_in_place=place.name if place else "", device="MOBILE",
                                                 source=SessionSource.TELEGRAM, in_distance_m=dist, in_accuracy_m=acc,
                                                 note=note, in_photo=stored)
            svc.rebuild_record(emp, day, tz)
            svc.journal(emp, "check_in", emp.full_name, via=via, session=s.id, distanceM=dist, accuracyM=acc,
                        lateMin=svc.late_minutes(emp, moment, tz), outside=bool(note), photo=bool(stored))
    except IntegrityError:                          # the unique open-session rule: a second tap in the same instant
        files.forget(stored)
        raise HrError("Siz allaqachon «Keldim» bosgansiz.", "already_in", 409) from None
    except BaseException:
        files.forget(stored)
        raise
    return today_json(employee)


def check_out(employee: EmployeeProfile, body: dict, via: str = "TMA") -> dict:
    auto_close(employee)
    if svc.open_session(employee) is None:
        raise HrError("Avval «Keldim» bosing: bugun ochiq belgi yoʻq.", "not_in", 409)
    photo = read_photo(body, photo_required())
    try:
        place, dist, acc, note = place_check(employee, body)
    except _Outside as exc:
        svc.journal(employee, "refused_outside", employee.full_name, via=via, distanceM=exc.extra["distanceM"],
                    radiusM=exc.extra["radiusM"], out=True)
        raise
    stored = ""
    try:
        with transaction.atomic():
            emp = _locked(employee)
            s = AttendanceSession.objects.select_for_update().filter(employee=emp, clock_out_at__isnull=True).first()
            if s is None:
                raise HrError("Avval «Keldim» bosing: bugun ochiq belgi yoʻq.", "not_in", 409)
            tz = svc.zone_name_for(emp, s.clock_in_location)
            svc._payroll_reads(s.work_date)
            stored = _keep_photo(emp, "out", photo)
            s.clock_out_at = max(svc.now_utc(), s.clock_in_at)
            s.clock_out_location = place or s.clock_in_location
            s.clock_out_place = (place.name if place else "") or s.clock_in_place
            s.out_distance_m, s.out_accuracy_m = dist, acc
            s.out_photo = stored
            if note:
                s.note = "; ".join(x for x in (s.note, note) if x)
            s.save(update_fields=["clock_out_at", "clock_out_location", "clock_out_place", "out_distance_m", "out_accuracy_m",
                                  "note", "out_photo"])
            svc.rebuild_record(emp, s.work_date, tz)
            svc.journal(emp, "check_out", emp.full_name, via=via, session=s.id, distanceM=dist, accuracyM=acc,
                        photo=bool(stored))
    except BaseException:
        files.forget(stored)
        raise
    return today_json(employee)


# ------------------------------------------------------------------ what the person sees
def _sessions_of(employee: EmployeeProfile, day: date) -> List[AttendanceSession]:
    return list(AttendanceSession.objects.filter(employee=employee, work_date=day).order_by("clock_in_at"))


def _worked(sessions: List[AttendanceSession], now: datetime) -> int:
    total = 0
    for s in sessions:
        end = s.clock_out_at or now
        total += max(0, int((end - s.clock_in_at).total_seconds() // 60))
    return total


def _is_workday(employee: EmployeeProfile, day: date) -> bool:
    from hrapp.apps.hr.payroll import sheet
    return day in sheet._workdays(employee, day.replace(day=1), sheet._holidays(day.replace(day=1)))


def today_json(employee: EmployeeProfile) -> dict:
    employee = _employee(employee.id)
    auto_close(employee)
    tz = _tz(employee)
    now = svc.now_utc()
    day = now.astimezone(svc.zone(tz)).date()
    start, end, source = svc.schedule_of(employee)
    rows = _sessions_of(employee, day)
    open_one = next((s for s in rows if s.clock_out_at is None), None)
    state = "in" if open_one else ("out" if rows else "not_in")
    workday = _is_workday(employee, day)
    return {
        "date": day.isoformat(), "workday": workday, "photoRequired": photo_required(),
        "schedule": {"start": start.strftime("%H:%M"), "end": end.strftime("%H:%M"), "source": source},
        "state": state,
        "checkedInAt": rows[0].clock_in_at.isoformat() if rows else None,
        "checkedOutAt": rows[-1].clock_out_at.isoformat() if rows and state == "out" else None,
        "workedMin": _worked(rows, now),
        "lateMin": svc.late_minutes(employee, rows[0].clock_in_at, tz, workday) if rows else None,
        "sessions": [{"id": s.id, "in": _local(s.clock_in_at, tz), "out": _local(s.clock_out_at, tz), "autoClosed": s.auto_closed,
                      "place": s.clock_in_place or "", "photoIn": bool(s.in_photo), "photoOut": bool(s.out_photo)}
                     for s in rows],
        "geofence": geofence_json(employee),
    }


def sheet_numbers(employee: EmployeeProfile, month: date) -> Optional[dict]:
    """The person's row of the month's payroll sheet, by the sheet's own functions (build_inputs + compute; a closed
    month: its snapshot), so the Mini App and the sheet agree to the so'm."""
    from hrapp.apps.hr.payroll import sheet
    m = sheet._month_row(month)
    if m is not None and m.status == sheet.SheetMonthStatus.CLOSED:
        rows = [r for r in (m.snapshot or {}).get("rows") or [] if r.get("employeeId") == employee.id]
        custom, status = list((m.snapshot or {}).get("custom") or []), "CLOSED"
    else:
        if not sheet._employees(month).filter(id=employee.id).exists():
            return None
        rows, custom, status = sheet.build_inputs(month, people=[employee]), list(sheet.config().custom_columns), "OPEN"
    if not rows:
        return None
    v = sheet.compute(rows, custom)[0]["values"]
    return {"status": status, "oklad": v["oklad"], "ishKuni": v["ish_kuni"], "kelmagan": v["kelmagan"],
            "ushlanma": v["ushlanma"], "okladDavomat": v["oklad_davomat"]}


def parse_month(text: Optional[str], tz: str) -> date:
    if not text:
        return svc.today_in(tz).replace(day=1)
    try:
        y, m = str(text).split("-")[:2]
        return date(int(y), int(m), 1)
    except (ValueError, TypeError):
        raise HrError("month must be yyyy-MM", "validation", 400, {"month": "invalid"}) from None


def month_json(employee: EmployeeProfile, month: date) -> dict:
    """Every day of the month with its marks, and the summary counted by the payroll sheet's own rule: a working day
    (the person's schedule, holidays out) after the hire date that is ABSENT, or — while their attendance is kept that
    month — a past one without any record, is «Kelmagan»."""
    from hrapp.apps.hr.payroll import sheet
    employee = _employee(employee.id)
    tz = _tz(employee)
    today = svc.today_in(tz)
    end = sheet.month_end(month)
    workdays = set(sheet._workdays(employee, month, sheet._holidays(month)))
    hired = employee.hired_at or month
    records = {r.work_date: r for r in AttendanceRecord.objects.filter(employee=employee, work_date__gte=month, work_date__lte=end)
               .exclude(status=RecordStatus.REJECTED)}
    tracked = bool(records)
    by_day: Dict[date, List[AttendanceSession]] = {}
    for s in AttendanceSession.objects.filter(employee=employee, work_date__gte=month, work_date__lte=end).order_by("clock_in_at"):
        by_day.setdefault(s.work_date, []).append(s)
    corrections: Dict[date, str] = {}
    for c in AttendanceCorrection.objects.filter(employee=employee, work_date__gte=month, work_date__lte=end).order_by("created_at"):
        corrections[c.work_date] = c.status
    now = svc.now_utc()
    days, summary = [], {"workdays": 0, "came": 0, "late": 0, "lateMin": 0, "absent": 0, "autoClosed": 0}
    d = month
    while d <= end:
        rec = records.get(d)
        rows = by_day.get(d, [])
        employed = d >= hired
        if rec is not None:
            kind = rec.kind
        elif d > today:
            kind = "FUTURE"                               # a day still ahead (a workday or not): nothing to show yet
        elif d == today:
            kind = "TODAY" if d in workdays else "OFF"
        elif d not in workdays:
            kind = "OFF"
        elif not employed:
            kind = "NONE"
        else:
            kind = "ABSENT" if tracked else "NONE"
        late = svc.late_minutes(employee, rows[0].clock_in_at, tz, d in workdays) if rows else None
        auto = any(s.auto_closed for s in rows)
        if d in workdays and employed and d <= end:
            summary["workdays"] += 1
            if kind == "ABSENT" and (rec is not None or d < today):
                summary["absent"] += 1
        if kind in ("ON_TIME", "LATE"):
            summary["came"] += 1
        if kind == "LATE":
            summary["late"] += 1
            summary["lateMin"] += late or 0
        summary["autoClosed"] += 1 if auto else 0
        days.append({"date": d.isoformat(), "weekday": d.isoweekday(), "kind": kind,
                     "in": _local(rows[0].clock_in_at, tz) if rows else None,
                     "out": _local(rows[-1].clock_out_at, tz) if rows else None,
                     "workedMin": _worked(rows, now) if rows else (rec.logged_min if rec else 0),
                     "lateMin": late, "autoClosed": auto, "correction": corrections.get(d)})
        d += timedelta(days=1)
    return {"month": month.strftime("%Y-%m"), "label": f"{MONTHS_UZ[month.month - 1]} {month.year}",
            "employee": employee_json(employee), "days": days, "summary": summary,
            "sheet": sheet_numbers(employee, month)}


# ------------------------------------------------------------------ corrections («belgilashni unutdim»)
def correction_json(c: AttendanceCorrection) -> dict:
    e = c.employee
    return {"id": c.id, "date": c.work_date.isoformat(), "kind": c.kind,
            "clockIn": c.clock_in.strftime("%H:%M") if c.clock_in else None,
            "clockOut": c.clock_out.strftime("%H:%M") if c.clock_out else None,
            "reason": c.reason, "status": c.status, "createdAt": c.created_at.isoformat(),
            "decidedAt": c.decided_at.isoformat() if c.decided_at else None, "decidedBy": c.decided_by,
            "decisionNote": c.decision_note,
            "employee": {"id": e.id, "name": e.full_name, "office": e.office.name if e.office_id else ""}}


def _clock(text: Any, field: str) -> Optional[time]:
    if text in (None, ""):
        return None
    try:
        return datetime.strptime(str(text).strip(), "%H:%M").time()
    except ValueError:
        raise HrError("Vaqt SS:DD koʻrinishida boʻlsin (masalan 09:00).", "validation", 400, {field: "invalid"}) from None


def request_correction(employee: EmployeeProfile, body: dict) -> dict:
    tz = _tz(employee)
    day = svc.parse_day(body.get("date"), "date")
    today = svc.today_in(tz)
    if day > today:
        raise HrError("Kelajakdagi kun uchun soʻrov yuborib boʻlmaydi.", "validation", 400, {"date": "future"})
    window = svc.settings().edit_window_days
    if day < today - timedelta(days=window):
        raise HrError(f"{window} kundan eski kunni tuzatib boʻlmaydi.", "state", 409)
    kind = str(body.get("kind") or "").upper() or None
    cin, cout = _clock(body.get("clockIn"), "clockIn"), _clock(body.get("clockOut"), "clockOut")
    if kind is None:
        kind = CorrectionKind.FORGOT_IN if cin and not cout else CorrectionKind.FORGOT_OUT if cout and not cin else CorrectionKind.OTHER
    if kind not in CorrectionKind.values:
        raise HrError("unknown kind", "validation", 400, {"kind": "invalid"})
    if kind == CorrectionKind.FORGOT_IN and cin is None:
        raise HrError("Qachon kelganingizni yozing.", "validation", 400, {"clockIn": "required"})
    if kind == CorrectionKind.FORGOT_OUT and cout is None:
        raise HrError("Qachon ketganingizni yozing.", "validation", 400, {"clockOut": "required"})
    if cin is None and cout is None:
        raise HrError("Kamida bitta vaqtni yozing.", "validation", 400, {"clockIn": "required"})
    if cin and cout and cout <= cin:
        raise HrError("Ketish vaqti kelish vaqtidan keyin boʻlsin.", "validation", 400, {"clockOut": "order"})
    reason = str(body.get("reason") or "").strip()
    if len(reason) < 3:
        raise HrError("Sababini yozing.", "validation", 400, {"reason": "required"})
    if len(reason) > REASON_MAX:
        raise HrError(f"Sabab {REASON_MAX} belgidan oshmasin.", "validation", 400, {"reason": "too_long"})
    try:
        with transaction.atomic():
            c = AttendanceCorrection.objects.create(employee=employee, work_date=day, kind=kind, clock_in=cin,
                                                    clock_out=cout, reason=reason)
    except IntegrityError:
        raise HrError("Bu kun uchun soʻrovingiz allaqachon koʻrib chiqilmoqda.", "duplicate", 409) from None
    svc.journal(employee, "correction_requested", employee.full_name, correction=c.id, day=day.isoformat(), kind=kind)
    return correction_json(c)


def my_requests(employee: EmployeeProfile) -> dict:
    from hrapp.apps.hr.time_off.models import LeaveRequest
    corr = AttendanceCorrection.objects.filter(employee=employee).select_related("employee", "employee__office")[:50]
    leave = [{"id": r.id, "type": r.leave_type.name if r.leave_type_id else "Taʼtil", "from": r.date_from.isoformat(),
              "to": r.date_to.isoformat(), "days": float(r.total_days), "status": r.status}
             for r in LeaveRequest.objects.filter(employee=employee).select_related("leave_type")[:30]]
    return {"corrections": [correction_json(c) for c in corr], "leave": leave}


def corrections_for(caller: HrCaller, status: Optional[str]) -> List[dict]:
    qs = AttendanceCorrection.objects.filter(employee__in=caller.visible()).select_related("employee", "employee__office")
    if status and status != "ALL":
        if status not in RecordStatus.values:
            raise HrError("unknown status", "validation", 400, {"status": "invalid"})
        qs = qs.filter(status=status)
    return [correction_json(c) for c in qs.order_by("status" if status == "ALL" else "-created_at", "-created_at")[:200]]


def decide(caller: HrCaller, decider: str, correction_id: Any, approve: bool, note: Any) -> dict:
    text = str(correction_id)
    if not text.isdigit():
        raise HrError("not found", "not_found", 404)
    note_text = str(note or "").strip()[:REASON_MAX] or None
    if not approve and not note_text:
        raise HrError("Rad etish sababini yozing.", "validation", 400, {"note": "required"})
    with transaction.atomic():
        c = (AttendanceCorrection.objects.select_for_update(of=("self",)).select_related("employee", "employee__office", "employee__work_schedule")
             .filter(id=int(text), employee__in=caller.visible()).first())
        if c is None:
            raise HrError("not found", "not_found", 404)
        if not caller.decides_for(c.employee):
            raise HrError("Oʻzingizning soʻrovingizni oʻzingiz tasdiqlay olmaysiz.", "forbidden", 403)
        if c.status != RecordStatus.PENDING:
            raise HrError("Bu soʻrov allaqachon koʻrib chiqilgan.", "state", 409)
        c.status = RecordStatus.APPROVED if approve else RecordStatus.REJECTED
        c.decided_by, c.decided_by_employee, c.decided_at, c.decision_note = decider[:120], caller.employee, svc.now_utc(), note_text
        c.save(update_fields=["status", "decided_by", "decided_by_employee", "decided_at", "decision_note"])
        if approve:
            _apply(c, caller)
        svc.journal(c.employee, "correction_approved" if approve else "correction_rejected", decider, correction=c.id,
                    day=c.work_date.isoformat())
    return correction_json(c)


def _apply(c: AttendanceCorrection, caller: HrCaller) -> None:
    """The approved times become the day's marks: the first check-in moves to `clock_in`, the last check-out to
    `clock_out` (an open or auto-closed session is closed there); a day without marks gets one session. The record is
    rebuilt from them and APPROVED (HR has just decided it)."""
    emp = c.employee
    tz = _tz(emp)
    svc._payroll_reads(c.work_date)
    rows = list(AttendanceSession.objects.select_for_update().filter(employee=emp, work_date=c.work_date).order_by("clock_in_at"))
    today = svc.today_in(tz)
    if not rows:
        start = c.clock_in or svc.schedule_of(emp)[0]
        end = c.clock_out if c.clock_out else (None if c.work_date == today else svc.schedule_of(emp)[1])
        if end is not None and end <= start:
            end = start
        if end is None and svc.open_session(emp) is not None:
            end = start                               # someone already open elsewhere: never two open sessions
        AttendanceSession.objects.create(employee=emp, work_date=c.work_date, clock_in_at=_at(c.work_date, start, tz),
                                         clock_out_at=_at(c.work_date, end, tz) if end else None, source=SessionSource.MANUAL,
                                         clock_in_place="HR tuzatishi", clock_out_place="HR tuzatishi" if end else "",
                                         note=f"tuzatish #{c.id}")
    else:
        first, last = rows[0], rows[-1]
        if c.clock_in:
            first.clock_in_at = _at(c.work_date, c.clock_in, tz)
            if first.clock_out_at is not None and first.clock_out_at < first.clock_in_at:
                first.clock_out_at = first.clock_in_at
            first.note = "; ".join(x for x in (first.note, f"kelish tuzatildi #{c.id}") if x)
            first.save(update_fields=["clock_in_at", "clock_out_at", "note"])
            if last.id == first.id:
                last = first
        if c.clock_out:
            out = max(_at(c.work_date, c.clock_out, tz), last.clock_in_at)
            last.clock_out_at, last.auto_closed = out, False
            last.clock_out_place = last.clock_out_place or "HR tuzatishi"
            last.note = "; ".join(x for x in (last.note, f"ketish tuzatildi #{c.id}") if x)
            last.save(update_fields=["clock_out_at", "auto_closed", "clock_out_place", "note"])
    record = svc.rebuild_record(emp, c.work_date, tz, note=f"tuzatildi: {c.reason}"[:200])
    AttendanceRecord.objects.filter(id=record.id).update(status=RecordStatus.APPROVED, approved_by_id=caller.user_id,
                                                         approved_at=svc.now_utc())


# ------------------------------------------------------------------ HR: the «Bugun» board
def board(caller: HrCaller, office: Optional[str] = None) -> dict:
    from hrapp.apps.hr.payroll import sheet
    from hrapp.apps.hr.time_off.models import LeaveRequest
    auto_close()
    tz = svc.company_zone_name()
    now = svc.now_utc()
    day = now.astimezone(svc.zone(tz)).date()
    month = day.replace(day=1)
    holidays = sheet._holidays(month)
    people = list(caller.visible().filter(status__in=ACTIVE).exclude(hired_at__gt=day)
                  .select_related("office", "work_schedule", "job_title").order_by("office__name", "first_name", "last_name"))
    names = sorted({p.office.name for p in people if p.office_id})
    if office:
        people = [p for p in people if (p.office.name if p.office_id else "") == office]
    ids = [p.id for p in people]
    sessions: Dict[int, List[AttendanceSession]] = {}
    for s in AttendanceSession.objects.filter(employee_id__in=ids, work_date=day).order_by("clock_in_at"):
        sessions.setdefault(s.employee_id, []).append(s)
    on_leave = set(LeaveRequest.objects.filter(employee_id__in=ids, status="APPROVED", date_from__lte=day, date_to__gte=day)
                   .values_list("employee_id", flat=True))
    groups: Dict[str, List[dict]] = {}
    for p in people:
        rows = sessions.get(p.id, [])
        ptz = svc.zone_name_for(p)
        working = day in set(sheet._workdays(p, month, holidays))
        late = svc.late_minutes(p, rows[0].clock_in_at, ptz, working) if rows else None
        if rows:
            status = "left" if all(s.clock_out_at for s in rows) else ("late" if late else "came")
        elif p.id in on_leave:
            status = "leave"
        elif not working:
            status = "off"
        else:
            status = "not_yet"
        groups.setdefault(p.office.name if p.office_id else "—", []).append({
            "id": p.id, "name": p.full_name, "job": p.job_title.name if p.job_title_id else "", "status": status,
            "in": _local(rows[0].clock_in_at, ptz) if rows else None,
            "out": _local(rows[-1].clock_out_at, ptz) if rows and status == "left" else None,
            "lateMin": late, "workedMin": _worked(rows, now), "autoClosed": any(s.auto_closed for s in rows)})
    offices = [{"name": n, "totals": _totals(items), "people": items} for n, items in sorted(groups.items())]
    pending = AttendanceCorrection.objects.filter(employee__in=caller.visible(), status=RecordStatus.PENDING).count()
    return {"date": day.isoformat(), "totals": _totals([x for o in offices for x in o["people"]]), "offices": offices,
            "officeNames": names, "pendingCorrections": pending}


def _totals(items: List[dict]) -> dict:
    count = lambda *s: sum(1 for x in items if x["status"] in s)        # noqa: E731
    return {"all": count("came", "late", "left", "not_yet"), "came": count("came", "late", "left"),
            "late": sum(1 for x in items if x["lateMin"]), "notYet": count("not_yet"), "left": count("left"),
            "off": count("off", "leave")}
