"""«Smena» — who is at work right now, by branch (owner 21.11): the HR page polls it every 15 s (the repo's way for live
pages: TanStack Query's refetchInterval, like the messages page). Only reads.

Per person who marked today (within the caller's HR scope: caller.visible()): the selfie of the mark, since when they
are here, late or not and by how much (a day off is never late: services.late_minutes), where they marked (inside the
branch's radius, outside with a note, or not checked), and their LAST ACTION today with its time — the latest of:
«Keldim»/«Ketdim», a lesson started / its test started / finished (onboarding lessons), a message to the bot (the
private chat's last time, `telegram_contacts.last_seen`: never what they wrote), a message in the HR chat.

Sales are not among them: the company's sales system as this repository connects it gives no sale with its seller to
match to a person (see `SALES`), so nothing is guessed from names. People who left today stay below, greyed.

03.12 (owner): the page names everyone, not only who marked — per branch `absent` (a working day for them, no mark yet,
and NOT on an approved leave: «Kelmagan»), `onLeave` (an approved leave covers today: «Taʼtilda»), each person's
schedule (`schedule` «09:00–18:00») and how late they are; and `feed`, the day's marks in time order («Kun lentasi»).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from hrapp.apps.hr.access import HrCaller
from hrapp.apps.hr.core.models import EmployeeProfile

from . import services as svc
from .checkin import ACTIVE, _worked
from .models import AttendanceSession

# Why the page shows no sale (said on the page, uz/ru, by `sales.reason`): the pos contract's sales lines carry the seller
# only as a name, and the stock/sales system connected for this company answers no sales lines at all.
SALES = {"available": False, "reason": "no_seller_source"}


def _place(s: AttendanceSession) -> Dict[str, Any]:
    """Where the mark was: inside | outside | unchecked, with the distance and the radius when they were measured."""
    radius = int(s.clock_in_location.radius_km * 1000) if s.clock_in_location_id and s.clock_in_location else None
    dist = s.in_distance_m
    if dist is None:
        where = "unchecked"
    elif radius is not None and dist <= radius:
        where = "inside"
    else:
        where = "outside"
    return {"where": where, "name": s.clock_in_place or "", "distanceM": dist, "radiusM": radius}


def _actions(people: List[EmployeeProfile], sessions: Dict[int, List[AttendanceSession]], since: datetime
             ) -> Dict[int, Tuple[datetime, str, Dict[str, Any]]]:
    """Each person's latest action today: (when, kind, detail)."""
    best: Dict[int, Tuple[datetime, str, Dict[str, Any]]] = {}

    def offer(emp_id: int, moment: Optional[datetime], kind: str, **detail: Any) -> None:
        if moment is None or moment < since:
            return
        if emp_id not in best or moment > best[emp_id][0]:
            best[emp_id] = (moment, kind, detail)

    for emp_id, rows in sessions.items():
        for s in rows:
            offer(emp_id, s.clock_in_at, "check_in", place=s.clock_in_place or "")
            offer(emp_id, s.clock_out_at, "auto_closed" if s.auto_closed else "check_out")
    ids = [p.id for p in people]
    from hrapp.apps.hr.onboarding.models import Lesson
    from django.db.models import Q
    for lesson in Lesson.objects.filter(Q(started_at__gte=since) | Q(test_started_at__gte=since) | Q(finished_at__gte=since),
                                        employee_id__in=ids):
        offer(lesson.employee_id, lesson.started_at, "lesson_started", title=lesson.title)
        offer(lesson.employee_id, lesson.test_started_at, "test_started", title=lesson.title)
        offer(lesson.employee_id, lesson.finished_at, "lesson_finished", title=lesson.title, score=lesson.score,
              passed=lesson.passed)
    by_telegram = {p.employee.telegram_id: p.id for p in people if p.employee_id and p.employee.telegram_id}
    if by_telegram:
        from hrapp.apps.people.models import TelegramContact
        for c in TelegramContact.objects.filter(telegram_id__in=list(by_telegram), last_seen__gte=since):
            offer(by_telegram[c.telegram_id], c.last_seen, "bot_message")
    from django.db.models import Max

    from hrapp.apps.hr.comms.models import ChatMessage
    for row in (ChatMessage.objects.filter(sender_id__in=ids, sent_at__gte=since).values("sender_id")
                .annotate(last=Max("sent_at"))):
        offer(row["sender_id"], row["last"], "chat_message")
    return best


def _schedule(p: EmployeeProfile) -> Tuple[str, int]:
    """«09:00–18:00» and the start in minutes of the day (the person's own WorkSchedule, else the settings' default)."""
    start, end, _ = svc.schedule_of(p)
    return f"{start.hour:02d}:{start.minute:02d}–{end.hour:02d}:{end.minute:02d}", start.hour * 60 + start.minute


def _person(p: EmployeeProfile) -> Dict[str, Any]:
    return {"id": p.id, "name": p.full_name, "job": p.job_title.name if p.job_title_id else ""}


def shift(caller: HrCaller, office: Optional[str] = None) -> dict:
    from hrapp.apps.hr.payroll import sheet
    from hrapp.apps.hr.time_off.models import LeaveRequest
    from .checkin import auto_close
    auto_close()
    tz = svc.company_zone_name()
    now = svc.now_utc()
    day = now.astimezone(svc.zone(tz)).date()
    since = datetime.combine(day, datetime.min.time()).replace(tzinfo=svc.zone(tz))
    month = day.replace(day=1)
    holidays = sheet._holidays(month)
    people = list(caller.visible().filter(status__in=ACTIVE).exclude(hired_at__gt=day)
                  .select_related("office", "work_schedule", "job_title", "employee").order_by("first_name", "last_name"))
    names = sorted({p.office.name for p in people if p.office_id})
    if office:
        people = [p for p in people if (p.office.name if p.office_id else "") == office]
    sessions: Dict[int, List[AttendanceSession]] = {}
    for s in (AttendanceSession.objects.filter(employee_id__in=[p.id for p in people], work_date=day)
              .select_related("clock_in_location").order_by("clock_in_at")):
        sessions.setdefault(s.employee_id, []).append(s)
    here = [p for p in people if p.id in sessions]
    actions = _actions(here, sessions, since)
    leave = {r.employee_id: r for r in (LeaveRequest.objects.filter(employee_id__in=[p.id for p in people], status="APPROVED",
                                                                     date_from__lte=day, date_to__gte=day)
                                        .select_related("leave_type").order_by("date_from"))}
    local_now = now.astimezone(svc.zone(tz))
    now_min = local_now.hour * 60 + local_now.minute
    groups: Dict[str, List[dict]] = {}
    not_yet: Dict[str, int] = {}
    absent: Dict[str, List[dict]] = {}
    away: Dict[str, List[dict]] = {}
    feed: List[dict] = []
    for p in people:
        branch = p.office.name if p.office_id else "—"
        rows = sessions.get(p.id)
        working = day in set(sheet._workdays(p, month, holidays))
        plan, start_min = _schedule(p)
        if not rows:
            if p.id in leave:
                r = leave[p.id]
                away.setdefault(branch, []).append({**_person(p), "type": r.leave_type.name, "color": r.leave_type.color,
                                                    "from": r.date_from.isoformat(), "to": r.date_to.isoformat()})
            elif working:
                not_yet[branch] = not_yet.get(branch, 0) + 1
                absent.setdefault(branch, []).append({**_person(p), "schedule": plan,
                                                      "overdueMin": max(0, now_min - start_min)})
            continue
        ptz = svc.zone_name_for(p)
        for i, s_ in enumerate(rows):
            first = {"lateMin": svc.late_minutes(p, s_.clock_in_at, ptz, working)} if i == 0 else {}
            feed.append({**_person(p), "office": branch, "kind": "check_in", "at": s_.clock_in_at.isoformat(),
                         "time": svc.hhmm(s_.clock_in_at, ptz), **first})
            if s_.clock_out_at is not None:
                feed.append({**_person(p), "office": branch, "kind": "auto_closed" if s_.auto_closed else "check_out",
                             "at": s_.clock_out_at.isoformat(), "time": svc.hhmm(s_.clock_out_at, ptz)})
        current = next((s for s in rows if s.clock_out_at is None), None)
        last = current or rows[-1]
        late = svc.late_minutes(p, rows[0].clock_in_at, ptz, working)
        act = actions.get(p.id)
        groups.setdefault(branch, []).append({
            "id": p.id, "name": p.full_name, "job": p.job_title.name if p.job_title_id else "",
            "status": "on" if current else "left", "workday": working, "schedule": plan,
            "since": svc.hhmm(rows[0].clock_in_at, ptz), "sinceAt": rows[0].clock_in_at.isoformat(),
            "out": svc.hhmm(rows[-1].clock_out_at, ptz) if not current else None,
            "lateMin": late, "workedMin": _worked(rows, now), "autoClosed": any(s.auto_closed for s in rows),
            "place": _place(rows[0]),
            "photo": svc.photo_url(last, "in") or svc.photo_url(rows[0], "in"),
            "outPhoto": svc.photo_url(last, "out") if not current else None,
            "lastAction": {"kind": act[1], "at": act[0].isoformat(), "time": svc.hhmm(act[0], ptz), **act[2]} if act else None,
        })
    offices = []
    for name in sorted(set(groups) | set(not_yet) | set(away)):
        items = groups.get(name, [])
        items.sort(key=lambda x: (x["status"] != "on", x["sinceAt"]))          # on shift first, those who left below
        offices.append({"name": name, "people": items, "absent": absent.get(name, []), "onLeave": away.get(name, []),
                        "totals": _totals(items, not_yet.get(name, 0), len(away.get(name, [])))})
    every = [x for o in offices for x in o["people"]]
    feed.sort(key=lambda x: x["at"], reverse=True)
    return {"date": day.isoformat(), "now": now.isoformat(), "timezone": tz, "officeNames": names, "offices": offices,
            "totals": _totals(every, sum(not_yet.values()), sum(len(v) for v in away.values())), "feed": feed[:300],
            "sales": SALES}


def _totals(items: List[dict], not_yet: int, on_leave: int = 0) -> dict:
    """`notYet` is «Kelmagan»: a working day, no mark, no approved leave; `leave` — on an approved leave today."""
    return {"on": sum(1 for x in items if x["status"] == "on"), "left": sum(1 for x in items if x["status"] == "left"),
            "late": sum(1 for x in items if x["lateMin"]), "outside": sum(1 for x in items if x["place"]["where"] == "outside"),
            "notYet": not_yet, "leave": on_leave}
