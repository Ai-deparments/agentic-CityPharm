"""The month's payroll sheet (owner 20.11, "Ish haqi → Xodimlar ish haqi").

One row per employee of the month, built from the people and the rules — never empty when there are people:

  oklad          the monthly salary in force on the month's last day (the salary history, payroll profile), so'm
  ish_kuni       working days of the month: its days minus the person's schedule days off (default Sat+Sun) and holidays
  kelmagan       absent working days by attendance (davomat): a day marked ABSENT, or — for someone whose attendance
                 is kept that month — a past working day with no record at all; leave and holidays are not absences
  ushlanma       oklad − oklad_davomat: oklad / ish_kuni for each unpaid working day (absent, or before the hire date /
                 after the last working day)
  oklad_davomat  oklad × (working days employed − kelmagan) / ish_kuni, rounded half-up to one so'm
  bonus          bonuses given from the row this month
  kpi_foiz       the KPI percent: the person's own (typed on the row) or the company's default (Sozlamalar)
  kpi            oklad_davomat × kpi_foiz / 100 (the KPI share of the salary actually earned)
  qolga          what the person gets in all: oklad_davomat + bonus + kpi (+ own manual columns marked "add to total")
  karta          paid to the card, from 1C (onec.py; demo until 1C is connected; a typed/imported amount wins)
  naqd           qolga − karta (cash), empty while karta is

Own columns (SheetConfig.custom_columns): a manual number per person, or a formula over the other columns
(formula.py). Totals: the sum of every numeric column over the rows shown (filters: filial, bolim, lavozim), the
average for a percent. A closed month is its snapshot: the same inputs and columns, computed by the same `compute`,
so the page, the closing preview and the finance API agree to the so'm.
"""

from __future__ import annotations

import calendar
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional, Tuple

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile

from . import formula, onec
from .models import (EditRequestStatus, PayrollProfile, SalaryChange, SheetBonus, SheetCell, SheetChange, SheetConfig,
                     SheetEditRequest, SheetMonth, SheetMonthStatus)

PAID_STATUSES = ("ACTIVE", "PROBATION", "ON_LEAVE", "ONBOARDING", "OFFBOARDING")
DEFAULT_DAYS_OFF = (6, 7)
MAX_CUSTOM = 12
MONTH_NAMES_UZ = ("yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr")
MONTH_NAMES_RU = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")

# key, uz, ru, type, editable while open, editable in a closed month (after finance approves)
BASE_COLUMNS: Tuple[dict, ...] = (
    {"key": "filial", "uz": "Filial", "ru": "Филиал", "type": "text"},
    {"key": "bolim", "uz": "Boʻlim", "ru": "Отдел", "type": "text"},
    {"key": "lavozim", "uz": "Lavozim", "ru": "Должность", "type": "text"},
    {"key": "oklad", "uz": "Oklad", "ru": "Оклад", "type": "money", "editClosed": True},
    {"key": "ish_kuni", "uz": "Ish kuni", "ru": "Раб. дней", "type": "int"},
    {"key": "kelmagan", "uz": "Kelmagan", "ru": "Пропуски", "type": "int", "editClosed": True},
    {"key": "ushlanma", "uz": "Davomat ushlanmasi", "ru": "Вычет за пропуски", "type": "money"},
    {"key": "oklad_davomat", "uz": "Oklad (davomat boʻyicha)", "ru": "Оклад по посещаемости", "type": "money"},
    {"key": "bonus", "uz": "Bonus", "ru": "Бонус", "type": "money", "editClosed": True},
    {"key": "kpi_foiz", "uz": "KPI %", "ru": "KPI %", "type": "percent", "editOpen": True, "editClosed": True},
    {"key": "kpi", "uz": "KPI", "ru": "KPI", "type": "money"},
    {"key": "karta", "uz": "Kartada", "ru": "На карте", "type": "money", "editOpen": True, "editClosed": True},
    {"key": "naqd", "uz": "Naqd", "ru": "Наличными", "type": "money"},
    {"key": "qolga", "uz": "Qoʻlga (jami)", "ru": "На руки (итого)", "type": "money"},
)
BASE_KEYS = tuple(c["key"] for c in BASE_COLUMNS)
NUMERIC_TYPES = ("money", "int", "percent", "number")
DEFAULT_HIDDEN = ("ushlanma", "naqd")
DEFAULT_TOTAL = "qolga"
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
FILTERS = ("filial", "bolim", "lavozim")


# ------------------------------------------------------------------ helpers
def _today() -> date:
    from hrapp.runtime.clock import company_today
    return date.fromisoformat(company_today())


def parse_month(value: Any) -> date:
    if isinstance(value, date):
        return value.replace(day=1)
    text = str(value or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})(?:-\d{2})?$", text)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise HrError("month: YYYY-MM", "validation", 400, {"month": "format"})
    return date(int(m.group(1)), int(m.group(2)), 1)


def month_end(month: date) -> date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def month_label(month: date) -> Dict[str, str]:
    return {"uz": f"{MONTH_NAMES_UZ[month.month - 1].capitalize()} {month.year}", "ru": f"{MONTH_NAMES_RU[month.month - 1].capitalize()} {month.year}"}


def round_som(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _dec(value: Any, field: str, low: Decimal = Decimal("-1e12"), high: Decimal = Decimal("1e12")) -> Decimal:
    if isinstance(value, bool) or value is None or value == "":
        raise HrError(f"{field}: a number", "validation", 400, {field: "number"})
    try:
        d = Decimal(str(value).replace(" ", "").replace(" ", "").replace(",", "."))
    except InvalidOperation:
        raise HrError(f"{field}: a number", "validation", 400, {field: "number"})
    if not d.is_finite() or d < low or d > high:
        raise HrError(f"{field}: out of range", "validation", 400, {field: "range"})
    return d


def config() -> SheetConfig:
    row = SheetConfig.objects.order_by("id").first()
    if row is None:
        row = SheetConfig.objects.create(hidden=list(DEFAULT_HIDDEN))
    return row


# ------------------------------------------------------------------ columns
def columns_of(custom: List[dict], hidden: Iterable[str], order: Optional[List[str]] = None) -> List[dict]:
    hide = set(hidden)
    out = [dict(c, custom=False, hidden=c["key"] in hide, editOpen=bool(c.get("editOpen")), editClosed=bool(c.get("editClosed")))
           for c in BASE_COLUMNS]
    for c in custom:
        manual = c.get("kind") == "manual"
        out.append({"key": c["key"], "uz": c["label"], "ru": c["label"], "type": c.get("format") or "money", "custom": True,
                    "kind": c.get("kind"), "formula": c.get("formula") or "", "addToTotal": bool(c.get("addToTotal")),
                    "from": c.get("from") or "", "scope": c.get("scope") or SCOPE_ONWARD,
                    "hidden": c["key"] in hide, "editOpen": manual, "editClosed": manual})
    if order:
        place = {k: i for i, k in enumerate(order)}
        natural = {c["key"]: i for i, c in enumerate(out)}
        out.sort(key=lambda c: (place.get(c["key"], len(place) + natural[c["key"]]),))
    return out


# ------------------------------------------------------------------ which months an own column belongs to
# Owner 20.11: a column is made for a month. "month" (the default) — only that month; "onward" — that month and the
# ones after it. A closed month never changes: it keeps the columns it was closed with (its snapshot). A column saved
# before scopes existed (no "from") keeps its old meaning: every open month.
SCOPE_MONTH, SCOPE_ONWARD = "month", "onward"


def applies(c: dict, month: date) -> bool:
    start = c.get("from")
    if not start:
        return True
    key = month.strftime("%Y-%m")
    return key == start if (c.get("scope") or SCOPE_ONWARD) == SCOPE_MONTH else key >= start


def scoped(custom: List[dict], month: date) -> List[dict]:
    """The own columns of an open month, in order; a formula reading a column this month does not have drops out."""
    out: List[dict] = []
    known = [k for k in BASE_KEYS if k not in FILTERS]
    for c in custom:
        if not applies(c, month):
            continue
        if c.get("kind") == "formula":
            try:
                formula.check(c.get("formula") or "", known + [x["key"] for x in out])
            except formula.FormulaError:
                continue
        out.append(c)
    return out


AFTER_TOTAL = frozenset({"qolga", "karta", "naqd"})


def check_custom(items: Any, month: Optional[date] = None, existing: Optional[List[dict]] = None) -> List[dict]:
    if not isinstance(items, list) or len(items) > MAX_CUSTOM:
        raise HrError(f"customColumns: up to {MAX_CUSTOM}", "validation", 400, {"customColumns": "list"})
    out: List[dict] = []
    known = [k for k in BASE_KEYS if k not in FILTERS]
    for i, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise HrError("customColumns: objects", "validation", 400, {"customColumns": "item"})
        label = str(raw.get("label") or "").strip()[:60]
        if not label:
            raise HrError("column name required", "validation", 400, {f"customColumns.{i}.label": "required"})
        key = str(raw.get("key") or "").strip().lower()
        if not key:
            key = re.sub(r"[^a-z0-9_]", "", re.sub(r"\s+", "_", label.lower().replace("ʻ", "").replace("ʼ", "").replace("'", "")))[:24] or f"ustun{i + 1}"
            if not key[0].isalpha():
                key = f"u_{key}"[:24]
        if not _KEY.match(key) or key in BASE_KEYS or key in {c["key"] for c in out}:
            key = f"ustun{i + 1}"
            n = i + 1
            while key in BASE_KEYS or key in {c["key"] for c in out}:
                n += 1
                key = f"ustun{n}"
        kind = raw.get("kind")
        if kind not in ("manual", "formula"):
            raise HrError("kind: manual | formula", "validation", 400, {f"customColumns.{i}.kind": "choice"})
        fmt = raw.get("format") or "money"
        if fmt not in ("money", "number"):
            raise HrError("format: money | number", "validation", 400, {f"customColumns.{i}.format": "choice"})
        item = {"key": key, "label": label, "kind": kind, "format": fmt}
        scope = raw.get("scope") or SCOPE_MONTH
        if scope not in (SCOPE_MONTH, SCOPE_ONWARD):
            raise HrError("scope: month | onward", "validation", 400, {f"customColumns.{i}.scope": "choice"})
        old = next((c for c in (existing or []) if c.get("key") == key), None)
        legacy = old is not None and not old.get("from") and not raw.get("from")      # saved before scopes: keep as is
        start = "" if legacy else (str(raw.get("from") or "").strip() or (month.strftime("%Y-%m") if month else ""))
        if start:
            first = parse_month(start)
            if (old is None or old.get("from") != start) and _closed(first):
                raise HrError(f"«{label}»: {start} is closed — a closed month keeps its columns", "state", 409,
                              {f"customColumns.{i}.from": "closed"})
            item["from"], item["scope"] = start, scope
        if kind == "formula":
            text = str(raw.get("formula") or "").strip()
            add = bool(raw.get("addToTotal")) and fmt == "money"
            # added to "in hand": it is counted before the total, so it may not read the total or what follows from it
            readable = ([k for k in known if k not in AFTER_TOTAL] + [c["key"] for c in out if c["kind"] == "manual" or c.get("addToTotal")]
                        if add else known + [c["key"] for c in out])
            if add:
                item["addToTotal"] = True
            try:
                formula.check(text, readable)
            except formula.FormulaError as exc:
                raise HrError(f"«{label}»: {exc}", "validation", 400, {f"customColumns.{i}.formula": str(exc)})
            item["formula"] = text if text.startswith("=") else f"={text}"
        else:
            item["addToTotal"] = bool(raw.get("addToTotal")) and fmt == "money"
        out.append(item)
    return out


# ------------------------------------------------------------------ the pure computation
def compute(inputs: List[dict], custom: List[dict]) -> List[dict]:
    """Every row's values from its inputs and the month's own columns. The one function the page, the closing and the
    finance API use."""
    compiled = [(c, formula.parse(c["formula"])) for c in custom if c.get("kind") == "formula" and not c.get("addToTotal")]
    before_total = [(c, formula.parse(c["formula"])) for c in custom if c.get("kind") == "formula" and c.get("addToTotal")]
    manual = [c for c in custom if c.get("kind") == "manual"]
    rows = []
    for r in inputs:
        oklad = int(r.get("oklad") or 0)
        ish_kuni = int(r.get("ishKuni") or 0)
        employed = int(r.get("employedDays") if r.get("employedDays") is not None else ish_kuni)
        kelmagan = max(0, int(r.get("kelmagan") or 0))
        paid = max(0, min(employed, ish_kuni) - kelmagan)
        oklad_davomat = round_som(Decimal(oklad) * paid / ish_kuni) if ish_kuni > 0 else oklad
        bonus = int(r.get("bonus") or 0)
        kpi_foiz = Decimal(str(r.get("kpiFoiz") or 0))
        kpi = round_som(Decimal(oklad_davomat) * kpi_foiz / 100)
        values: Dict[str, Any] = {
            "filial": r.get("filial") or "", "bolim": r.get("bolim") or "", "lavozim": r.get("lavozim") or "",
            "oklad": oklad, "ish_kuni": ish_kuni, "kelmagan": kelmagan, "ushlanma": oklad - oklad_davomat,
            "oklad_davomat": oklad_davomat, "bonus": bonus, "kpi_foiz": float(kpi_foiz), "kpi": kpi,
        }
        own = r.get("manual") or {}
        extra = 0
        for c in manual:
            v = own.get(c["key"])
            num = None if v is None else Decimal(str(v))
            values[c["key"]] = None if num is None else (round_som(num) if c.get("format") == "money" else float(num))
            if c.get("addToTotal") and num is not None:
                extra += round_som(num)
        # a formula added to "in hand" is counted before it (it cannot read qolga / karta / naqd: checked on save)
        for c, node in before_total:
            env = {k: (Decimal(str(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else None) for k, v in values.items()}
            res = formula.evaluate(node, env)
            values[c["key"]] = None if res is None else (round_som(res) if c.get("format") == "money" else float(res))
            if res is not None and c.get("format") == "money":
                extra += round_som(res)
        qolga = oklad_davomat + bonus + kpi + extra
        karta = r.get("karta")
        values["qolga"] = qolga
        values["karta"] = None if karta is None else int(karta)
        values["naqd"] = None if karta is None else qolga - int(karta)
        env = {k: (Decimal(str(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else None) for k, v in values.items()}
        for c, node in compiled:
            res = formula.evaluate(node, env)
            if res is None:
                values[c["key"]] = None
            elif c.get("format") == "money":
                values[c["key"]] = round_som(res)
            else:
                values[c["key"]] = float(res.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            env[c["key"]] = None if values[c["key"]] is None else Decimal(str(values[c["key"]]))
        rows.append({"employeeId": r["employeeId"], "name": r.get("name") or "", "employeeNo": r.get("employeeNo") or "",
                     "kartaSource": r.get("kartaSource") or ("none" if karta is None else "manual"),
                     "noAttendance": bool(r.get("noAttendance")), "note": r.get("note") or "",
                     "kpiOwn": bool(r.get("kpiOwn")), "bonuses": r.get("bonuses") or [], "values": values})
    return rows


def totals_of(rows: List[dict], cols: List[dict]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for c in cols:
        if c["type"] not in NUMERIC_TYPES:
            continue
        vals = [r["values"].get(c["key"]) for r in rows]
        nums = [v for v in vals if v is not None]
        if c["type"] == "percent":
            out[c["key"]] = round(sum(nums) / len(nums), 2) if nums else None
        elif c["type"] == "number":
            out[c["key"]] = round(sum(Decimal(str(v)) for v in nums), 2) if nums else 0
            out[c["key"]] = float(out[c["key"]])
        else:
            out[c["key"]] = int(sum(nums))
    return out


def group_totals(rows: List[dict], cols: List[dict], by: str) -> List[dict]:
    groups: Dict[str, List[dict]] = defaultdict(list)
    for r in rows:
        groups[r["values"].get(by) or "—"].append(r)
    return [{"name": name, "count": len(items), "totals": totals_of(items, cols)} for name, items in sorted(groups.items())]


# ------------------------------------------------------------------ inputs of an open month
def _employees(month: date):
    end = month_end(month)
    return (EmployeeProfile.objects
            .filter(Q(status__in=PAID_STATUSES) | Q(status="INACTIVE", payroll_profile__last_working_date__gte=month))
            .exclude(hired_at__gt=end)
            .exclude(payroll_profile__last_working_date__lt=month)
            .select_related("office", "department", "job_title", "work_schedule", "payroll_profile")
            .order_by("office__name", "department__name", "first_name", "last_name", "id"))


def _holidays(month: date) -> Dict[Optional[int], set]:
    from hrapp.apps.hr.time_off.models import Holiday
    end = month_end(month)
    out: Dict[Optional[int], set] = defaultdict(set)
    for h in Holiday.objects.filter(date_from__lte=end, date_to__gte=month):
        d = max(h.date_from, month)
        while d <= min(h.date_to, end):
            out[h.office_id].add(d)
            d += timedelta(days=1)
    return out


def _workdays(emp: EmployeeProfile, month: date, holidays: Dict[Optional[int], set]) -> List[date]:
    off = set(emp.work_schedule.days_off) if emp.work_schedule_id and emp.work_schedule.days_off else set(DEFAULT_DAYS_OFF)
    closed = holidays.get(None, set()) | holidays.get(emp.office_id, set())
    end = month_end(month)
    out, d = [], month
    while d <= end:
        if d.isoweekday() not in off and d not in closed:
            out.append(d)
        d += timedelta(days=1)
    return out


def _attendance(month: date, ids: List[int]) -> Dict[int, Dict[date, str]]:
    from hrapp.apps.hr.attendance.models import AttendanceRecord
    out: Dict[int, Dict[date, str]] = defaultdict(dict)
    for emp_id, day, kind in (AttendanceRecord.objects.filter(employee_id__in=ids, work_date__gte=month, work_date__lte=month_end(month))
                              .exclude(status="REJECTED").values_list("employee_id", "work_date", "kind")):
        prev = out[emp_id].get(day)
        if prev is None or prev == "ABSENT":
            out[emp_id][day] = kind
    return out


def _salaries(ids: List[int]) -> Dict[int, List[SalaryChange]]:
    out: Dict[int, List[SalaryChange]] = defaultdict(list)
    for c in SalaryChange.objects.filter(employee_id__in=ids).order_by("effective_from", "id"):
        out[c.employee_id].append(c)
    return out


def _salary_on(changes: List[SalaryChange], profile: Optional[PayrollProfile], day: date) -> int:
    last = None
    for c in changes:
        if c.effective_from > day:
            break
        last = c
    if last is not None:
        return last.new_amount
    if changes:
        return changes[0].old_amount
    return profile.base_salary if profile else 0


def _profile(emp: EmployeeProfile) -> Optional[PayrollProfile]:
    try:
        return emp.payroll_profile
    except PayrollProfile.DoesNotExist:
        return None


def build_inputs(month: date, people=None) -> List[dict]:
    cfg = config()
    end = month_end(month)
    today = _today()
    emps = list(people if people is not None else _employees(month))
    ids = [e.id for e in emps]
    holidays = _holidays(month)
    att = _attendance(month, ids)
    sal = _salaries(ids)
    bonuses: Dict[int, List[SheetBonus]] = defaultdict(list)
    for b in SheetBonus.objects.filter(month=month, employee_id__in=ids, cancelled_at__isnull=True).order_by("id"):
        bonuses[b.employee_id].append(b)
    cells: Dict[int, Dict[str, SheetCell]] = defaultdict(dict)
    for c in SheetCell.objects.filter(month=month, employee_id__in=ids):
        cells[c.employee_id][c.column] = c
    custom_manual = {c["key"] for c in cfg.custom_columns if c.get("kind") == "manual"}
    out: List[dict] = []
    for e in emps:
        prof = _profile(e)
        last_day = prof.last_working_date if prof and prof.last_working_date else None
        workdays = _workdays(e, month, holidays)
        first = max(month, e.hired_at) if e.hired_at else month
        last = min(end, last_day) if last_day else end
        employed = [d for d in workdays if first <= d <= last]
        marks = att.get(e.id, {})
        tracked = bool(marks)
        absent = 0
        for d in employed:
            kind = marks.get(d)
            if kind == "ABSENT" or (kind is None and tracked and d < today):
                absent += 1
        oklad = _salary_on(sal.get(e.id, []), prof, min(end, last)) // 100
        own = cells.get(e.id, {})
        kpi_cell = own.get("kpi_foiz")
        kpi_foiz = kpi_cell.value if kpi_cell else cfg.kpi_percent
        note = []
        if e.hired_at and e.hired_at > month:
            note.append(f"hired:{e.hired_at.isoformat()}")
        if last_day and last_day < end:
            note.append(f"left:{last_day.isoformat()}")
        card = own.get("karta")
        out.append({
            "employeeId": e.id, "name": e.full_name, "employeeNo": f"XOD-{e.id:03d}",
            "filial": e.office.name if e.office_id else "", "bolim": e.department.name if e.department_id else "",
            "lavozim": e.job_title.name if e.job_title_id else "",
            "oklad": oklad, "ishKuni": len(workdays), "employedDays": len(employed), "kelmagan": absent,
            "noAttendance": not tracked,
            "bonus": sum(b.amount for b in bonuses.get(e.id, [])),
            "bonuses": [{"id": b.id, "amount": b.amount, "reason": b.reason, "by": b.created_by, "at": b.created_at.isoformat()}
                        for b in bonuses.get(e.id, [])],
            "kpiFoiz": str(kpi_foiz), "kpiOwn": kpi_cell is not None,
            "karta": int(card.value) if card else None, "kartaSource": (card.source if card else None),
            "manual": {k: str(c.value) for k, c in own.items() if k in custom_manual},
            "note": ",".join(note),
        })
    # the card amounts 1C does not have typed: from the adapter, on the row's total
    missing = [r for r in out if r["karta"] is None]
    if missing:
        src = onec.source()
        totals = {row["employeeId"]: row["values"]["qolga"] for row in compute(missing, scoped(cfg.custom_columns, month))}
        amounts = src.card_amounts(month, [(r["employeeId"], totals[r["employeeId"]]) for r in missing])
        for r in missing:
            v = amounts.get(r["employeeId"])
            r["karta"] = v
            r["kartaSource"] = src.name if v is not None else "none"
    return out


# ------------------------------------------------------------------ the sheet as the page and the API read it
def _month_row(month: date) -> Optional[SheetMonth]:
    return SheetMonth.objects.filter(month=month).first()


def _closed(month: date) -> bool:
    return SheetMonth.objects.filter(month=month, status=SheetMonthStatus.CLOSED).exists()


def _active_request(m: Optional[SheetMonth]) -> Optional[SheetEditRequest]:
    if m is None:
        return None
    return m.edit_requests.filter(status=EditRequestStatus.APPROVED).order_by("-id").first()


def order_of(month: date) -> List[str]:
    m = _month_row(month)
    if m is not None and m.status == SheetMonthStatus.CLOSED:
        return list((m.snapshot or {}).get("order") or [])
    return list(config().order or [])


def state_of(month: date) -> Tuple[List[dict], List[dict], List[str], Optional[SheetMonth]]:
    """(inputs, custom columns, hidden keys, the closed month row or None) — closed: the snapshot."""
    m = _month_row(month)
    if m is not None and m.status == SheetMonthStatus.CLOSED:
        snap = m.snapshot or {}
        return list(snap.get("rows") or []), list(snap.get("custom") or []), list(snap.get("hidden") or []), m
    cfg = config()
    return build_inputs(month), scoped(list(cfg.custom_columns), month), list(cfg.hidden), None


def _filtered(rows: List[dict], filters: Dict[str, str]) -> List[dict]:
    out = rows
    for key in FILTERS:
        want = (filters.get(key) or "").strip()
        if want:
            out = [r for r in out if (r["values"].get(key) or "") == want]
    return out


def sheet(caller: Optional[HrCaller], month: date, filters: Optional[Dict[str, str]] = None) -> dict:
    inputs, custom, hidden, closed = state_of(month)
    if caller is not None and not caller.is_operator:
        visible = set(caller.visible().values_list("id", flat=True))
        inputs = [r for r in inputs if r["employeeId"] in visible]
    cols = columns_of(custom, hidden, order_of(month))
    rows = compute(inputs, custom)
    options = {k: sorted({r["values"].get(k) for r in rows if r["values"].get(k)}) for k in FILTERS}
    shown = _filtered(rows, filters or {})
    active = _active_request(closed)
    cfg = config()
    return {
        "month": month.strftime("%Y-%m"), "label": month_label(month),
        "status": "CLOSED" if closed else "OPEN",
        "closedAt": closed.closed_at.isoformat() if closed and closed.closed_at else None,
        "closedBy": closed.closed_by if closed else "", "edited": bool(closed and closed.edited),
        "editing": active is not None, "editRequestId": active.id if active else None,
        "pendingRequest": bool(closed and closed.edit_requests.filter(status=EditRequestStatus.PENDING).exists()),
        "kpiPercent": float(cfg.kpi_percent), "defaultTotal": DEFAULT_TOTAL,
        "onec": onec.source().name,
        "columns": cols, "rows": shown, "count": len(shown), "countAll": len(rows),
        "totals": totals_of(shown, cols), "options": options,
        "byFilial": group_totals(shown, cols, "filial"), "byBolim": group_totals(shown, cols, "bolim"),
        "confirmWord": MONTH_NAMES_UZ[month.month - 1],
        # every own column of the company with its months, for "Ustunlar" (an open month only shows its own)
        "allCustom": [] if closed else [dict(c, scope=c.get("scope") or SCOPE_ONWARD, here=applies(c, month)) for c in cfg.custom_columns],
    }


# ------------------------------------------------------------------ open-month changes
def _require_open(month: date) -> None:
    m = _month_row(month)
    if m is not None and m.status == SheetMonthStatus.CLOSED:
        raise HrError("the month is closed: ask finance to allow a change", "state", 409)


def _employee(caller: HrCaller, emp_id: Any) -> EmployeeProfile:
    if isinstance(emp_id, bool) or not isinstance(emp_id, int):
        try:
            emp_id = int(emp_id)
        except (TypeError, ValueError):
            raise HrError("employeeId", "validation", 400, {"employeeId": "required"})
    emp = caller.visible().filter(id=emp_id).first()
    if emp is None:
        raise HrError("employee not found", "not_found", 404)
    return emp


def _row_total(month: date, emp_id: int) -> Optional[int]:
    inputs, custom, _, _ = state_of(month)
    for r in compute([x for x in inputs if x["employeeId"] == emp_id], custom):
        return r["values"]["qolga"]
    return None


@transaction.atomic
def add_bonus(caller: HrCaller, month: date, body: dict, actor: str) -> dict:
    _require_open(month)
    emp = _employee(caller, body.get("employeeId"))
    amount = _dec(body.get("amount"), "amount", Decimal(1), Decimal("1e11"))
    reason = str(body.get("reason") or "").strip()[:300]
    if not reason:
        raise HrError("reason required", "validation", 400, {"reason": "required"})
    before = _row_total(month, emp.id)
    b = SheetBonus.objects.create(month=month, employee=emp, amount=round_som(amount), reason=reason, created_by=actor)
    SheetChange.objects.create(month=month, employee=emp, employee_name=emp.full_name, column="bonus", before="",
                               after=str(b.amount), total_before=before, total_after=_row_total(month, emp.id),
                               note=reason, changed_by=actor)
    return {"id": b.id, "amount": b.amount}


@transaction.atomic
def cancel_bonus(caller: HrCaller, bonus_id: int, actor: str) -> dict:
    b = SheetBonus.objects.filter(id=bonus_id, cancelled_at__isnull=True).first()
    if b is None or not caller.visible().filter(id=b.employee_id).exists():
        raise HrError("bonus not found", "not_found", 404)
    _require_open(b.month)
    before = _row_total(b.month, b.employee_id)
    b.cancelled_at, b.cancelled_by = timezone.now(), actor
    b.save(update_fields=["cancelled_at", "cancelled_by"])
    SheetChange.objects.create(month=b.month, employee_id=b.employee_id, employee_name=b.employee.full_name, column="bonus",
                               before=str(b.amount), after="", total_before=before, total_after=_row_total(b.month, b.employee_id),
                               note=f"bekor: {b.reason}", changed_by=actor)
    return {"ok": True}


def _editable(custom: List[dict], closed: bool) -> Dict[str, dict]:
    cols = columns_of(custom, [])
    flag = "editClosed" if closed else "editOpen"
    return {c["key"]: c for c in cols if c.get(flag)}


@transaction.atomic
def set_cell(caller: HrCaller, month: date, body: dict, actor: str) -> dict:
    """An open month: a manual column, the person's KPI % or card amount (empty value = back to the rule / 1C). A
    closed month: only under an approved request, any editable input, logged with before/after."""
    m = SheetMonth.objects.select_for_update().filter(month=month).first()
    closed = m is not None and m.status == SheetMonthStatus.CLOSED
    emp = _employee(caller, body.get("employeeId"))
    column = str(body.get("column") or "")
    raw = body.get("value")
    if closed:
        req = _active_request(m)
        if req is None:
            raise HrError("the month is closed: finance has not allowed a change", "state", 409)
        snap = dict(m.snapshot or {})
        rows = list(snap.get("rows") or [])
        custom = list(snap.get("custom") or [])
        allowed = _editable(custom, True)
        if column not in allowed:
            raise HrError(f"{column}: not editable", "validation", 400, {"column": "readonly"})
        idx = next((i for i, r in enumerate(rows) if r["employeeId"] == emp.id), None)
        if idx is None:
            raise HrError("this person is not in the closed month", "not_found", 404)
        row = dict(rows[idx])
        before_total = compute([row], custom)[0]["values"]["qolga"]
        field = {"oklad": "oklad", "kelmagan": "kelmagan", "bonus": "bonus", "kpi_foiz": "kpiFoiz", "karta": "karta"}.get(column)
        if field:
            old = row.get(field)
            if column == "kpi_foiz":
                new: Any = str(_dec(raw, "value", Decimal(0), Decimal(100)))
            elif column == "karta" and (raw is None or raw == ""):
                new = None
            elif column == "kelmagan":
                new = int(_dec(raw, "value", Decimal(0), Decimal(31)))
            else:
                new = round_som(_dec(raw, "value", Decimal(0), Decimal("1e11")))
            row[field] = new
            if column == "karta":
                row["kartaSource"] = "manual" if new is not None else "none"
        else:
            manual = dict(row.get("manual") or {})
            old = manual.get(column)
            new = None if raw is None or raw == "" else str(_dec(raw, "value"))
            if new is None:
                manual.pop(column, None)
            else:
                manual[column] = new
            row["manual"] = manual
        rows[idx] = row
        snap["rows"] = rows
        m.snapshot, m.edited = snap, True
        m.save(update_fields=["snapshot", "edited", "updated_at"])
        after_total = compute([row], custom)[0]["values"]["qolga"]
        SheetChange.objects.create(month=month, request=req, employee=emp, employee_name=emp.full_name, column=column,
                                   before="" if old is None else str(old), after="" if new is None else str(new),
                                   total_before=before_total, total_after=after_total, note=str(body.get("note") or "")[:300],
                                   changed_by=actor)
        req.changes_count += 1
        req.save(update_fields=["changes_count"])
        return {"ok": True, "qolga": after_total}
    cfg = config()
    allowed = _editable(scoped(cfg.custom_columns, month), False)
    if column not in allowed:
        raise HrError(f"{column}: not editable", "validation", 400, {"column": "readonly"})
    before = _row_total(month, emp.id)
    cell = SheetCell.objects.filter(month=month, employee=emp, column=column).first()
    old = None if cell is None else str(cell.value)
    if raw is None or raw == "":
        if cell is not None:
            cell.delete()
        new = None
    else:
        high = Decimal(100) if column == "kpi_foiz" else Decimal("1e11")
        low = Decimal(0) if column in ("kpi_foiz", "karta") else Decimal("-1e11")
        value = _dec(raw, "value", low, high)
        SheetCell.objects.update_or_create(month=month, employee=emp, column=column,
                                           defaults={"value": value, "source": "manual", "updated_by": actor})
        new = str(value)
    SheetChange.objects.create(month=month, employee=emp, employee_name=emp.full_name, column=column,
                               before=old or "", after=new or "", total_before=before, total_after=_row_total(month, emp.id),
                               changed_by=actor)
    return {"ok": True}


def import_cards(caller: HrCaller, month: date, items: Any, actor: str) -> dict:
    """1C amounts typed or pasted as [{employeeNo|employeeId, amount}] (until a real 1C adapter reads them)."""
    _require_open(month)
    if not isinstance(items, list) or not items or len(items) > 2000:
        raise HrError("items: a list", "validation", 400, {"items": "list"})
    people = {f"XOD-{e.id:03d}": e for e in caller.visible()}
    by_id = {e.id: e for e in people.values()}
    done, unknown = 0, []
    with transaction.atomic():
        for it in items:
            if not isinstance(it, dict):
                continue
            emp = by_id.get(it.get("employeeId")) if it.get("employeeId") is not None else people.get(str(it.get("employeeNo") or "").strip())
            if emp is None:
                unknown.append(str(it.get("employeeNo") or it.get("employeeId") or "")[:40])
                continue
            value = _dec(it.get("amount"), "amount", Decimal(0), Decimal("1e11"))
            SheetCell.objects.update_or_create(month=month, employee=emp, column="karta",
                                               defaults={"value": value, "source": "1c", "updated_by": actor})
            done += 1
    return {"imported": done, "unknown": unknown}


@transaction.atomic
def save_config(body: dict, actor: str, may_admin: bool) -> dict:
    cfg = SheetConfig.objects.select_for_update().filter(id=config().id).first()
    if "customColumns" in body:
        month = parse_month(body["month"]) if body.get("month") else _today().replace(day=1)
        cfg.custom_columns = check_custom(body["customColumns"], month, list(cfg.custom_columns))
    if "hidden" in body:
        keys = {c["key"] for c in columns_of(cfg.custom_columns, [])}
        hidden = body["hidden"]
        if not isinstance(hidden, list) or not all(isinstance(k, str) for k in hidden):
            raise HrError("hidden: a list of keys", "validation", 400, {"hidden": "list"})
        cfg.hidden = [k for k in hidden if k in keys and k != DEFAULT_TOTAL]
    if "order" in body:
        order = body["order"]
        if not isinstance(order, list) or not all(isinstance(k, str) for k in order) or len(order) > 200:
            raise HrError("order: a list of keys", "validation", 400, {"order": "list"})
        keys = {c["key"] for c in columns_of(cfg.custom_columns, [])}
        cfg.order = list(dict.fromkeys(k for k in order if k in keys))
    if "kpiPercent" in body:
        if not may_admin:
            raise HrError("the KPI percent is a payroll setting", "forbidden", 403)
        cfg.kpi_percent = _dec(body["kpiPercent"], "kpiPercent", Decimal(0), Decimal(100))
    cfg.updated_by = actor
    cfg.save()
    return {"hidden": cfg.hidden, "customColumns": cfg.custom_columns, "order": cfg.order, "kpiPercent": float(cfg.kpi_percent)}


def check_formula(text: Any, custom: Any = None, month: Optional[date] = None, column: Any = None) -> dict:
    """A formula as it is typed: ok or the parser's error; with a month and the draft column, its value for the first
    three people of that month and what their "in hand" becomes (the column dialog's preview)."""
    known = [k for k in BASE_KEYS if k not in FILTERS] + [c.get("key") for c in (custom or []) if isinstance(c, dict) and c.get("key")]
    try:
        formula.check(str(text or ""), known)
    except formula.FormulaError as exc:
        return {"ok": False, "error": str(exc)}
    out: Dict[str, Any] = {"ok": True}
    if month is not None and isinstance(column, dict):
        inputs, current, _, _ = state_of(month)
        draft = dict(column, key="", scope=SCOPE_MONTH, **{"from": month.strftime("%Y-%m")})
        try:
            cols = check_custom([*[dict(c) for c in current], draft], None, current)
        except HrError as exc:
            return {"ok": False, "error": str(exc)}
        new = cols[-1]
        sample = sorted(inputs, key=lambda r: r.get("name") or "")[:3]
        was = {r["employeeId"]: r["values"]["qolga"] for r in compute(sample, current)}
        out["preview"] = [{"name": r["name"], "value": r["values"].get(new["key"]), "qolgaBefore": was[r["employeeId"]],
                           "qolga": r["values"]["qolga"]} for r in compute(sample, cols)]
    return out


# ------------------------------------------------------------------ closing the month
def close_preview(month: date) -> dict:
    s = sheet(None, month)
    return {"month": s["month"], "label": s["label"], "status": s["status"], "count": s["countAll"], "totals": s["totals"],
            "byFilial": s["byFilial"], "columns": [c for c in s["columns"] if c["type"] in NUMERIC_TYPES],
            "confirmWord": s["confirmWord"], "noAttendance": sum(1 for r in s["rows"] if r["noAttendance"]),
            "kartaDemo": sum(1 for r in s["rows"] if r["kartaSource"] == "1c_demo")}


@transaction.atomic
def close_month(month: date, body: dict, actor: str) -> dict:
    word = str(body.get("confirm") or "").strip().lower()
    accepted = {MONTH_NAMES_UZ[month.month - 1], MONTH_NAMES_RU[month.month - 1], month.strftime("%Y-%m")}
    if word not in accepted:
        raise HrError("type the month's name to confirm", "validation", 400, {"confirm": "mismatch"})
    if body.get("acknowledged") is not True:
        raise HrError("confirm that it goes to finance", "validation", 400, {"acknowledged": "required"})
    if month > _today().replace(day=1):
        raise HrError("a future month cannot be closed", "state", 409)
    m = SheetMonth.objects.select_for_update().filter(month=month).first()
    if m is not None and m.status == SheetMonthStatus.CLOSED:
        raise HrError("already closed", "state", 409)
    cfg = config()
    inputs = build_inputs(month)
    snapshot = {"custom": scoped(list(cfg.custom_columns), month), "hidden": list(cfg.hidden), "order": list(cfg.order or []), "kpiPercent": str(cfg.kpi_percent), "rows": inputs}
    if m is None:
        m = SheetMonth(month=month)
    m.status, m.snapshot, m.closed_at, m.closed_by, m.edited = SheetMonthStatus.CLOSED, snapshot, timezone.now(), actor, False
    m.save()
    totals = totals_of(compute(inputs, snapshot["custom"]), columns_of(snapshot["custom"], []))
    SheetChange.objects.create(month=month, column="__close__", after="CLOSED", total_after=totals.get("qolga"),
                               note=f"{len(inputs)} xodim", changed_by=actor)
    return {"month": month.strftime("%Y-%m"), "status": "CLOSED", "count": len(inputs), "qolga": totals.get("qolga")}


# ------------------------------------------------------------------ the archive: edit requests, decisions, the journal
def request_json(r: SheetEditRequest) -> dict:
    status = r.status
    unused = status == EditRequestStatus.APPROVED or (status == EditRequestStatus.DONE and r.changes_count == 0)
    return {"id": r.id, "month": r.month.month.strftime("%Y-%m"), "reason": r.reason, "status": status, "unused": unused,
            "requestedBy": r.requested_by, "requestedAt": r.requested_at.isoformat(), "decidedBy": r.decided_by,
            "decidedAt": r.decided_at.isoformat() if r.decided_at else None, "decisionNote": r.decision_note,
            "finishedAt": r.finished_at.isoformat() if r.finished_at else None, "changes": r.changes_count}


def change_json(c: SheetChange) -> dict:
    return {"id": c.id, "month": c.month.strftime("%Y-%m"), "requestId": c.request_id, "employeeId": c.employee_id,
            "employee": c.employee_name, "column": c.column, "before": c.before, "after": c.after,
            "totalBefore": c.total_before, "totalAfter": c.total_after, "note": c.note, "by": c.changed_by,
            "at": c.changed_at.isoformat()}


def months_list(with_open: bool = False) -> List[dict]:
    """Closed months, newest first; with_open adds this month while it is still open (the archive page and the MCP)."""
    out = []
    for m in SheetMonth.objects.all().order_by("-month"):
        inputs = (m.snapshot or {}).get("rows") or []
        custom = (m.snapshot or {}).get("custom") or []
        totals = totals_of(compute(inputs, custom), columns_of(custom, []))
        reqs = list(m.edit_requests.all())
        out.append({"month": m.month.strftime("%Y-%m"), "label": month_label(m.month), "status": m.status,
                    "closedAt": m.closed_at.isoformat() if m.closed_at else None, "closedBy": m.closed_by, "edited": m.edited,
                    "count": len(inputs), "qolga": totals.get("qolga", 0), "karta": totals.get("karta", 0),
                    "pending": sum(1 for r in reqs if r.status == EditRequestStatus.PENDING),
                    "editing": any(r.status == EditRequestStatus.APPROVED for r in reqs)})
    current = _today().replace(day=1)
    if with_open and not any(i["month"] == current.strftime("%Y-%m") for i in out):
        s = sheet(None, current)
        out.insert(0, {"month": s["month"], "label": s["label"], "status": "OPEN", "closedAt": None, "closedBy": "",
                       "count": s["countAll"], "qolga": s["totals"].get("qolga", 0), "karta": s["totals"].get("karta", 0),
                       "edited": False, "pending": 0, "editing": False})
    return out


def requests_list(month: Optional[date] = None, status: Optional[str] = None) -> List[dict]:
    qs = SheetEditRequest.objects.select_related("month").order_by("-requested_at", "-id")
    if month:
        qs = qs.filter(month__month=month)
    if status:
        qs = qs.filter(status=status)
    return [request_json(r) for r in qs[:500]]


def changes_list(month: Optional[date] = None, limit: int = 500) -> List[dict]:
    qs = SheetChange.objects.order_by("-changed_at", "-id")
    if month:
        qs = qs.filter(month=month)
    return [change_json(c) for c in qs[:limit]]


@transaction.atomic
def request_edit(month: date, body: dict, actor: str) -> dict:
    m = SheetMonth.objects.select_for_update().filter(month=month, status=SheetMonthStatus.CLOSED).first()
    if m is None:
        raise HrError("only a closed month needs finance's approval", "state", 409)
    reason = str(body.get("reason") or "").strip()[:1000]
    if len(reason) < 5:
        raise HrError("the reason is required", "validation", 400, {"reason": "required"})
    if m.edit_requests.filter(status__in=[EditRequestStatus.PENDING, EditRequestStatus.APPROVED]).exists():
        raise HrError("a request for this month is already open", "conflict", 409)
    r = SheetEditRequest.objects.create(month=m, reason=reason, requested_by=actor)
    return request_json(r)


@transaction.atomic
def decide(request_id: Any, body: dict, actor: str) -> dict:
    if isinstance(request_id, bool) or not isinstance(request_id, int):
        raise HrError("request: an id", "validation", 400, {"request": "required"})
    r = SheetEditRequest.objects.select_for_update().select_related("month").filter(id=request_id).first()
    if r is None:
        raise HrError("request not found", "not_found", 404)
    if r.status != EditRequestStatus.PENDING:
        raise HrError(f"already {r.status}", "state", 409)
    decision = body.get("decision")
    if decision not in ("approve", "reject"):
        raise HrError("decision: approve | reject", "validation", 400, {"decision": "choice"})
    if actor and actor == r.requested_by:
        raise HrError("the one who asked does not decide", "forbidden", 403)
    note = str(body.get("note") or "").strip()[:1000]
    if decision == "reject" and not note:
        raise HrError("say why it is rejected", "validation", 400, {"note": "required"})
    r.status = EditRequestStatus.APPROVED if decision == "approve" else EditRequestStatus.REJECTED
    r.decided_by, r.decided_at, r.decision_note = actor, timezone.now(), note
    r.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    SheetChange.objects.create(month=r.month.month, request=r, column="__decision__", after=r.status, note=note, changed_by=actor)
    return request_json(r)


@transaction.atomic
def finish_edit(month: date, actor: str) -> dict:
    m = SheetMonth.objects.filter(month=month, status=SheetMonthStatus.CLOSED).first()
    r = _active_request(m)
    if r is None:
        raise HrError("no approved request is open", "state", 409)
    r = SheetEditRequest.objects.select_for_update().get(id=r.id)
    r.status, r.finished_at = EditRequestStatus.DONE, timezone.now()
    r.save(update_fields=["status", "finished_at"])
    SheetChange.objects.create(month=month, request=r, column="__finish__", after="DONE", note=f"{r.changes_count} oʻzgarish",
                               changed_by=actor)
    return request_json(r)
