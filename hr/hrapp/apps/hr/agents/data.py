"""What the HR department's AI agents may read of the HR module's tables (docs/integration/SECURITY_PLAN.md §4).

The connectors `hr-timeoff` and `hr-payroll-summary` (marketplace/connectors) answer their capability contracts
(timeoff, payroll_summary) through this module and nothing else. The rule (the owner's decision): an agent never reads
a person's sensitive record, only an approved, sanitized answer —

- every answer is built field by field (an allow-list): a row of a table, a model or its `__dict__` never passes through;
- anonymized aggregates only (the owner's decision, 2026-11-10): never a person's name, an employee or legacy id, or
  a row about one person (one person's dates, balance or pay) — only counts and totals;
- never a phone, an e-mail, an address, a passport or PINFL, a bank account or card, a salary, the kind of leave of a
  person (sick leave is a medical fact) or a reason or note someone wrote;
- a number about fewer than `MIN_GROUP` people is one person's number in disguise: small departments are shown
  together, and what cannot be shown safely is withheld;
- `clean()` is the last guard on every answer (`@guarded`): a key that names a personal field is dropped.

The tables are the HR module's own (hrapp/apps/hr/time_off and payroll: models.py) and may be missing, or shaped
differently, on a company migrated from an older version: nothing here imports their models. Every reader works through SQL on the
tables and columns `information_schema` shows (`ready()` names what is missing; the connector then answers
"unavailable" with that, never a crash and never demo data in real mode). Reads go through the company's Store
(`bind`), like the `registry` connector's.
"""

from __future__ import annotations

import re
from datetime import date
from functools import wraps
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

STORE: Any = None
MIN_GROUP = 3            # the fewest people a total, an average or a department's row may be about
OTHER = "Other departments (shown together: fewer than 3 people each)"

# A key of an answer that contains one of these never leaves (whatever a query joined in by mistake).
PERSONAL = ("phone", "salary", "bank", "iban", "swift", "passport", "pinfl", "card", "email", "address", "birth",
            "account", "telegram", "tax_id", "actual_minor", "note", "reason", "comment", "medical", "diagnos",
            "dependent", "gender", "marital", "nationality", "emergency", "avatar", "attachment")

# Short names: only as a whole word of a key (not the "inn" of "inner", not the count "employees"). No answer names or
# numbers a person (the owner's decision, 2026-11-10: anonymized aggregates only).
PERSONAL_WORDS = {"inn", "tin", "stir", "ssn", "name", "employee", "person", "fio", "xodim", "id", "handle", "manager"}

Names = Tuple[str, ...]
# What each reader needs: tables (the first name that exists) and their columns (a tuple = the first that exists).
LEAVE_REQUEST: Names = ("hr_time_off_request",)        # hrapp/apps/hr/time_off/models.py LeaveRequest
PERIOD_FK: Names = ("period_id",)                         # hrapp/apps/hr/payroll/models.py PayrollRecord
GROSS: Names = ("gross",)
NET: Names = ("net",)
NEEDS: Dict[str, List[Tuple[Names, Tuple[Union[str, Names], ...]]]] = {
    "profile": [(("hr_employee_profile",), ("id", "department_id"))],
    "department": [(("hr_department",), ("id", "name"))],
    "leave": [(LEAVE_REQUEST, ("employee_id", "leave_type_id", "date_from", "date_to", "status")),
              (("hr_leave_type",), ("id", "name"))],
    "balance": [(("hr_leave_balance",), ("employee_id", "leave_type_id", "period_year", "days")),
                (("hr_leave_type",), ("id", "name"))],
    "holiday": [(("hr_holiday",), ("name", "date_from", "date_to"))],
    "payroll": [(("hr_payroll_period",), ("id", "period_start", "period_end", "status")),
                (("hr_payroll_record",), (PERIOD_FK, "employee_id", GROSS, NET))],
}


def bind(store: Any) -> None:
    """The engine's call through a connector's bind(): the company's database."""
    global STORE
    STORE = store


def bound() -> bool:
    return STORE is not None


def _personal(key: str) -> bool:
    return any(p in key for p in PERSONAL) or bool(PERSONAL_WORDS & set(re.split(r"[^a-z0-9]+", key)))


def clean(value: Any) -> Any:
    """`value` without any key that names a personal field, at every depth (the final guard; hrapp/personal.py holds
    the platform-wide list for masking, this one is what an HR aggregate may never carry)."""
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if not _personal(str(k).lower())}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def _fetch(sql: str, args: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    from hrapp.apps.core.db import fetch
    with STORE.using() as alias:
        return fetch(alias, sql, args)


def columns(table: str) -> set:
    rows = _fetch("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s",
                  (table,))
    return {r["column_name"] for r in rows}


def table(names: Names) -> Optional[str]:
    """The first of `names` that is a table here (names come only from this file, never from a caller)."""
    return next((n for n in names if columns(n)), None)


def column(table_name: str, names: Names) -> Optional[str]:
    have = columns(table_name)
    return next((n for n in names if n in have), None)


def ready(*needs: str) -> Optional[str]:
    """None when every table and column the readers `needs` name exist; else what is missing (one line, for the
    connector's "unavailable" answer)."""
    missing: List[str] = []
    for need in ("profile", "department", *needs):
        for tables, cols in NEEDS[need]:
            found = table(tables)
            if not found:
                missing.append(f"table {tables[0]}")
                continue
            have = columns(found)
            for c in cols:
                names = (c,) if isinstance(c, str) else c
                if not any(n in have for n in names):
                    missing.append(f"{found}.{names[0]}")
    return ", ".join(dict.fromkeys(missing)) or None


def guarded(reader: Callable[..., Dict[str, Any]]) -> Callable[..., Dict[str, Any]]:
    """A reader whose answer passes `clean()` before it leaves, whoever calls it."""
    @wraps(reader)
    def read(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        return clean(reader(*args, **kwargs))
    return read


def today() -> date:
    from hrapp.runtime.clock import company_date
    return company_date()


def parse_date(value: Any, default: date) -> date:
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return default
    return date.fromisoformat(text[:10])


def iso(value: Any) -> Optional[str]:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value else None)


def _num(value: Any) -> Any:
    return float(value) if value is not None and not isinstance(value, (int, float)) else value


def _dept_filter(department: Optional[str]) -> Tuple[str, List[Any]]:
    if not department:
        return "", []
    return " AND lower(d.name) = lower(%s)", [str(department).strip()]


# ------------------------------------------------------------------------------------------------- time off
WHO_IS_OFF_DAYS = 92     # the longest range one question may cover


@guarded
def who_is_off(date_from: date, date_to: date, department: Optional[str] = None) -> Dict[str, Any]:
    """How many people are away (approved leave) in a range — counts only, summed in the database: never a name, an
    id, one person's dates, the kind of leave or its reason. `by_department`: people away and their days away inside
    the range, no row about fewer than MIN_GROUP people (small departments together; None when even that is too few).
    `by_day`: people away each day (None when fewer than MIN_GROUP people are away in all). One department of fewer
    than MIN_GROUP people is not answered at all: its count would say who."""
    where, args = _dept_filter(department)
    if department:
        staff = _fetch("SELECT count(*) AS n FROM hr_employee_profile p JOIN hr_department d ON d.id = p.department_id"
                       " WHERE true" + where, args)
        if int(staff[0]["n"]) < MIN_GROUP:
            return {"error": f"'{department}' has fewer than {MIN_GROUP} people (or is not a department): who is away "
                             "there is not shown to an agent, it would point at one person", "withheld": True}
    rows = _fetch(
        "SELECT x.department, count(DISTINCT x.employee_id) AS people, count(DISTINCT (x.employee_id, x.day)) AS days FROM ("
        "SELECT d.name AS department, r.employee_id, g.day"
        f" FROM {table(LEAVE_REQUEST)} r JOIN hr_employee_profile p ON p.id = r.employee_id"
        " LEFT JOIN hr_department d ON d.id = p.department_id"
        " CROSS JOIN LATERAL generate_series(greatest(r.date_from, %s::date), least(r.date_to, %s::date), interval '1 day') AS g(day)"
        " WHERE upper(r.status::text) = 'APPROVED' AND r.date_from <= %s AND r.date_to >= %s" + where +
        ") x GROUP BY x.department", [date_from, date_to, date_to, date_from, *args])
    groups = [{"department": r["department"], "people": int(r["people"]), "days": int(r["days"])} for r in rows]
    total = sum(g["people"] for g in groups)               # a person is in one department
    out: Dict[str, Any] = {"date_from": iso(date_from), "date_to": iso(date_to), "total": total, "by_department": None,
                           "by_day": None}
    if total < MIN_GROUP:
        return out
    out["by_department"] = safe_groups(groups, "people", ("days",))
    days = _fetch(
        "SELECT g.day::date AS day, count(DISTINCT r.employee_id) AS people"
        f" FROM {table(LEAVE_REQUEST)} r JOIN hr_employee_profile p ON p.id = r.employee_id"
        " LEFT JOIN hr_department d ON d.id = p.department_id"
        " CROSS JOIN LATERAL generate_series(greatest(r.date_from, %s::date), least(r.date_to, %s::date), interval '1 day') AS g(day)"
        " WHERE upper(r.status::text) = 'APPROVED' AND r.date_from <= %s AND r.date_to >= %s" + where +
        " GROUP BY 1 ORDER BY 1", [date_from, date_to, date_to, date_from, *args])
    out["by_day"] = [{"date": iso(r["day"]), "people": int(r["people"])} for r in days]
    return out


@guarded
def pending_leave_requests() -> Dict[str, Any]:
    """Counts per leave type and the earliest first day asked for: no names, no ids."""
    rows = _fetch(f"SELECT t.name AS leave_type, count(*) AS pending, min(r.date_from) AS oldest FROM {table(LEAVE_REQUEST)} r"
                  " JOIN hr_leave_type t ON t.id = r.leave_type_id WHERE upper(r.status::text) = 'PENDING'"
                  " GROUP BY t.name ORDER BY pending DESC, t.name")
    oldest = min((r["oldest"] for r in rows if r["oldest"]), default=None)
    return {"pending": sum(int(r["pending"]) for r in rows),
            "by_type": [{"leave_type": r["leave_type"], "pending": int(r["pending"])} for r in rows],
            "oldest_since": iso(oldest)}


@guarded
def leave_balance_summary(year: int, department: Optional[str] = None) -> Dict[str, Any]:
    """Totals per leave type. A type held by fewer than MIN_GROUP people shows how many hold it and no days: the
    total would be one person's balance."""
    where, args = _dept_filter(department)
    pending = "coalesce(sum(b.pending_days), 0)" if "pending_days" in columns("hr_leave_balance") else "NULL"
    rows = _fetch(
        f"SELECT t.name AS leave_type, count(DISTINCT b.employee_id) AS employees, coalesce(sum(b.days), 0) AS days,"
        f" {pending} AS pending FROM hr_leave_balance b JOIN hr_leave_type t ON t.id = b.leave_type_id"
        " JOIN hr_employee_profile p ON p.id = b.employee_id LEFT JOIN hr_department d ON d.id = p.department_id"
        " WHERE b.period_year = %s" + where + " GROUP BY t.name ORDER BY t.name", [year, *args])
    types = []
    for r in rows:
        n = int(r["employees"])
        shown = n >= MIN_GROUP
        types.append({"leave_type": r["leave_type"], "employees": n,
                      "days_available": _num(r["days"]) if shown else None,
                      "days_pending": _num(r["pending"]) if shown else None,
                      "days_average": round(float(r["days"]) / n, 1) if shown else None})
    return {"year": year, "department": department or None, "types": types}


@guarded
def holidays(year: int) -> Dict[str, Any]:
    office = "o.name" if columns("hr_holiday") >= {"office_id"} and columns("hr_office") else "NULL"
    join = " LEFT JOIN hr_office o ON o.id = h.office_id" if office != "NULL" else ""
    rows = _fetch(f"SELECT h.name, h.date_from, h.date_to, {office} AS office FROM hr_holiday h{join}"
                  " WHERE extract(year FROM h.date_from) = %s OR extract(year FROM h.date_to) = %s ORDER BY h.date_from",
                  [year, year])
    return {"year": year, "holidays": [{"title": r["name"], "date_from": iso(r["date_from"]), "date_to": iso(r["date_to"]),
                                        "office": r["office"]} for r in rows]}


# ------------------------------------------------------------------------------------------------- payroll
TOO_FEW = (f"Fewer than {MIN_GROUP} people were paid in this period: its totals are not shown to an agent "
           "(they would be one person's pay)")


def _period(period: Optional[str]) -> Optional[Dict[str, Any]]:
    """One payroll period: its id, dates and status — only these columns are read."""
    pick = "SELECT id, period_start, period_end, status FROM hr_payroll_period"
    text = str(period or "").strip()
    if not text:
        rows = _fetch(f"{pick} ORDER BY period_start DESC LIMIT 1")
    elif len(text) == 7:
        rows = _fetch(f"{pick} WHERE to_char(period_start, 'YYYY-MM') = %s ORDER BY period_start DESC LIMIT 1", [text])
    else:
        rows = _fetch(f"{pick} WHERE %s BETWEEN period_start AND period_end ORDER BY period_start DESC LIMIT 1",
                      [date.fromisoformat(text[:10])])
    return rows[0] if rows else None


def _currency(period_id: Any) -> str:
    if "currency" in columns("hr_payroll_record"):
        rows = _fetch(f"SELECT max(currency) AS currency FROM hr_payroll_record WHERE {column('hr_payroll_record', PERIOD_FK)} = %s",
                      [period_id])
        if rows and rows[0]["currency"]:
            return str(rows[0]["currency"])
    return "UZS"


def _by_department(period_id: Any) -> List[Dict[str, Any]]:
    """Sums per department, computed in the database: no person's row is ever fetched."""
    fk, gross, net = (column("hr_payroll_record", n) for n in (PERIOD_FK, GROSS, NET))
    rows = _fetch(f"SELECT d.name AS department, count(DISTINCT r.employee_id) AS employees, coalesce(sum(r.{gross}), 0) AS gross,"
                  f" coalesce(sum(r.{net}), 0) AS net FROM hr_payroll_record r"
                  " JOIN hr_employee_profile p ON p.id = r.employee_id LEFT JOIN hr_department d ON d.id = p.department_id"
                  f" WHERE r.{fk} = %s GROUP BY d.name ORDER BY gross DESC, d.name", [period_id])
    return [{"department": r["department"], "employees": int(r["employees"]), "gross": int(r["gross"]), "net": int(r["net"])}
            for r in rows]


def safe_groups(rows: List[Dict[str, Any]], count: str = "employees",
                sums: Sequence[str] = ("gross", "net")) -> Optional[List[Dict[str, Any]]]:
    """`rows` (department, `count` people, `sums`) so that no row is about fewer than MIN_GROUP people: the small
    departments are shown together as OTHER, with the next smallest department added while that is still too few
    (else the whole total minus the other rows would give it away). None: all of it is too few people."""
    big = sorted((r for r in rows if r[count] >= MIN_GROUP), key=lambda r: r[count])
    small = [r for r in rows if r[count] < MIN_GROUP]
    if small:
        while sum(r[count] for r in small) < MIN_GROUP and big:
            small.append(big.pop(0))
        if sum(r[count] for r in small) < MIN_GROUP:
            return None
        big.append({"department": OTHER, **{k: sum(r[k] for r in small) for k in (count, *sums)}})
    return sorted(big, key=lambda r: (-r[sums[0]], str(r["department"])))


def _sheet_month(period: Optional[str]) -> Optional[Dict[str, Any]]:
    """A closed month of the salary sheet (Ish haqi jadvali, 03.12: where a company's month is closed now) in this
    module's shape, or None (no sheet month for it: the older payroll periods are read). The sheet's own computation
    (payroll/sheet_agent.py) is used, so the totals are the page's; per department, never one person."""
    if not columns("hr_payroll_sheet_month"):
        return None
    try:
        from hrapp.apps.hr.payroll import sheet_agent
        return sheet_agent.department_totals(period)
    except Exception:  # noqa: BLE001 — a sheet that cannot be read: the older periods are tried
        return None


@guarded
def payroll_period_totals(period: Optional[str]) -> Dict[str, Any]:
    sheet = _sheet_month(period)
    if sheet is not None:
        if sheet.get("withheld"):
            return {"error": TOO_FEW, "withheld": True}
        by = [{"department": r["department"], "employees": r["employees"], "gross_minor": r["gross"], "net_minor": r["net"]}
              for r in sheet["by_department"]]
        return {"period_start": sheet["period_start"], "period_end": sheet["period_end"], "status": sheet["status"],
                "currency": sheet["currency"], "employees": sum(b["employees"] for b in by),
                "gross_minor": sum(b["gross_minor"] for b in by), "net_minor": sum(b["net_minor"] for b in by),
                "by_department": by, "source": "salary sheet"}
    found = _period(period)
    if not found:
        return {"error": f"No payroll period for {period or 'any month'} yet"}
    rows = safe_groups(_by_department(found["id"]))
    if rows is None:
        return {"error": TOO_FEW, "withheld": True}
    by = [{"department": r["department"], "employees": r["employees"], "gross_minor": r["gross"], "net_minor": r["net"]}
          for r in rows]
    return {"period_start": iso(found["period_start"]), "period_end": iso(found["period_end"]),
            "status": str(found["status"]).lower(), "currency": _currency(found["id"]),
            "employees": sum(b["employees"] for b in by), "gross_minor": sum(b["gross_minor"] for b in by),
            "net_minor": sum(b["net_minor"] for b in by), "by_department": by}


@guarded
def headcount_cost_by_department(period: Optional[str]) -> Dict[str, Any]:
    sheet = _sheet_month(period)
    if sheet is not None:
        if sheet.get("withheld"):
            return {"error": TOO_FEW, "withheld": True}
        rows = sheet["by_department"]
        total = sum(r["gross"] for r in rows)
        return {"period_start": sheet["period_start"], "period_end": sheet["period_end"], "currency": sheet["currency"],
                "total_minor": total, "source": "salary sheet",
                "departments": [{"department": r["department"], "employees": r["employees"], "gross_minor": r["gross"],
                                 "average_minor": r["gross"] // r["employees"],
                                 "share": round(r["gross"] / total, 2) if total else 0.0} for r in rows]}
    found = _period(period)
    if not found:
        return {"error": f"No payroll period for {period or 'any month'} yet"}
    rows = safe_groups(_by_department(found["id"]))
    if rows is None:
        return {"error": TOO_FEW, "withheld": True}
    total = sum(r["gross"] for r in rows)
    departments = [{"department": r["department"], "employees": r["employees"], "gross_minor": r["gross"],
                    "average_minor": r["gross"] // r["employees"],          # every row is MIN_GROUP people or more
                    "share": round(r["gross"] / total, 2) if total else 0.0} for r in rows]
    return {"period_start": iso(found["period_start"]), "period_end": iso(found["period_end"]),
            "currency": _currency(found["id"]), "total_minor": total, "departments": departments}


# ------------------------------------------------------------------------------------------------- for the connectors
def answer(needs: Sequence[str], reader: Callable[..., Dict[str, Any]], *args: Any) -> Dict[str, Any]:
    """`reader(*args)` when the company's database is bound and holds what `needs` name; else what is wrong, as the
    platform's "unavailable" answer (never a crash, never demo data in real mode, never a row or a query in the text)."""
    if STORE is None:
        return {"error": "The HR module's data is in the running company's database: ask an agent of the company "
                         "(this check runs outside it)", "unavailable": True}
    try:
        missing = ready(*needs)
        if missing:
            return {"error": f"The HR module's tables for this are not on this company yet (missing: {missing})",
                    "unavailable": True}
        return reader(*args)
    except Exception as exc:  # noqa: BLE001 — the database away, or a table shaped differently
        return {"error": f"The HR module's data cannot be read now ({type(exc).__name__})", "unavailable": True}
