"""The org chart canvas: what the page draws (read every time from the HR tables) and what a person with the right may
change on it (positions, own blocks, arrows, colours, department formulas).

Who sees what:
  - the canvas needs hr.pages; people come from the caller's scope (ALL / TEAM / SELF, hr/access.py), departments with
    nobody visible in them are still drawn (a name and nothing else);
  - money (payroll_sum, payroll_avg, payroll_min, payroll_max) only with hr.payroll.view: without it these names are not
    in a formula's row at all, so a formula that reads them shows "—" and says why;
  - changing the drawing needs hr.job_information.edit (the right to change who works where); a save sends the version
    it read, an older one is refused (two people moving cards at once never silently undo each other);
  - the import button needs hr.job_information.edit too.

Department formulas use the payroll sheet's own safe language (payroll/formula.py: numbers, names, + - * /, IF, ROUND,
SUM, MIN, MAX, ABS — parsed, never eval()). The names a formula may read are FIELDS below.
"""

from __future__ import annotations

import re
import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import CompanyProfile, Department, EmployeeProfile, EmployeeStatus, Office
from hrapp.apps.hr.payroll import formula as fx

from .models import OrgCanvas

EDIT = "hr.job_information.edit"
PAYROLL = "hr.payroll.view"
MONEY_FIELDS = ("payroll_sum", "payroll_avg", "payroll_min", "payroll_max")
FIELDS = ("count", "active", "onboarding", "probation", "on_leave", "inactive", "managers", "vacancies", "planned",
          "avg_tenure", "new_90d") + MONEY_FIELDS
DEFAULT_FORMULAS = [
    {"key": "jami", "label": "Xodimlar", "expr": "=count", "money": False},
    {"key": "vakansiya", "label": "Ochiq vakansiyalar", "expr": "=vacancies+planned", "money": False},
    {"key": "fot", "label": "Ish haqi fondi", "expr": "=payroll_sum", "money": True},
    {"key": "staj", "label": "Oʻrtacha staj (yil)", "expr": "=ROUND(avg_tenure, 1)", "money": False},
]
BLOCK_KINDS = ("note", "vacancy", "frame")
COLORS = ("none", "green", "blue", "violet", "orange", "teal", "yellow", "gray")
NODE_ID = re.compile(r"^(?:d:\d{1,12}|d:none|p:\d{1,18}|b:[a-z0-9-]{1,40}|root)$")
LIMITS = {"blocks": 300, "edges": 600, "formulas": 12, "text": 500, "label": 60}


def _today() -> date:
    from hrapp.runtime.clock import company_today
    return date.fromisoformat(company_today())


def _canvas(lock: bool = False) -> OrgCanvas:
    qs = OrgCanvas.objects.select_for_update() if lock else OrgCanvas.objects
    row = qs.filter(key="main").first()
    if row is None:
        row, _ = OrgCanvas.objects.get_or_create(key="main", defaults={"formulas": DEFAULT_FORMULAS})
    return row


def _can(person: Any, permission: str) -> bool:
    return bool(person is not None and person.can(permission))


def _vacancies() -> Dict[Optional[int], int]:
    from django.db.models import Sum
    from hrapp.apps.hr.recruitment.models import Job, JobStatus
    out: Dict[Optional[int], int] = {}
    for row in Job.objects.filter(status=JobStatus.ACTIVE).values("department_ref_id").annotate(n=Sum("quantity")):
        out[row["department_ref_id"]] = int(row["n"] or 0)
    return out


def _salaries(ids: List[int]) -> Dict[int, int]:
    from hrapp.apps.hr.payroll.models import PayrollProfile
    return {r.employee_id: int(r.base_salary) // 100 for r in PayrollProfile.objects.filter(employee_id__in=ids)}


def _person(p: EmployeeProfile, visible: set) -> Dict[str, Any]:
    card = getattr(p, "card", None)
    return {
        "id": p.id, "ref": p.legacy_id or str(p.id), "name": p.full_name,
        "jobTitle": p.job_title.name if p.job_title_id else "",
        "departmentId": p.department_id, "officeId": p.office_id, "office": p.office.name if p.office_id else "",
        "managerId": p.manager_id if p.manager_id in visible else None,
        "status": p.status, "avatarUrl": p.avatar_url, "avatarTint": getattr(card, "avatar_tint", None) or "green",
        "joinDate": p.hired_at.isoformat() if p.hired_at else None,
    }


def _stats(people: List[EmployeeProfile], vacancies: int, planned: int, salaries: Optional[Dict[int, int]],
           today: date) -> Dict[str, Any]:
    working = [p for p in people if p.status != EmployeeStatus.INACTIVE]
    tenure = [Decimal((today - p.hired_at).days) / Decimal("365.25") for p in working if p.hired_at]
    ids = {p.id for p in people}
    row: Dict[str, Any] = {
        "count": len(working),
        "active": sum(1 for p in working if p.status == EmployeeStatus.ACTIVE),
        "onboarding": sum(1 for p in working if p.status == EmployeeStatus.ONBOARDING),
        "probation": sum(1 for p in working if p.status == EmployeeStatus.PROBATION),
        "on_leave": sum(1 for p in working if p.status == EmployeeStatus.ON_LEAVE),
        "inactive": len(people) - len(working),
        "managers": len({p.manager_id for p in people if p.manager_id in ids}),
        "vacancies": vacancies,
        "planned": planned,
        "avg_tenure": (sum(tenure, Decimal(0)) / len(tenure)).quantize(Decimal("0.01")) if tenure else None,
        "new_90d": sum(1 for p in working if p.hired_at and (today - p.hired_at).days <= 90),
    }
    if salaries is not None:
        pay = [salaries[p.id] for p in working if salaries.get(p.id)]
        row.update({"payroll_sum": sum(pay) if pay else 0, "payroll_avg": (Decimal(sum(pay)) / len(pay)).quantize(Decimal(1)) if pay else None,
                    "payroll_min": min(pay) if pay else None, "payroll_max": max(pay) if pay else None})
    return row


def _num(v: Any) -> Any:
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def _formulas(defs: List[Dict[str, Any]], row: Dict[str, Any], money_ok: bool) -> List[Dict[str, Any]]:
    out = []
    for f in defs:
        item = {"key": f["key"], "label": f["label"], "money": bool(f.get("money")), "value": None, "error": ""}
        try:
            node = fx.parse(f["expr"])
            reads = fx.names(node)
            if reads & set(MONEY_FIELDS) and not money_ok:
                item["hidden"] = True                     # no payroll right: the card leaves the line out
                out.append(item)
                continue
            value = fx.evaluate(node, row)
            item["value"] = _num(value) if value is not None else None
        except fx.FormulaError as exc:
            item["error"] = str(exc)
        out.append(item)
    return out


def view(caller: HrCaller, person: Any) -> Dict[str, Any]:
    """Everything the page draws, in one answer."""
    rows = list(caller.visible().select_related("card", "job_title", "department", "office"))
    visible = {p.id for p in rows}
    canvas = _canvas()
    money_ok = _can(person, PAYROLL)
    salaries = _salaries(list(visible)) if money_ok else None
    vac = _vacancies()
    planned: Dict[Optional[int], int] = {}
    for b in canvas.blocks or []:
        if b.get("kind") == "vacancy":
            dep = b.get("departmentId")
            planned[dep] = planned.get(dep, 0) + max(1, int(b.get("count") or 1))
    today = _today()
    by_dept: Dict[Optional[int], List[EmployeeProfile]] = {}
    for p in rows:
        by_dept.setdefault(p.department_id, []).append(p)
    departments = []
    for d in Department.objects.all():
        people = by_dept.get(d.id, [])
        stats = _stats(people, vac.get(d.id, 0), planned.get(d.id, 0), salaries, today)
        departments.append({"id": d.id, "key": d.key, "name": d.name, "headId": d.head_id if d.head_id in visible else None,
                            "stats": {k: _num(v) for k, v in stats.items()},
                            "formulas": _formulas(canvas.formulas or [], stats, money_ok)})
    if by_dept.get(None):
        stats = _stats(by_dept[None], vac.get(None, 0), planned.get(None, 0), salaries, today)
        departments.append({"id": None, "key": "", "name": "", "headId": None, "stats": {k: _num(v) for k, v in stats.items()},
                            "formulas": _formulas(canvas.formulas or [], stats, money_ok)})
    total = _stats(rows, sum(vac.values()), sum(planned.values()), salaries, today)
    company = CompanyProfile.objects.first()
    from .odoo import OdooConfig
    return {
        "company": company.name if company else "",
        "offices": [{"id": o.id, "name": o.name} for o in Office.objects.all()],
        "departments": departments,
        "people": [_person(p, visible) for p in rows],
        "total": {"stats": {k: _num(v) for k, v in total.items()}, "formulas": _formulas(canvas.formulas or [], total, money_ok)},
        "canvas": {"version": canvas.version, "layout": canvas.layout or {}, "blocks": canvas.blocks or [],
                   "edges": canvas.edges or [], "colors": canvas.colors or {}, "formulas": canvas.formulas or [],
                   "updatedAt": canvas.updated_at.isoformat() if canvas.updated_at else None},
        "fields": [f for f in FIELDS if money_ok or f not in MONEY_FIELDS],
        "can": {"edit": _can(person, EDIT), "payroll": money_ok, "import": _can(person, EDIT)},
        "odoo": {"configured": OdooConfig.configured()},
    }


# ------------------------------------------------------------------ saving the drawing
def _bad(field: str, why: str) -> HrError:
    return HrError(f"{field}: {why}", "validation", 400, {field: why})


def _str(v: Any, limit: int) -> str:
    return ("" if v is None else str(v)).strip()[:limit]


def _coord(v: Any) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise _bad("layout", "number") from None
    if not -100000 <= f <= 100000:
        raise _bad("layout", "range")
    return round(f, 1)


def _color(v: Any) -> str:
    v = _str(v, 12) or "none"
    if v not in COLORS:
        raise _bad("color", "choice")
    return v


def clean_layout(raw: Any) -> Dict[str, Dict[str, float]]:
    if not isinstance(raw, dict) or len(raw) > 5000:
        raise _bad("layout", "object")
    out = {}
    for k, v in raw.items():
        if not NODE_ID.match(str(k)) or not isinstance(v, dict):
            raise _bad("layout", "node")
        out[str(k)] = {"x": _coord(v.get("x")), "y": _coord(v.get("y"))}
    return out


def clean_blocks(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) > LIMITS["blocks"]:
        raise _bad("blocks", "list")
    out, seen = [], set()
    for b in raw:
        if not isinstance(b, dict):
            raise _bad("blocks", "object")
        bid = _str(b.get("id"), 42)
        if not NODE_ID.match(bid) or not bid.startswith("b:") or bid in seen:
            raise _bad("blocks", "id")
        seen.add(bid)
        kind = b.get("kind")
        if kind not in BLOCK_KINDS:
            raise _bad("blocks", "kind")
        item = {"id": bid, "kind": kind, "text": _str(b.get("text"), LIMITS["text"]), "color": _color(b.get("color")),
                "x": _coord(b.get("x")), "y": _coord(b.get("y"))}
        if kind == "frame":
            item["w"] = max(120.0, min(_coord(b.get("w") or 400), 8000.0))
            item["h"] = max(80.0, min(_coord(b.get("h") or 240), 8000.0))
        if kind == "vacancy":
            try:
                item["count"] = max(1, min(int(b.get("count") or 1), 999))
            except (TypeError, ValueError):
                raise _bad("blocks", "count") from None
            dep = b.get("departmentId")
            item["departmentId"] = int(dep) if isinstance(dep, int) or (isinstance(dep, str) and dep.isdigit()) else None
        out.append(item)
    return out


def clean_edges(raw: Any, nodes: set) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) > LIMITS["edges"]:
        raise _bad("edges", "list")
    out, seen = [], set()
    for e in raw:
        if not isinstance(e, dict):
            raise _bad("edges", "object")
        src, dst = _str(e.get("source"), 42), _str(e.get("target"), 42)
        if not NODE_ID.match(src) or not NODE_ID.match(dst) or src == dst:
            raise _bad("edges", "node")
        if src.startswith("b:") and src not in nodes or dst.startswith("b:") and dst not in nodes:
            continue                                       # an arrow to a block that was just removed
        eid = _str(e.get("id"), 60) or f"e-{uuid.uuid4().hex[:10]}"
        if eid in seen:
            continue
        seen.add(eid)
        out.append({"id": eid, "source": src, "target": dst, "label": _str(e.get("label"), LIMITS["label"]),
                    "color": _color(e.get("color"))})
    return out


def clean_formulas(raw: Any, money_ok: bool, before: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) > LIMITS["formulas"]:
        raise _bad("formulas", "list")
    out, keys = [], set()
    old = {f.get("key"): f for f in before}
    for f in raw:
        if not isinstance(f, dict):
            raise _bad("formulas", "object")
        key = _str(f.get("key"), 30).lower() or f"f{len(out) + 1}"
        if not re.match(r"^[a-z][a-z0-9_]{0,29}$", key) or key in keys:
            raise _bad("formulas", "key")
        keys.add(key)
        label = _str(f.get("label"), LIMITS["label"])
        if not label:
            raise _bad("formulas", "label")
        expr = _str(f.get("expr"), fx.MAX_LENGTH + 1)
        try:
            node = fx.check(expr, FIELDS)
        except fx.FormulaError as exc:
            raise HrError(f"{label}: {exc}", "validation", 400, {"formulas": str(exc), "key": key}) from None
        if not money_ok and fx.names(node) & set(MONEY_FIELDS):
            prev = old.get(key)
            if not prev or prev.get("expr") != expr:       # a line someone with the right wrote stays as it was
                raise HrError(f"{label}: ish haqi maydonlari uchun huquq yoʻq", "forbidden", 403, {"formulas": "payroll"})
        out.append({"key": key, "label": label, "expr": expr if expr.startswith("=") else "=" + expr, "money": bool(f.get("money"))})
    return out


def check_formula(expr: Any, person: Any) -> Dict[str, Any]:
    money_ok = _can(person, PAYROLL)
    try:
        node = fx.check(_str(expr, fx.MAX_LENGTH + 1), FIELDS)
    except fx.FormulaError as exc:
        return {"ok": False, "error": str(exc)}
    if not money_ok and fx.names(node) & set(MONEY_FIELDS):
        return {"ok": False, "error": "ish haqi maydonlari uchun huquq yoʻq"}
    return {"ok": True, "reads": sorted(fx.names(node))}


@transaction.atomic
def save(caller: HrCaller, person: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    if not _can(person, EDIT):
        raise HrError("tuzilmani oʻzgartirish huquqi yoʻq", "forbidden", 403)
    canvas = _canvas(lock=True)
    try:
        version = int(body.get("version"))
    except (TypeError, ValueError):
        raise _bad("version", "required") from None
    if version != canvas.version:
        raise HrError("tuzilmani boshqa odam oʻzgartirdi — sahifani yangilang", "conflict", 409, {"version": str(canvas.version)})
    changed = []
    if "layout" in body:
        canvas.layout = clean_layout(body["layout"])
        changed.append("layout")
    if "blocks" in body:
        canvas.blocks = clean_blocks(body["blocks"])
        changed.append("blocks")
    if "edges" in body:
        nodes = {b["id"] for b in (canvas.blocks or [])}
        canvas.edges = clean_edges(body["edges"], nodes)
        changed.append("edges")
    if "colors" in body:
        raw = body["colors"]
        if not isinstance(raw, dict) or len(raw) > 5000:
            raise _bad("colors", "object")
        canvas.colors = {str(k): _color(v) for k, v in raw.items() if NODE_ID.match(str(k)) and _color(v) != "none"}
        changed.append("colors")
    if "formulas" in body:
        canvas.formulas = clean_formulas(body["formulas"], _can(person, PAYROLL), canvas.formulas or [])
        changed.append("formulas")
    if not changed:
        return {"version": canvas.version}
    canvas.version += 1
    canvas.updated_by_id = caller.user_id
    canvas.save()
    return {"version": canvas.version, "saved": changed}


def reset_layout(caller: HrCaller, person: Any, version: Any) -> Dict[str, Any]:
    """Back to the automatic layout: the positions are forgotten, blocks/arrows/formulas stay."""
    return save(caller, person, {"version": version, "layout": {}})
