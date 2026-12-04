"""The whole HR cabinet for HR's agent (the owner, 20.11: «для age тоже самое сделай чтобы он по всему кабинету и по всей
бд отвечал»): the month's pay sheet (Ish haqi → Xodimlar ish haqi) and its archive, payroll v2's closed periods, fines /
bonuses / corrections / advances / debts / the sales file, the pay rules (KPI, seniority, lateness, the fines catalog),
the pay journal (edit requests and every change of a closed month), the staff list and one employee, attendance for any
period of the whole company, check-in marks (today's board, one person's month, correction requests), onboarding
lessons and tests, the recruiting overview (vacancies with candidates per stage, the reserve, outreach) and the
recruiter's chats, time off — read only.

Every number is the page's own: each tool calls the same service function the cabinet's page calls (payroll/sheet.py
`sheet`, `months_list`, `changes_list`; payroll/v2.py `archive_list`, `list_adjustments`, `list_advances`, `list_sales`,
`rules_json`; attendance/checkin.py `board`, `month_json`, `corrections_for`; onboarding/services.py `summary`,
`lessons`, `detail`; recruitment/services.py `list_jobs`) — nothing is counted a second time here, only cut into pages.

Who may (`access`): decided in code from the person whose question is being answered (Engine.asker), never from the
prompt — the owner; someone who decides HR's or finance's approvals (approver_for hr / finance / moliya / "*"): every
employee; a person whose Telegram is bound to an HR web account with the section's page permission: what that account
sees on the page, within its scope (ALL / TEAM / SELF). Never in a group, never a run nobody asked.

Size: a tool answer the model reads is cut at 20 000 characters (runtime/engine.py), so every list here is paged by
size: `page.complete` says whether every row is in this answer, `page.next_offset` where the rest starts. Totals are
always of every row that matched, never of the page. Never passport, PINFL, birth date, home address or card numbers.

Read only for sure: every call runs in a transaction that is rolled back at its end (the check-in board closes forgotten
sessions as it reads — on the page; here that write is undone).
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

APPROVERS = ("hr", "finance", "moliya")
PAGE_CHARS = 12000                  # rows per answer: up to this many characters of JSON (the engine cuts at 20 000)
ANSWER_CHARS = 17000                # one whole answer, rows included
# the page permission(s) a web account needs for each section (any one of them)
PERMS = {
    "staff": ("hr.personal_info.view",),
    "payroll": ("hr.payroll.view", "hr.payroll_finance.view"),
    "attendance": ("hr.attendance.view",),
    "recruitment": ("hr.recruitment.view",),
    "onboarding": ("hr.checklists.view",),
    "time_off": ("hr.time_off.view",),
}


# ------------------------------------------------------------------ who may
def _approves(person: Mapping[str, Any]) -> bool:
    approves = person.get("approver_for") or []
    if isinstance(approves, str):
        approves = [approves]
    return any(str(a) == "*" or str(a).split(".")[0] in APPROVERS for a in approves)


def everyone(person: Optional[Mapping[str, Any]]) -> bool:
    """The owner or an HR / finance approver, asking in a private chat: the whole company (hr_db_query needs this)."""
    return bool(person) and not person.get("in_group") and (bool(person.get("owner")) or _approves(person))


def access(person: Optional[Mapping[str, Any]], section: str):
    """An `agents.full.Access` for this asker and section, or the refusal (a dict) to answer with."""
    from hrapp.apps.hr.agents import full
    if not person:
        return full.refusal("HR's records are read only for a person's own question in a private chat (nobody asked "
                            "here). Nothing was read.")
    if person.get("in_group"):
        return full.refusal("Asked in a group: HR's records (pay, attendance, staff) are given only in a private chat "
                            "with the bot. Nothing was read.")
    name = str(person.get("name") or "")
    if person.get("owner") or _approves(person):
        return full.Access(True, name=name)
    principal = caller = None
    if person.get("telegram_id"):
        try:
            from hrapp.apps.hr.payroll.agent import web_account_of
            got = web_account_of(person.get("telegram_id"))
            principal, caller = got if got else (None, None)
        except Exception:  # noqa: BLE001 — no HR tables: only the company.yaml reasons count
            principal = caller = None
    if principal is not None and any(_can(principal, p) for p in PERMS.get(section, ())):
        from hrapp.apps.hr.core.models import Scope
        user_id = getattr(principal, "id", None) if getattr(principal, "realm", "") == "staff" else None
        return full.Access(caller.scope == Scope.ALL or caller.is_operator, caller, principal, user_id, name)
    return full.refusal("This person may not see these HR records (only the owner, HR's and finance's approvers and HR "
                        "web accounts with this page's permission). Say so plainly. Nothing was read.")


def _can(principal: Any, key: str) -> bool:
    try:
        return bool(principal.can(key))
    except Exception:  # noqa: BLE001 — a key this platform does not register: not granted
        return False


def caller_of(acc: Any):
    """The HrCaller the page services take: the account's own (its scope) or, for the owner / an approver, one that
    sees every employee."""
    from hrapp.apps.hr.access import HrCaller
    from hrapp.apps.hr.core.models import Scope
    if acc.everyone or acc.caller is None:
        return HrCaller(None, None, Scope.ALL, True)
    return acc.caller


@contextmanager
def read_only():
    """One tool call: whatever the page functions would write is rolled back at the end."""
    from django.db import router, transaction

    from hrapp.apps.hr.core.models import EmployeeProfile
    db = router.db_for_write(EmployeeProfile) or "default"
    with transaction.atomic(using=db):
        try:
            yield db
        finally:
            transaction.set_rollback(True, using=db)


# ------------------------------------------------------------------ paging and small helpers
def page(rows: List[Any], offset: Any = 0, limit: Any = None, budget: int = PAGE_CHARS) -> Dict[str, Any]:
    """Rows from `offset`, as many as fit `budget` characters (and `limit`, when given), with the page's state."""
    try:
        offset = max(0, int(offset or 0))
    except (TypeError, ValueError):
        offset = 0
    try:
        limit = int(limit) if limit not in (None, "", 0) else None
    except (TypeError, ValueError):
        limit = None
    out, size = [], 0
    for r in rows[offset:]:
        if limit is not None and len(out) >= limit:
            break
        n = len(json.dumps(r, ensure_ascii=False, default=str)) + 1
        if out and size + n > budget:
            break
        out.append(r)
        size += n
    end = offset + len(out)
    state = {"offset": offset, "shown": len(out), "total": len(rows), "complete": offset == 0 and end >= len(rows)}
    if end < len(rows):
        state["next_offset"] = end
        state["note"] = (f"rows {offset + 1}–{end} of {len(rows)}: call again with offset={end} for the rest; the totals "
                         "above are of all rows")
    return {"rows": out, "page": state}


def _paged(out: Dict[str, Any], key: str, rows: List[Any], offset: Any, limit: Any = None) -> Dict[str, Any]:
    """`out` with `key` = this page of `rows`, the page fitted to what is left of the whole answer's size."""
    head = len(json.dumps(out, ensure_ascii=False, default=str))
    p = page(rows, offset, limit, budget=max(2000, min(PAGE_CHARS, ANSWER_CHARS - head)))
    out[key] = p["rows"]
    out["page"] = p["page"]
    return out


def _norm(text: Any) -> str:
    t = str(text or "").lower()
    for a in "'ʻʼ’‘`´":
        t = t.replace(a, "")
    return " ".join(re.sub(r"[^\w\s-]", " ", t).split())


def pick(options: Sequence[str], wanted: Any) -> Dict[str, Any]:
    """The one option a filter names: exactly, or the only one whose words start like the asked words («chilonzor» →
    «Chilonzor filiali»). → {value} | {error, options}."""
    w = " ".join(str(wanted or "").split())
    if not w:
        return {"value": ""}
    if w in options:
        return {"value": w}
    nw = _norm(w)
    stop = {"filial", "filiali", "filialida", "filialdagi", "dokon", "dokoni", "bolim", "bolimi", "lavozim", "branch",
            "store", "ofis", "ofisi"}
    words = [x for x in nw.split() if x not in stop] or nw.split()
    hits = [o for o in options if _norm(o) == nw] or \
           [o for o in options if all(any(t.startswith(x) or x.startswith(t) for t in _norm(o).split()) for x in words)]
    if len(hits) == 1:
        return {"value": hits[0]}
    return {"error": f"{w!r} is not one of them" if not hits else f"{w!r} matches several", "options": hits or list(options)}


def _matches(name: str, who: str) -> bool:
    words = _norm(who).split()
    hay = _norm(name)
    return bool(words) and all(x in hay for x in words)


def _iso(v: Any) -> Optional[str]:
    return v.isoformat() if hasattr(v, "isoformat") else (str(v) if v else None)


def _som(minor: Any) -> Optional[int]:
    return None if minor is None else int(round(int(minor) / 100))


def _month(value: Any) -> date:
    from hrapp.apps.hr.payroll import sheet
    return sheet.parse_month(value) if str(value or "").strip() else sheet._today().replace(day=1)


def _err(exc: Exception) -> Dict[str, Any]:
    return {"error": str(exc) or type(exc).__name__}


def _one_person(acc: Any, who: str) -> list:
    from hrapp.apps.hr.agents import full
    return list(full._find_profiles(acc, who)[:6]) if full._words(who) else []


# ------------------------------------------------------------------ the pay sheet (Ish haqi → Xodimlar ish haqi)
def _sheet_row(r: Dict[str, Any], keys: Iterable[str]) -> Dict[str, Any]:
    v = r["values"]
    out = {"name": r.get("name"), "employee_no": r.get("employeeNo")}
    for k in keys:
        if k in v:
            out[k] = v[k]
    if r.get("note"):
        out["note"] = r["note"]
    if r.get("noAttendance"):
        out["no_attendance"] = True
    if r.get("kartaSource") and r.get("kartaSource") != "none":
        out["karta_source"] = r["kartaSource"]
    return out


def pay_sheet(acc: Any, month: Any = "", filial: str = "", bolim: str = "", lavozim: str = "", name: str = "",
              offset: Any = 0, limit: Any = None, rows: bool = True) -> Dict[str, Any]:
    """The month's sheet exactly as the page shows it (sheet.sheet with the page's filters filial / bolim / lavozim, the
    asker's scope): per person every column, the totals of what matched (the page's total row and the Excel file's),
    by filial and by bo'lim. `name` narrows to people whose name has these words (totals then of them)."""
    from hrapp.apps.hr.payroll import sheet
    try:
        m = _month(month)
        everything = sheet.sheet(caller_of(acc), m, {})
    except Exception as exc:  # noqa: BLE001 — HrError: the page's own words
        return _err(exc)
    chosen: Dict[str, str] = {}
    for key, wanted in (("filial", filial), ("bolim", bolim), ("lavozim", lavozim)):
        got = pick(everything["options"].get(key) or [], wanted)
        if "error" in got:
            return {"month": everything["month"], "error": f"{key}: {got['error']}", key + "_options": got["options"]}
        if got["value"]:
            chosen[key] = got["value"]
    s = sheet.sheet(caller_of(acc), m, chosen) if chosen else everything
    shown = s["rows"]
    cols = s["columns"]
    if str(name or "").strip():
        shown = [r for r in shown if _matches(r.get("name") or "", name)]
        totals = sheet.totals_of(shown, cols)
    else:
        totals = s["totals"]
    keys = [c["key"] for c in cols]
    labels = {c["key"]: c.get("uz") or c.get("label") or c["key"] for c in cols}
    out: Dict[str, Any] = {
        "month": s["month"], "label": s["label"].get("uz"), "status": s["status"],
        "status_note": ("CLOSED: the archived snapshot, as the page shows it" if s["status"] == "CLOSED"
                        else "OPEN: counted now from attendance, salaries and bonuses; may still change"),
        "closed_at": s.get("closedAt"), "edited_after_close": s.get("edited"),
        "currency": "UZS (so'm)", "filters": chosen or None, "name_filter": str(name or "").strip() or None,
        "people": len(shown), "people_in_month": s["countAll"], "kpi_percent_default": s["kpiPercent"],
        "card_source": s.get("onec"), "columns": labels, "main_total": "qolga",
        "totals": totals,
        "by_filial": [{"filial": g["name"], "people": g["count"], "totals": g["totals"]}
                      for g in sheet.group_totals(shown, cols, "filial")],
        "by_bolim": [{"bolim": g["name"], "people": g["count"], "totals": g["totals"]}
                     for g in sheet.group_totals(shown, cols, "bolim")],
        "filter_options": s["options"],
    }
    if not rows:
        out["rows_note"] = "rows not asked (rows=false): totals only"
        return out
    return _paged(out, "rows", [_sheet_row(r, keys) for r in shown], offset, limit)


def _scoped_month(acc: Any, month: str) -> Dict[str, Any]:
    from hrapp.apps.hr.payroll import sheet
    s = sheet.sheet(caller_of(acc), sheet.parse_month(month), {})
    return {"count": s["countAll"], "qolga": s["totals"].get("qolga", 0), "karta": s["totals"].get("karta", 0)}


def pay_months(acc: Any) -> Dict[str, Any]:
    """The archive: the sheet's months (closed, newest first, and this month while open) with their totals as the
    archive page lists them, and payroll v2's closed periods."""
    from hrapp.apps.hr.payroll import sheet, v2
    caller = caller_of(acc)
    out: Dict[str, Any] = {"currency": "UZS (so'm)"}
    try:
        months = sheet.months_list(with_open=True)
        if not (acc.everyone or caller.is_operator):        # the list counts everyone: an account's scope recounts
            months = [dict(m, **_scoped_month(acc, m["month"])) for m in months]
        out["sheet_months"] = [{"month": m["month"], "label": m["label"].get("uz"), "status": m["status"],
                                "people": m["count"], "qolga": m["qolga"], "karta": m["karta"],
                                "closed_at": m.get("closedAt"), "closed_by": m.get("closedBy") or None,
                                "edited_after_close": m.get("edited"), "edit_requests_pending": m.get("pending"),
                                "editing_now": m.get("editing")} for m in months]
    except Exception as exc:  # noqa: BLE001
        out["sheet_months"] = _err(exc)
    try:
        out["payroll_periods_closed"] = [{"month": p["periodStart"][:7], "status": p["status"], "people": p["employees"],
                                          "gross_som": _som(p["gross"]), "deductions_som": _som(p["deductions"]),
                                          "net_som": _som(p["net"]), "pay_date": p.get("payDate")}
                                         for p in v2.archive_list(caller)]
    except Exception as exc:  # noqa: BLE001
        out["payroll_periods_closed"] = _err(exc)
    out["note"] = ("sheet_months = Ish haqi → Xodimlar ish haqi (the page the owner uses; so'm). payroll_periods_closed = "
                   "the older payroll v2 periods (Hisob-kitob davrlari), if any.")
    return out


def pay_person(acc: Any, who: str, month: Any = "") -> Dict[str, Any]:
    """One person's pay for a month: their row of the sheet (every column, as the page), the bonuses given from the
    row with reasons, their payroll v2 entries (fines, bonuses, corrections) and advances / debts."""
    from hrapp.apps.hr.agents import full
    from hrapp.apps.hr.payroll import sheet, v2
    found = _one_person(acc, who)
    if not found:
        return {"error": f"No employee matches «{str(who)[:60]}» among those this person may see."}
    if len(found) > 1:
        return {"error": "Several people match: say which one", "matches": [full._employee_row(p) for p in found]}
    p = found[0]
    try:
        m = _month(month)
        s = sheet.sheet(caller_of(acc), m, {})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    row = next((r for r in s["rows"] if r["employeeId"] == p.id), None)
    out: Dict[str, Any] = {"employee": p.full_name, "month": s["month"], "status": s["status"], "currency": "UZS (so'm)"}
    if row is None:
        out["sheet_row"] = None
        out["sheet_note"] = "Not on this month's sheet (not employed or not paid that month)."
    else:
        out["sheet_row"] = _sheet_row(row, [c["key"] for c in s["columns"]])
        out["sheet_columns"] = {c["key"]: c.get("uz") or c["key"] for c in s["columns"]}
        out["bonuses_from_row"] = [{"amount": b.get("amount"), "reason": b.get("reason"), "by": b.get("by"),
                                    "at": b.get("at")} for b in row.get("bonuses") or []]
        out["kpi_own_percent"] = row.get("kpiOwn")
    caller = caller_of(acc)
    try:
        adj = [a for a in v2.list_adjustments(caller, {}) if a["employeeId"] == p.id and a["periodStart"][:7] == s["month"]]
        out["payroll_entries"] = [_adj_row(a) for a in adj]
        out["advances_and_debts"] = [_adv_row(a) for a in v2.list_advances(caller, {}) if a["employeeId"] == p.id]
    except Exception as exc:  # noqa: BLE001
        out["payroll_entries"] = _err(exc)
    return out


# ------------------------------------------------------------------ fines, bonuses, corrections, advances, debts, sales
def _adj_row(a: Dict[str, Any]) -> Dict[str, Any]:
    return {"name": a["employeeName"], "month": a["periodStart"][:7], "kind": a["kind"], "type": a.get("typeLabel") or None,
            "amount_som": _som(a["effectiveAmount"] if a.get("effectiveAmount") is not None else a.get("amount")),
            "percent": a.get("percent") or None, "reason": a.get("reason") or None, "on": a.get("occurredOn"),
            "status": a["status"], "source": a.get("source"), "by": a.get("createdBy") or None,
            "corrects": a.get("correctsPeriod")}


def _adv_row(a: Dict[str, Any]) -> Dict[str, Any]:
    return {"name": a["employeeName"], "kind": a["kind"], "label": a.get("label") or None,
            "principal_som": _som(a["principal"]), "installment_som": _som(a["installment"]),
            "repaid_som": _som(a["repaid"]), "balance_som": _som(a["balance"]), "start_month": a["startMonth"],
            "issued_on": a["issuedOn"], "status": a["status"]}


KINDS = {"jarima": "FINE", "fine": "FINE", "штраф": "FINE", "bonus": "BONUS", "бонус": "BONUS", "premiya": "BONUS",
         "tuzatish": "CORRECTION", "correction": "CORRECTION", "avans": "ADVANCE", "advance": "ADVANCE", "аванс": "ADVANCE",
         "qarz": "DEBT", "debt": "DEBT", "долг": "DEBT", "savdo": "SALES", "sales": "SALES", "продажи": "SALES"}


def pay_entries(acc: Any, month: Any = "", kind: str = "", who: str = "", offset: Any = 0) -> Dict[str, Any]:
    """The month's entries the payroll pages list: bonuses given from the sheet's rows, payroll v2's fines, bonuses and
    corrections (Jarima va bonuslar), advances and debts (Avans va qarzlar) and the imported sales file (Savdo fayli).
    `kind`: jarima | bonus | tuzatish | avans | qarz | savdo (empty: all). Sums are of every matched row."""
    from hrapp.apps.hr.payroll import v2
    from hrapp.apps.hr.payroll.models import SheetBonus
    caller = caller_of(acc)
    try:
        m = _month(month)
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    want = KINDS.get(_norm(kind), str(kind or "").upper())
    ym = m.strftime("%Y-%m")
    rows: List[Dict[str, Any]] = []
    if want in ("", "BONUS"):
        visible = set(caller.visible().values_list("id", flat=True))
        for b in SheetBonus.objects.filter(month=m, cancelled_at__isnull=True).select_related("employee").order_by("id"):
            if b.employee_id in visible:
                rows.append({"name": b.employee.full_name, "month": ym, "kind": "SHEET_BONUS", "amount_som": int(b.amount),
                             "reason": b.reason or None, "by": b.created_by or None, "at": _iso(b.created_at)})
    if want in ("", "FINE", "BONUS", "CORRECTION"):
        for a in v2.list_adjustments(caller, {}):
            if a["periodStart"][:7] != ym or (want and a["kind"] != want) or a["status"] == "CANCELLED":
                continue
            rows.append(_adj_row(a))
    if want in ("", "ADVANCE", "DEBT"):
        for a in v2.list_advances(caller, {}):
            if (want and a["kind"] != want) or a["status"] == "CANCELLED" or a["startMonth"] > ym:
                continue
            rows.append(_adv_row(a))
    if want in ("", "SALES"):
        for f in v2.list_sales(caller, {"month": ym}):
            rows.append({"name": f["name"], "month": f["month"], "kind": "SALES", "amount_som": _som(f["amount"]),
                         "rows_in_file": f.get("rows")})
    if str(who or "").strip():
        rows = [r for r in rows if _matches(r.get("name") or "", who)]
    sums: Dict[str, int] = {}
    for r in rows:
        if r["kind"] in ("ADVANCE", "DEBT"):
            sums[r["kind"] + "_balance"] = sums.get(r["kind"] + "_balance", 0) + (r.get("balance_som") or 0)
        else:
            sums[r["kind"]] = sums.get(r["kind"], 0) + (r.get("amount_som") or 0)
    out = {"month": ym, "kind": want or "all", "currency": "UZS (so'm)", "count": len(rows), "sums": sums,
           "note": "SHEET_BONUS = bonuses given from the pay sheet's row (its Bonus column). FINE/BONUS/CORRECTION = "
                   "payroll v2 entries. ADVANCE/DEBT = advances and debts with their balance."}
    if not rows:
        out["empty"] = "Nothing of this kind in this month."
    return _paged(out, "rows", rows, offset)


def pay_rules(acc: Any) -> Dict[str, Any]:
    """The pay rules as the settings pages show them: the sheet's default KPI percent and own columns (formulas), the
    sales percent with KPI tiers, seniority bonuses, the lateness fine, the fines and bonuses catalog."""
    from hrapp.apps.hr.payroll import sheet, v2
    cfg = sheet.config()
    out: Dict[str, Any] = {"currency": "UZS (so'm)"}
    out["sheet"] = {"kpi_percent_default": float(cfg.kpi_percent), "hidden_columns": list(cfg.hidden or []),
                    "own_columns": [{"key": c.get("key"), "label": c.get("label") or c.get("uz"), "kind": c.get("kind"),
                                     "formula": c.get("formula") or None, "format": c.get("format"),
                                     "adds_to_qolga": bool(c.get("addToTotal")), "scope": c.get("scope")}
                                    for c in cfg.custom_columns or []],
                    "how_counted": {"oklad_davomat": "oklad × (working days employed − kelmagan) / ish_kuni",
                                    "kpi": "oklad_davomat × kpi_foiz / 100",
                                    "qolga": "oklad_davomat + bonus + kpi (+ own columns switched to add)",
                                    "naqd": "qolga − karta"}}
    try:
        r = v2.rules_json()
        for t in r.get("kpiTiers") or []:
            t["minSales_som"] = _som(t.pop("minSales", 0))
        for s in r.get("seniority") or []:
            s["amount_som"] = _som(s.pop("amount", 0))
        out["payroll_v2"] = r
        out["payroll_v2_note"] = "lateness.amount is in minor units (1 so'm = 100) when its unit is money"
        out["fines_bonuses_catalog"] = [{k: t.get(k) for k in ("id", "kind", "label", "method", "amount", "percent", "active")
                                         if k in t} for t in v2.list_types()]
    except Exception as exc:  # noqa: BLE001
        out["payroll_v2"] = _err(exc)
    return out


def pay_journal(acc: Any, month: Any = "", offset: Any = 0) -> Dict[str, Any]:
    """The pay journal: requests to change a closed month (who asked, why, finance's decision) and every change made
    to a closed month (column, before, after, the row's total before/after, who, when) — the page's «Jurnal»."""
    from hrapp.apps.hr.payroll import sheet
    try:
        m = sheet.parse_month(month) if str(month or "").strip() else None
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    caller = caller_of(acc)
    visible = None if (acc.everyone or caller.is_operator) else set(caller.visible().values_list("id", flat=True))
    changes = [c for c in sheet.changes_list(m, limit=5000) if visible is None or c["employeeId"] in visible]
    reqs = sheet.requests_list(m)
    out = {"month": m.strftime("%Y-%m") if m else "all",
           "edit_requests": [{"month": r["month"], "reason": r["reason"], "status": r["status"], "by": r["requestedBy"],
                              "at": r["requestedAt"], "decided_by": r.get("decidedBy") or None,
                              "decided_at": r.get("decidedAt"), "decision_note": r.get("decisionNote") or None,
                              "changes": r.get("changes")} for r in reqs[:100]],
           "changes_total": len(changes)}
    rows = [{"month": c["month"], "name": c["employee"], "column": c["column"], "before": c["before"], "after": c["after"],
             "qolga_before": c.get("totalBefore"), "qolga_after": c.get("totalAfter"), "note": c.get("note") or None,
             "by": c["by"], "at": c["at"]} for c in changes]
    if not rows and not reqs:
        out["empty"] = "No closed-month edits and no edit requests."
    return _paged(out, "changes", rows, offset)


# ------------------------------------------------------------------ staff
def staff(acc: Any, query: str = "", department: str = "", filial: str = "", status: str = "",
          offset: Any = 0) -> Dict[str, Any]:
    """The staff list (Xodimlar) within the asker's scope: job, department, branch, manager, status, hire date, phone,
    work e-mail, Telegram linked. Every person, paged — never a silent cut."""
    from hrapp.apps.hr.agents import full
    qs = full._find_profiles(acc, query) if str(query or "").strip() else \
        acc.profiles().select_related("employee", "department", "job_title", "office", "manager")
    if department:
        qs = qs.filter(department__name__icontains=str(department)[:80])
    if filial:
        got = pick(sorted({p.office.name for p in acc.profiles().select_related("office") if p.office_id}), filial)
        if "error" in got:
            return {"error": f"filial: {got['error']}", "filial_options": got["options"]}
        qs = qs.filter(office__name=got["value"])
    if status:
        qs = qs.filter(status__iexact=str(status)[:20])
    people = list(qs.order_by("office__name", "department__name", "last_name", "first_name", "id"))
    by_status: Dict[str, int] = {}
    by_filial: Dict[str, int] = {}
    for p in people:
        by_status[p.status] = by_status.get(p.status, 0) + 1
        k = p.office.name if p.office_id else "—"
        by_filial[k] = by_filial.get(k, 0) + 1
    out = {"total": len(people), "by_status": by_status, "by_filial": by_filial}
    return _paged(out, "employees", [full._employee_row(p) for p in people], offset)


def employee(acc: Any, who: str) -> Dict[str, Any]:
    """One employee's page: the card (job, contacts, manager, hire date — never passport, PINFL, birth date, home
    address, card numbers), base salary, this month's sheet row, this month's attendance (the Mini App's month), their
    latest lesson and time off."""
    from hrapp.apps.hr.agents import full
    found = _one_person(acc, who)
    if not found:
        return {"error": f"No employee matches «{str(who)[:60]}» among those this person may see."}
    if len(found) > 1:
        return {"error": "Several people match: say which one", "matches": [full._employee_row(p) for p in found]}
    p = found[0]
    out = full._employee_row(p)
    prof = getattr(p, "payroll_profile", None) if hasattr(p, "payroll_profile") else None
    out["base_salary_som"] = _som(prof.base_salary) if prof else None
    if prof is not None and getattr(prof, "last_working_date", None):
        out["last_working_date"] = _iso(prof.last_working_date)
    out["schedule"] = p.work_schedule.name if getattr(p, "work_schedule_id", None) else None
    out["pay_this_month"] = pay_person(acc, p.full_name, "").get("sheet_row")
    out["attendance_this_month"] = checkin_month(acc, p.full_name, "").get("summary")
    try:
        from hrapp.apps.hr.onboarding.models import Lesson
        last = Lesson.objects.filter(employee=p).order_by("-id").first()
        out["latest_lesson"] = None if last is None else {"title": last.title, "status": last.status, "score": last.score,
                                                          "passed": last.passed, "finished": _iso(last.finished_at)}
    except Exception:  # noqa: BLE001 — no onboarding tables
        pass
    try:
        from hrapp.apps.hr.time_off.models import LeaveRequest
        out["time_off"] = [{"type": r.leave_type.name if r.leave_type_id else None, "from": _iso(r.date_from),
                            "to": _iso(r.date_to), "days": float(r.total_days), "status": r.status}
                           for r in LeaveRequest.objects.filter(employee=p).select_related("leave_type").order_by("-date_from")[:10]]
    except Exception:  # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------ attendance (davomat)
def attendance(acc: Any, date_from: str = "", date_to: str = "", filial: str = "", who: str = "", kind: str = "",
               offset: Any = 0) -> Dict[str, Any]:
    """Attendance of the whole company (or a filial / one person) for any period (default: this month to today), from
    the attendance records the attendance page shows: per person on time, late, absent, on leave, holiday, logged hours,
    late minutes (from the check-in marks); and the days of `kind` (LATE, ABSENT, ON_LEAVE; one person: every day).
    Every person, paged."""
    from hrapp.apps.hr.agents import full
    from hrapp.apps.hr.attendance import services as svc
    from hrapp.apps.hr.attendance.models import AttendanceRecord, AttendanceSession
    today = svc.today_in(svc.company_zone_name())
    try:
        start = date.fromisoformat(str(date_from)[:10]) if date_from else today.replace(day=1)
        end = date.fromisoformat(str(date_to)[:10]) if date_to else today
    except ValueError:
        return {"error": "Dates as YYYY-MM-DD."}
    if end < start:
        start, end = end, start
    if (end - start).days > 400:
        return {"error": "At most about a year at a time: ask by months."}
    people = full._find_profiles(acc, who) if str(who or "").strip() else acc.profiles()
    people = people.select_related("office")
    if filial:
        options = sorted({p.office.name for p in acc.profiles().select_related("office") if p.office_id})
        got = pick(options, filial)
        if "error" in got:
            return {"error": f"filial: {got['error']}", "filial_options": got["options"]}
        people = people.filter(office__name=got["value"])
    plist = list(people)
    ids = [p.id for p in plist]
    want = str(kind or "").upper().strip()
    recs = (AttendanceRecord.objects.filter(work_date__range=(start, end), employee_id__in=ids)
            .exclude(status="REJECTED").order_by("work_date", "employee_id"))
    first_in: Dict[tuple, Any] = {}
    for s in AttendanceSession.objects.filter(work_date__range=(start, end), employee_id__in=ids).order_by("clock_in_at"):
        first_in.setdefault((s.employee_id, s.work_date), s)
    by_id = {p.id: p for p in plist}
    summary: Dict[int, Dict[str, Any]] = {}
    days: List[Dict[str, Any]] = []
    totals = {"ON_TIME": 0, "LATE": 0, "ABSENT": 0, "ON_LEAVE": 0, "HOLIDAY": 0}
    for r in recs:
        p = by_id[r.employee_id]
        s = summary.setdefault(p.id, {"name": p.full_name, "filial": p.office.name if p.office_id else None,
                                      "ON_TIME": 0, "LATE": 0, "ABSENT": 0, "ON_LEAVE": 0, "HOLIDAY": 0,
                                      "logged_hours": 0.0, "late_min": 0})
        s[r.kind] = s.get(r.kind, 0) + 1
        totals[r.kind] = totals.get(r.kind, 0) + 1
        s["logged_hours"] = round(s["logged_hours"] + (r.logged_min or 0) / 60, 1)
        sess = first_in.get((p.id, r.work_date))
        late = svc.late_minutes(p, sess.clock_in_at, svc.zone_name_for(p)) if (r.kind == "LATE" and sess is not None) else None
        s["late_min"] += late or 0
        if (want and r.kind == want) or (not want and str(who or "").strip()):
            days.append({"date": _iso(r.work_date), "name": p.full_name, "kind": r.kind, "late_min": late,
                         "in": svc.hhmm(sess.clock_in_at, svc.zone_name_for(p)) if sess else None,
                         "logged_min": r.logged_min, "status": r.status})
    no_records = [p.full_name for p in plist if p.id not in summary]
    rows = [summary[i] for i in sorted(summary, key=lambda i: (summary[i]["filial"] or "", summary[i]["name"]))]
    if want:
        rows = [r for r in rows if r.get(want)]
    out: Dict[str, Any] = {"date_from": _iso(start), "date_to": _iso(end), "people_asked": len(plist),
                           "people_with_records": len(summary), "day_totals": totals, "kind": want or None,
                           "people_without_any_record": no_records[:200],
                           "note": "Counted from the attendance records (Davomat page). The pay sheet's «Kelmagan» also "
                                   "counts a past working day without any record as absent for people whose attendance "
                                   "is kept: for pay use hr_pay_sheet / hr_pay_person."}
    if days:
        out["days_total"] = len(days)
        out["days"] = days[:300]
        if len(days) > 300:
            out["days_note"] = f"INCOMPLETE: first 300 of {len(days)} days — ask a shorter period or one person"
    key = "people_" + want.lower() if want else "people"
    return _paged(out, key, rows, offset)


def checkin_today(acc: Any, filial: str = "") -> Dict[str, Any]:
    """Today's check-in board, as the HR view of the Mini App shows it (checkin.board): per filial who came, who is
    late (minutes), who has not come yet, who left, who is off or on leave; and the correction requests waiting."""
    from hrapp.apps.hr.attendance import checkin
    caller = caller_of(acc)
    office = None
    b = checkin.board(caller, None)
    if filial:
        got = pick(b["officeNames"], filial)
        if "error" in got:
            return {"error": f"filial: {got['error']}", "filial_options": got["options"]}
        office = got["value"]
        b = checkin.board(caller, office)
    people = []
    for o in b["offices"]:
        for x in o["people"]:
            people.append({"filial": o["name"], "name": x["name"], "job": x.get("job") or None, "status": x["status"],
                           "in": x.get("in"), "out": x.get("out"), "late_min": x.get("lateMin"),
                           "worked_min": x.get("workedMin"), "auto_closed": x.get("autoClosed") or None})
    out: Dict[str, Any] = {"date": b["date"], "filial": office, "totals": b["totals"],
                           "by_filial": [{"filial": o["name"], "totals": o["totals"]} for o in b["offices"]],
                           "corrections_waiting": b.get("pendingCorrections"),
                           "status_words": {"came": "came on time", "late": "came late", "left": "checked out",
                                            "not_yet": "not come yet", "off": "day off", "leave": "on leave"}}
    try:
        out["corrections"] = [{"name": (c.get("employee") or {}).get("name") if isinstance(c.get("employee"), dict) else c.get("employee"),
                               "date": c.get("workDate") or c.get("date"), "kind": c.get("kind"),
                               "in": c.get("clockIn"), "out": c.get("clockOut"), "reason": c.get("reason"),
                               "status": c.get("status")} for c in checkin.corrections_for(caller, "PENDING")[:50]]
    except Exception:  # noqa: BLE001
        pass
    return _paged(out, "people", people, 0)


def checkin_month(acc: Any, who: str, month: Any = "") -> Dict[str, Any]:
    """One person's month of check-ins exactly as the Mini App's HR view shows it (checkin.month_json): every day with
    in / out / late minutes / worked minutes, the summary (workdays, came, late, absent — the pay sheet's rule) and the
    person's pay sheet numbers for that month."""
    from hrapp.apps.hr.agents import full
    from hrapp.apps.hr.attendance import checkin
    found = _one_person(acc, who)
    if not found:
        return {"error": f"No employee matches «{str(who)[:60]}» among those this person may see."}
    if len(found) > 1:
        return {"error": "Several people match: say which one", "matches": [full._employee_row(p) for p in found]}
    try:
        out = checkin.month_json(found[0], _month(month))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    days = [d for d in out["days"] if d["kind"] != "FUTURE"]
    return {"name": found[0].full_name, "month": out["month"], "label": out["label"], "summary": out["summary"],
            "pay_sheet": out.get("sheet"), "days": [{k: v for k, v in d.items() if v not in (None, False)} for d in days]}


# ------------------------------------------------------------------ onboarding: lessons and tests (O'qitish)
def onboarding(acc: Any, status: str = "", offset: Any = 0) -> Dict[str, Any]:
    """Onboarding lessons and tests as the «Darslar» page: per department (each person once, by the latest lesson) how
    many wait, study, are in the test, passed, weak, the average score; and every lesson with the person, status,
    score, passed, questions answered. `status`: waiting | active | testing | done | weak | cancelled."""
    from hrapp.apps.hr.onboarding import services as ob
    caller = caller_of(acc)
    try:
        summary = ob.summary(caller)
        items = ob.lessons(caller, {"status": str(status or "")})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    tot = {k: 0 for k in ("people", "waiting", "active", "testing", "passed", "weak", "cancelled", "noScore")}
    for d in summary["departments"]:
        for k in tot:
            tot[k] += d.get(k) or 0
    rows = [{"lesson_id": x["id"], "name": x["employee"]["name"], "department": x["employee"]["department"],
             "job": x["employee"]["jobTitle"], "title": x["title"], "status": x["status"], "score": x["score"],
             "pass_score": x["passScore"], "passed": x["passed"], "weak": x["weak"], "attempt": x["attempt"],
             "questions": x["questions"], "answered": x["answered"], "assigned": x["assignedAt"],
             "finished": x["finishedAt"], "problem": x.get("problem") or None} for x in items]
    out = {"totals_latest_lesson_per_person": tot, "by_department": summary["departments"], "lessons_total": len(rows),
           "status_filter": status or None,
           "status_words": {"waiting": "assigned, not started", "active": "studying now", "testing": "in the test",
                            "done": "finished", "cancelled": "cancelled"}}
    if not rows:
        out["empty"] = "No lessons" + (f" with status {status}" if status else "") + "."
    return _paged(out, "lessons", rows, offset)


def lesson(acc: Any, who: str = "", lesson_id: Any = None) -> Dict[str, Any]:
    """One lesson's test: each question, the person's answer, the verdict and points (the answer key only once the
    lesson is over, as the page). By lesson id, or the person's latest lesson."""
    from hrapp.apps.hr.onboarding import services as ob
    from hrapp.apps.hr.onboarding.models import Lesson
    caller = caller_of(acc)
    if lesson_id not in (None, "", 0):
        lid = int(lesson_id)
    else:
        found = _one_person(acc, who)
        if not found:
            return {"error": f"No employee matches «{str(who)[:60]}»."}
        if len(found) > 1:
            return {"error": "Several people match: say which one", "matches": [p.full_name for p in found]}
        last = Lesson.objects.filter(employee=found[0]).order_by("-id").first()
        if last is None:
            return {"error": f"{found[0].full_name} has no lessons."}
        lid = last.id
    try:
        d = ob.detail(caller, lid, reads_materials=True)
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    return {"lesson_id": d["id"], "name": d["employee"]["name"], "title": d["title"], "status": d["status"],
            "score": d["score"], "pass_score": d["passScore"], "passed": d["passed"], "attempt": d["attempt"],
            "materials": [m["title"] for m in d.get("materials") or []],
            "questions": [{"n": q["seq"], "question": q["text"], "answer": q["answer"], "verdict": q["verdict"],
                           "points": q["points"], "feedback": q["feedback"]} for q in d.get("items") or []]}


# ------------------------------------------------------------------ recruiting
def recruitment(acc: Any, status: str = "", offset: Any = 0) -> Dict[str, Any]:
    """Recruiting as the Vakansiyalar / Rezerv / Outreach pages: every vacancy (status, department, office, how many
    needed, closing date) with its candidates — total (the page's candidateCount) and per stage; the reserve; candidates
    added in the last 7 and 30 days; the outreach queue by status."""
    from django.db.models import Count

    from hrapp.apps.hr.recruitment import services as rs
    from hrapp.apps.hr.recruitment.models import Candidate
    caller = caller_of(acc)
    try:
        jobs = rs.list_jobs(caller, True, {"status": str(status or "")})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    per_stage: Dict[int, Dict[str, int]] = {}
    for job_id, stage, n in (Candidate.objects.filter(job_id__in=[j["id"] for j in jobs])
                             .values_list("job_id", "stage__name").annotate(n=Count("id")).order_by()):
        per_stage.setdefault(job_id, {})[stage or "—"] = n
    t = rs.now()
    out: Dict[str, Any] = {
        "vacancies_total": len(jobs), "by_status": {},
        "reserve": Candidate.objects.filter(job__isnull=True).count(),
        "candidates_all": Candidate.objects.count(),
        "added_last_7_days": Candidate.objects.filter(applied_at__gte=t - timedelta(days=7)).count(),
        "added_last_30_days": Candidate.objects.filter(applied_at__gte=t - timedelta(days=30)).count(),
    }
    for j in jobs:
        out["by_status"][j["status"]] = out["by_status"].get(j["status"], 0) + 1
    try:
        from hrapp.apps.hr.recruitment.yollash_models import OutreachMessage
        out["outreach_by_status"] = dict(OutreachMessage.objects.values_list("status").annotate(n=Count("id")).order_by())
    except Exception:  # noqa: BLE001
        pass
    rows = [{"title": j["title"], "status": j["status"], "department": j.get("department") or None,
             "office": j.get("office") or None, "quantity": j.get("quantity"), "closing_date": j.get("closingDate"),
             "created": (j.get("createdAt") or "")[:10] or None, "candidates": j["candidateCount"],
             "by_stage": per_stage.get(j["id"], {})} for j in jobs]
    return _paged(out, "vacancies", rows, offset)


def recruiter_chats(acc: Any, days: Any = 30, offset: Any = 0) -> Dict[str, Any]:
    """The recruiter's conversations in the candidate bot (newest first): who, which vacancy, the bot's state, how many
    messages, when the last one was and its first words, the candidate's stage. The whole dialog: hr_candidate."""
    from django.utils import timezone

    from hrapp.apps.hr.recruitment.yollash import dialog
    from hrapp.apps.hr.recruitment.yollash_models import BotChat
    try:
        n = max(1, min(400, int(days or 30)))
    except (TypeError, ValueError):
        n = 30
    since = timezone.now() - timedelta(days=n)
    rows = []
    for chat in (BotChat.objects.filter(updated_at__gte=since).select_related("candidate", "candidate__stage", "job")
                 .order_by("-updated_at")):
        turns = dialog.of_chat(chat.data)
        c = chat.candidate
        last = turns[-1] if turns else None
        rows.append({"candidate": (f"{c.first_name} {c.last_name}".strip() if c else None),
                     "ref": f"K-{c.id}" if c else None, "vacancy": chat.job.title if chat.job_id else None,
                     "stage": c.stage.name if c and c.stage_id else None, "bot_state": chat.state,
                     "language": chat.language, "messages": len(turns), "last_at": _iso(chat.updated_at),
                     "last_by": ("candidate" if last and last.get("by") == "person" else "recruiter") if last else None,
                     "last_text": (str(last.get("text") or "")[:160] if last else None)})
    out = {"days": n, "chats": len(rows), "note": "Summaries; one person's whole dialog and interview: hr_candidate."}
    return _paged(out, "conversations", rows, offset)


# ------------------------------------------------------------------ time off
_LEAVE_STATUS = {"PENDING": ("pending", "waiting", "kutilmoqda", "kutyapti", "kutmoqda", "ожидает", "ожидание",
                             "на рассмотрении", "new", "yangi"),
                 "APPROVED": ("approved", "tasdiqlangan", "tasdiqlandi", "одобрено", "одобрен", "утверждено"),
                 "REJECTED": ("rejected", "rad etilgan", "rad etildi", "отклонено", "отклонён", "отказано"),
                 "CANCELLED": ("cancelled", "canceled", "bekor qilingan", "bekor", "отменено", "отменён")}


def _leave_status(status: Any) -> str:
    """A status as the model passed it (PENDING, «kutilmoqda», «ожидает») → the stored value, or "" when unknown."""
    s = str(status or "").strip().lower()[:30]
    if not s:
        return ""
    for key, words in _LEAVE_STATUS.items():
        if s == key.lower() or s in words:
            return key
    return ""


def time_off(acc: Any, date_from: str = "", date_to: str = "", status: str = "", offset: Any = 0) -> Dict[str, Any]:
    """Time off (Ta'til / Javob so'rash): requests overlapping the period (default: this month) with type, days and
    status, within the asker's scope. Waiting requests (status PENDING) have no default period: «nechta ariza kutyapti»
    is every waiting request whatever its dates (2026-11-27 audit: the agent narrowed the dates itself and said 0 of 3).
    A period given with PENDING still filters, and the answer then counts the waiting requests outside it."""
    from hrapp.apps.hr.attendance import services as svc
    from hrapp.apps.hr.time_off.models import LeaveRequest
    want = _leave_status(status)
    today = svc.today_in(svc.company_zone_name())
    whole = want == "PENDING" and not date_from and not date_to
    try:
        start = date.fromisoformat(str(date_from)[:10]) if date_from else (None if whole else today.replace(day=1))
        end = (date.fromisoformat(str(date_to)[:10]) if date_to
               else None if (whole or start is None) else
               (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
        if want == "PENDING" and date_to and not date_from:
            start = None
    except ValueError:
        return {"error": "Dates as YYYY-MM-DD."}
    mine = LeaveRequest.objects.filter(employee__in=acc.profiles())
    qs = mine
    if end is not None:
        qs = qs.filter(date_from__lte=end)
    if start is not None:
        qs = qs.filter(date_to__gte=start)
    qs = qs.select_related("employee", "leave_type").order_by("date_from", "id")
    if want:
        qs = qs.filter(status__iexact=want)
    rows = [{"name": r.employee.full_name, "type": r.leave_type.name if r.leave_type_id else None, "from": _iso(r.date_from),
             "to": _iso(r.date_to), "days": float(r.total_days), "status": r.status} for r in qs]
    by_status: Dict[str, int] = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    out = {"date_from": _iso(start) if start else None, "date_to": _iso(end) if end else None,
           "requests": len(rows), "by_status": by_status}
    if whole:
        out["period"] = "all dates (waiting requests are counted whatever their dates)"
    if want == "PENDING" and not whole:
        outside = mine.filter(status="PENDING").count() - len(rows)
        if outside > 0:
            out["pending_outside_period"] = outside
            out["note"] = (f"{outside} more waiting request(s) fall outside this period; "
                           "call again with status=PENDING and no dates for all of them.")
    if not rows:
        out["empty"] = "No time-off requests in this period." if not whole else "No waiting time-off requests."
    if status and not want:
        out["status_unknown"] = f"Status {status!r} is not one of PENDING, APPROVED, REJECTED, CANCELLED; not filtered."
    return _paged(out, "rows", rows, offset)
