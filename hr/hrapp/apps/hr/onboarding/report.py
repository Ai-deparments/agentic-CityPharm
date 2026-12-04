"""The HR head's daily report (HBB, marketplace/packages/hr-materials) and the onboarding counts the HR agents may read.

Counts only — never a name, a person's score or a person's day (decision 017 → 018): the report goes to HR managers'
private chats and the agents read it, so it is the department's state, not anyone's record. Results are about one
whole day on the company's clock (`runtime/clock.py`), midnight to midnight — the report's is yesterday — so two reads
at any moments give the same numbers and their difference is nobody's score (a sliding "last 24 hours" gave one
person's score as n·after − (n−1)·before). Passed, weak, the average score and the people whose latest result is weak
are given only about at least MIN_GROUP (3) people: about one or two they would be their own result. Every number is
counted here, in SQL; the text around it is fixed. Each part reads its own tables defensively: the recruiting and payroll lines
change their tables in parallel, so a part whose table or column is not there says "unavailable" and the rest still go.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Optional, Tuple

from django.db import transaction

from hrapp.apps.core.db import fetch, fetch_one, has_table
from hrapp.apps.hr.agents.data import MIN_GROUP
from hrapp.apps.hr.materials.services import alias
from hrapp.runtime import clock

STAGES = ("APPLIED", "CUSTOM", "OFFERED", "HIRED", "REJECTED")
DAYS = ("ON_TIME", "LATE", "ABSENT", "ON_LEAVE", "HOLIDAY")


def _columns(using: str, table: str) -> set:
    rows = fetch(using, "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() "
                        "AND table_name = %s", [table])
    return {r["column_name"] for r in rows}


def _part(fn, using: str, *args) -> Dict[str, Any]:
    try:
        with transaction.atomic(using=using):           # a savepoint: one part's failure leaves the others' reads alive
            return fn(using, *args)
    except Exception as exc:  # noqa: BLE001 — one part's table changed under another line: that part says so
        return {"available": False, "reason": type(exc).__name__}


def day_bounds(day: date) -> Tuple[datetime, datetime]:
    """Midnight to midnight of `day` on the company's clock, as timezone-aware moments."""
    zone = clock.company_tz()

    def at(d: date) -> datetime:
        moment = datetime.combine(d, time.min)
        return moment.replace(tzinfo=zone) if zone else moment.astimezone()
    return at(day), at(day + timedelta(days=1))


def onboarding(using: str, day: Optional[date] = None) -> Dict[str, Any]:
    """Open lessons by state (now); lessons finished on `day` — one whole day on the company's clock — as passed / weak
    / no score with their average; the people whose latest result by that day's end is weak. Results only about
    MIN_GROUP people or more (else None); `finished` says how many people finished with a score that day."""
    if not has_table(using, "hr_lesson"):
        return {"available": False, "reason": "no_table"}
    if isinstance(day, datetime):                     # a moment: its day on the company's clock
        day = clock.local(day).date() if day.tzinfo else day.date()
    out: Dict[str, Any] = {"available": True, "day": day.isoformat() if day else None, "waiting": 0, "active": 0,
                           "testing": 0, "notBound": 0, "noAccess": 0}
    for r in fetch(using, "SELECT status, waiting_reason, count(*) AS n FROM hr_lesson "
                          "WHERE status IN ('waiting', 'active', 'testing') GROUP BY status, waiting_reason"):
        out[r["status"]] += r["n"]
        if r["waiting_reason"] in ("no_telegram", "no_chat"):
            out["notBound"] += r["n"]
        elif r["waiting_reason"] == "no_access":
            out["noAccess"] += r["n"]
    where, args, end = "status = 'done'", [], None
    if day is not None:
        start, end = day_bounds(day)
        where += " AND finished_at >= %s AND finished_at < %s"
        args += [start, end]
    done = fetch_one(using, "SELECT count(*) FILTER (WHERE passed) AS passed, "
                            "count(*) FILTER (WHERE passed = false) AS weak, count(*) FILTER (WHERE score IS NULL) AS no_score, "
                            "count(DISTINCT employee_id) FILTER (WHERE score IS NOT NULL) AS scored, "
                            f"round(avg(score))::int AS avg FROM hr_lesson WHERE {where}", args) or {}
    scored = done.get("scored") or 0
    shown = scored >= MIN_GROUP                       # about one or two people a count is their own result: withheld
    out.update({"finished": scored, "noScore": done.get("no_score") or 0,
                "passed": (done.get("passed") or 0) if shown else None,
                "weak": (done.get("weak") or 0) if shown else None,
                "avgScore": done.get("avg") if shown else None})
    # people whose latest lesson (assigned by the day's end) had ended weak by then: fixed for the day like the rest.
    # Given only about MIN_GROUP people or more, and only on a day whose own results are given (or nobody finished):
    # else its change from the day before would be the result of the one or two who finished that day.
    bound = "WHERE assigned_at < %s " if end is not None else ""
    late = "AND x.finished_at < %s" if end is not None else ""
    weak_now = fetch_one(using, "SELECT count(*) AS n FROM (SELECT DISTINCT ON (employee_id) passed, status, finished_at "
                                f"FROM hr_lesson {bound}ORDER BY employee_id, id DESC) x "
                                f"WHERE x.status = 'done' AND x.passed = false {late}",
                         [end, end] if end is not None else []) or {}
    n = weak_now.get("n") or 0
    out["weakNow"] = n if n >= MIN_GROUP and (shown or scored == 0) else None
    return out


def recruiting(using: str) -> Dict[str, Any]:
    """Candidates in the funnel by stage kind (open jobs only, when jobs have a status)."""
    if not (has_table(using, "hr_candidate") and has_table(using, "hr_recruitment_stage")):
        return {"available": False, "reason": "no_table"}
    cand = _columns(using, "hr_candidate")
    if "stage_id" not in cand:
        return {"available": False, "reason": "changed"}
    join, where = "", ""
    if "job_id" in cand and has_table(using, "hr_job") and "status" in _columns(using, "hr_job"):
        join, where = " JOIN hr_job j ON j.id = c.job_id", " WHERE j.status = 'ACTIVE'"
    rows = fetch(using, "SELECT s.kind, count(*) AS n FROM hr_candidate c JOIN hr_recruitment_stage s ON s.id = c.stage_id"
                        f"{join}{where} GROUP BY s.kind")
    out: Dict[str, Any] = {"available": True, **{k.lower(): 0 for k in STAGES}}
    for r in rows:
        key = str(r["kind"]).lower()
        out[key] = out.get(key, 0) + r["n"]
    out["inProgress"] = out["applied"] + out["custom"] + out["offered"]
    return out


def payroll(using: str) -> Dict[str, Any]:
    """The latest payroll period: its dates and status (no amounts)."""
    if not has_table(using, "hr_payroll_period"):
        return {"available": False, "reason": "no_table"}
    cols = _columns(using, "hr_payroll_period")
    if not {"status", "period_start", "period_end"} <= cols:
        return {"available": False, "reason": "changed"}
    row = fetch_one(using, "SELECT period_start, period_end, status FROM hr_payroll_period "
                           "ORDER BY period_end DESC, id DESC LIMIT 1")
    if row is None:
        return {"available": True, "period": None}
    return {"available": True, "period": {"start": str(row["period_start"]), "end": str(row["period_end"]),
                                          "status": str(row["status"])}}


def attendance(using: str, day: date) -> Dict[str, Any]:
    """Today's attendance records by kind."""
    if not has_table(using, "hr_attendance_record"):
        return {"available": False, "reason": "no_table"}
    if not {"kind", "work_date"} <= _columns(using, "hr_attendance_record"):
        return {"available": False, "reason": "changed"}
    out: Dict[str, Any] = {"available": True, "date": day.isoformat(), **{k.lower(): 0 for k in DAYS}}
    for r in fetch(using, "SELECT kind, count(*) AS n FROM hr_attendance_record WHERE work_date = %s GROUP BY kind", [day]):
        out[str(r["kind"]).lower()] = r["n"]
    return out


def collect(day: date, now: datetime, db: Optional[str] = None) -> Dict[str, Any]:
    """Everything the daily report says, as numbers: onboarding (results of yesterday, the last whole day), recruiting,
    payroll, attendance today."""
    using = alias(db)
    return {"date": day.isoformat(),
            "onboarding": _part(onboarding, using, day - timedelta(days=1)),
            "recruiting": _part(recruiting, using),
            "payroll": _part(payroll, using),
            "attendance": _part(attendance, using, day)}


# ------------------------------------------------------------------ the text (fixed words around the counted numbers)
WORDS = {
    "uz": {"title": "HR kunlik hisobot — {date}", "na": "maʼlumot yoʻq",
           "rec": "Ishga olish: jarayonda {inProgress} (ariza {applied}, bosqichlarda {custom}, taklif {offered}); "
                  "ishga olindi {hired}, rad etildi {rejected}",
           "onb": "Onboarding: kutmoqda {waiting}, oʻqiyapti {active}, test {testing}; {done}",
           "onb_done": "{day} kuni oʻtdi {passed}, zaif {weak}{avg}",
           "onb_few": "{day} kuni testni {finished} kishi tugatdi (3 kishidan kam: natijalar koʻrsatilmaydi)",
           "onb_none": "{day} kuni test tugatgan yoʻq",
           "onb_avg": ", oʻrtacha ball {avg}", "onb_hold": "Yetib bormagan darslar: Telegram ulanmagan {notBound}, ruxsat yoʻq {noAccess}",
           "weak": "Zaif natijali xodimlar: {weakNow} — roʻyxat va qayta tayinlash: HR sahifasi → Darslar",
           "pay": "Ish haqi: davr {start} – {end}, holati {status}", "pay_none": "Ish haqi: davr ochilmagan",
           "att": "Davomat bugun: oʻz vaqtida {on_time}, kechikdi {late}, kelmadi {absent}, taʼtilda {on_leave}",
           "status": {"DRAFT": "qoralama", "CALCULATED": "hisoblangan", "FROZEN": "yopilgan", "PAID": "toʻlangan"}},
    "ru": {"title": "Ежедневный отчёт HR — {date}", "na": "нет данных",
           "rec": "Найм: в работе {inProgress} (заявки {applied}, на этапах {custom}, оффер {offered}); "
                  "нанято {hired}, отказ {rejected}",
           "onb": "Онбординг: ждут {waiting}, учатся {active}, тест {testing}; {done}",
           "onb_done": "за {day} сдали {passed}, слабых {weak}{avg}",
           "onb_few": "за {day} тест закончили {finished} чел. (меньше 3: результаты не показываются)",
           "onb_none": "за {day} тест никто не закончил",
           "onb_avg": ", средний балл {avg}", "onb_hold": "Уроки не доставлены: нет Telegram {notBound}, нет доступа {noAccess}",
           "weak": "Сотрудников со слабым результатом: {weakNow} — список и повтор: страница HR → Darslar",
           "pay": "Зарплата: период {start} – {end}, статус {status}", "pay_none": "Зарплата: период не открыт",
           "att": "Посещаемость сегодня: вовремя {on_time}, опоздали {late}, не пришли {absent}, в отпуске {on_leave}",
           "status": {"DRAFT": "черновик", "CALCULATED": "рассчитан", "FROZEN": "закрыт", "PAID": "выплачен"}},
    "en": {"title": "HR daily report — {date}", "na": "no data",
           "rec": "Recruiting: in progress {inProgress} (applied {applied}, in stages {custom}, offers {offered}); "
                  "hired {hired}, rejected {rejected}",
           "onb": "Onboarding: waiting {waiting}, learning {active}, in test {testing}; {done}",
           "onb_done": "on {day} passed {passed}, weak {weak}{avg}",
           "onb_few": "on {day} {finished} finished the test (fewer than 3: no results shown)",
           "onb_none": "on {day} nobody finished a test",
           "onb_avg": ", average score {avg}", "onb_hold": "Lessons not delivered: no Telegram {notBound}, no access {noAccess}",
           "weak": "People with a weak result: {weakNow} — the list and re-assign: HR page → Darslar",
           "pay": "Payroll: period {start} – {end}, status {status}", "pay_none": "Payroll: no period open",
           "att": "Attendance today: on time {on_time}, late {late}, absent {absent}, on leave {on_leave}",
           "status": {"DRAFT": "draft", "CALCULATED": "calculated", "FROZEN": "frozen", "PAID": "paid"}},
}


def text(data: Dict[str, Any], language: str = "uz") -> str:
    w = WORDS.get(language) or WORDS["uz"]
    lines = [w["title"].format(date=data["date"])]
    rec = data["recruiting"]
    lines.append("• " + (w["rec"].format(**rec) if rec.get("available") else w["rec"].split(":")[0] + ": " + w["na"]))
    onb = data["onboarding"]
    if onb.get("available"):
        avg = w["onb_avg"].format(avg=onb["avgScore"]) if onb.get("avgScore") is not None else ""
        day = onb.get("day") or "—"
        if onb.get("passed") is not None:                  # results only about 3 people or more (onboarding())
            done = w["onb_done"].format(**{**onb, "day": day, "avg": avg})
        elif onb.get("finished"):
            done = w["onb_few"].format(day=day, finished=onb["finished"])
        else:
            done = w["onb_none"].format(day=day)
        lines.append("• " + w["onb"].format(**{**onb, "done": done}))
        if onb["notBound"] or onb["noAccess"]:
            lines.append("• " + w["onb_hold"].format(**onb))
        if onb.get("weakNow"):
            lines.append("• " + w["weak"].format(**onb))
    else:
        lines.append("• " + w["onb"].split(":")[0] + ": " + w["na"])
    pay = data["payroll"]
    if pay.get("available") and pay.get("period"):
        p = pay["period"]
        lines.append("• " + w["pay"].format(start=p["start"], end=p["end"], status=w["status"].get(p["status"], p["status"])))
    elif pay.get("available"):
        lines.append("• " + w["pay_none"])
    else:
        lines.append("• " + w["pay"].split(":")[0] + ": " + w["na"])
    att = data["attendance"]
    lines.append("• " + (w["att"].format(**att) if att.get("available") else w["att"].split(":")[0] + ": " + w["na"]))
    return "\n".join(lines)
