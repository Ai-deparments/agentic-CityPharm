"""The salary sheet («Ish haqi jadvali», SheetMonth) as the HR agents and the HR bot see it (03.12).

The sheet is where a company's month is paid and closed (the page /payroll/employee); the older payroll periods
(PayrollPeriod) are kept for a company that still runs them, but the agents read the sheet first:

    month_status(month)       one month: open/closed, people, totals over ≥ MIN_GROUP people, per department, what
                              needs attention (no attendance, no card amount) — the hr-payroll-desk tool payroll_status
    months_overview()         the last months of the sheet the same way (without the departments)
    department_totals(month)  the payroll_summary contract's numbers (agents/data.py) for a month of the sheet
    close_reminder(today)     the text for HR in the HR bot while last month is still open (days 1–10), else None

Decision 017 holds: never a person's name or money — counts and totals over at least MIN_GROUP people only.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from hrapp.apps.hr.agents.data import MIN_GROUP, clean, safe_groups

from . import sheet
from .models import SheetMonth, SheetMonthStatus

REMIND_UNTIL_DAY = 10          # the 1st … 10th of a month: last month is reminded while it is open


def _month(value: Any) -> Optional[date]:
    """"" = the latest closed month (else this month); "YYYY-MM" or "YYYY-MM-DD"; None when it is neither."""
    text = str(value or "").strip()
    if not text:
        m = SheetMonth.objects.filter(status=SheetMonthStatus.CLOSED).order_by("-month").first()
        return m.month if m else sheet._today().replace(day=1)
    try:
        return sheet.parse_month(text)
    except Exception:  # noqa: BLE001 — HrError: not a month
        return None


def has_sheet() -> bool:
    """Whether the company uses the sheet: a closed month, or people on this month's sheet."""
    return SheetMonth.objects.exists()


def _rows(month: date):
    inputs, custom, _hidden, closed = sheet.state_of(month)
    return sheet.compute(inputs, custom), closed


def _sum(rows: List[dict], key: str) -> int:
    return sum(int(r["values"].get(key) or 0) for r in rows)


def _departments(rows: List[dict]) -> Optional[List[Dict[str, Any]]]:
    groups: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        name = r["values"].get("bolim") or None
        g = groups.setdefault(name, {"department": name, "employees": 0, "gross": 0, "net": 0})
        g["employees"] += 1
        g["gross"] += int(r["values"].get("qolga") or 0)
        g["net"] += int(r["values"].get("qolga") or 0)
    return safe_groups(list(groups.values()))


def month_status(value: Any = None) -> Dict[str, Any]:
    month = _month(value)
    if month is None:
        return {"error": "month is YYYY-MM (empty = the latest closed month)"}
    if month > sheet._today().replace(day=1):
        return {"error": "a future month has no sheet yet"}
    rows, closed = _rows(month)
    n = len(rows)
    out: Dict[str, Any] = {
        "source": "salary sheet (Ish haqi jadvali)", "month": month.strftime("%Y-%m"),
        "status": "closed" if closed else "open", "closed_at": closed.closed_at.isoformat() if closed and closed.closed_at else None,
        "edited_after_closing": bool(closed and closed.edited), "people": n, "unit": "so'm (whole)",
        "attention": {"no_attendance": sum(1 for r in rows if r["noAttendance"]),
                      "missing_transfer_amount": sum(1 for r in rows if r["values"].get("karta") is None)},
    }
    if n >= MIN_GROUP:
        out.update({"in_hand_total": _sum(rows, "qolga"), "transfer_total": _sum(rows, "karta"), "bonus_total": _sum(rows, "bonus"),
                    "kpi_total": _sum(rows, "kpi"), "attendance_deduction_total": _sum(rows, "ushlanma")})
        deps = _departments(rows)
        out["by_department"] = [{"department": d["department"], "employees": d["employees"], "in_hand_total": d["gross"]}
                                for d in deps or []]
    else:
        out["withheld"] = f"totals are withheld under {MIN_GROUP} people"
    if not closed:
        out["to_close"] = "HR closes it on the page Ish haqi → Ish haqi jadvali (typing the month's name); an agent never does"
    return clean(out)


def months_overview(limit: int = 6) -> List[Dict[str, Any]]:
    out = []
    for item in sheet.months_list(with_open=True)[:limit]:
        n = int(item["count"])
        out.append({"month": item["month"], "status": str(item["status"]).lower(), "people": n,
                    "in_hand_total": item["qolga"] if n >= MIN_GROUP else None, "edited_after_closing": item["edited"],
                    "edit_requests_waiting": item["pending"]})
    return clean(out)


def department_totals(value: Any) -> Optional[Dict[str, Any]]:
    """The payroll_summary contract's shape for a CLOSED month of the sheet (minor units, ×100), or None when the
    sheet has no closed month for it (the caller then reads the older payroll periods). {"withheld"} under 3 people."""
    text = str(value or "").strip()
    if text:
        try:
            month = sheet.parse_month(text)
        except Exception:  # noqa: BLE001
            return None
        m = SheetMonth.objects.filter(month=month, status=SheetMonthStatus.CLOSED).first()
    else:
        m = SheetMonth.objects.filter(status=SheetMonthStatus.CLOSED).order_by("-month").first()
    if m is None:
        return None
    rows, _closed = _rows(m.month)
    deps = _departments(rows)
    if deps is None:
        return {"withheld": True}
    return {"period_start": m.month.isoformat(), "period_end": sheet.month_end(m.month).isoformat(), "status": "closed",
            "currency": "UZS", "by_department": [{**d, "gross": d["gross"] * 100, "net": d["net"] * 100} for d in deps]}


def close_reminder(today: Optional[date] = None, lang: str = "uz", base: str = "") -> Optional[str]:
    """Days 1–10 of a month while last month's sheet is not closed and has people: what to tell HR (no money)."""
    today = today or sheet._today()
    if today.day > REMIND_UNTIL_DAY:
        return None
    last = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    if SheetMonth.objects.filter(month=last, status=SheetMonthStatus.CLOSED).exists():
        return None
    rows, _closed = _rows(last)
    if not rows:
        return None
    label = sheet.month_label(last)["ru" if lang == "ru" else "uz"]
    no_att = sum(1 for r in rows if r["noAttendance"])
    no_card = sum(1 for r in rows if r["values"].get("karta") is None)
    link = f"{str(base or '').rstrip('/')}/hr/payroll/employee?month={last:%Y-%m}" if base else ""
    if lang == "ru":
        text = f"Ведомость за {label} ещё не закрыта: сотрудников {len(rows)}."
        if no_att or no_card:
            text += f" Проверьте: без посещаемости — {no_att}, без суммы на карту — {no_card}."
        text += " Закрыть: Зарплата → Ведомость, «Закрыть месяц»." + (f"\n{link}" if link else "")
    else:
        text = f"{label} ish haqi jadvali hali yopilmagan: {len(rows)} xodim."
        if no_att or no_card:
            text += f" Tekshiring: davomatsiz — {no_att}, karta summasi yoʻq — {no_card}."
        text += " Yopish: Ish haqi → Ish haqi jadvali, «Oyni yopish»." + (f"\n{link}" if link else "")
    return text


def close_recipients(api: Any, front: str = "main") -> List[int]:
    """Who may close the month (hr.payroll.edit, or the owner / HR approvers) and is reachable in the HR bot."""
    from hrapp.apps.hr.agents import full
    from hrapp.apps.staff.models import Employee
    ids: List[int] = []
    for p in api.people() or []:
        key = str(p.get("telegram_id") or "").strip()
        if key.isdigit():
            ids.append(int(key))
    ids += [int(t) for t in Employee.objects.filter(status="active", telegram_id__isnull=False).values_list("telegram_id", flat=True)]
    out: List[int] = []
    for tid in dict.fromkeys(ids):
        person = api.person_on(front, tid)
        if person is None or not api.may_use(front, person):
            continue
        acc = full.access({**person, "telegram_id": tid, "in_group": False}, "payroll")
        if isinstance(acc, dict):
            continue
        if acc.everyone or (acc.principal is not None and acc.principal.can("hr.payroll.edit")):
            out.append(tid)
    return out
