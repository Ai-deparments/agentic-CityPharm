"""The finance department's read-only MCP endpoint over payroll (payroll v2, 2026-11-17): POST /api/hr/finance/mcp.

Why its own endpoint: hrapp/runtime/mcp_server.py is the runtime's MCP front (ask a department, approvals, costs)
with no authentication of its own; finance needs a narrow, token-checked door that reads closed and calculated payroll
and nothing else, so this is a small JSON-RPC 2.0 handler of the MCP methods it needs (initialize, ping, tools/list,
tools/call), served by the web pages' server like every other /api/hr route (127.0.0.1, or the public address only
over Caddy's HTTPS).

  * Authorization: `Authorization: Bearer <token>`; the token is the company's env variable HR_FINANCE_MCP_TOKEN
    (≥ 32 characters), set on the HR web page (Payroll → Rules → Finance MCP: generated or typed, never shown back:
    only its fingerprint) and kept in the company's .env by envfile.write_env. Compared in constant time.
  * Read-only, and only periods that are CALCULATED, FROZEN or PAID (a DRAFT is not finance's yet); per person:
    name, employee number, department, gross, deductions, net — never a bank account or anything personal.
  * The month's payroll sheet (owner 20.11, sheet.py): `sheet_*` tools read the months (closed: the archive snapshot;
    the current open month live, `final: false`), one month's rows by person and column, totals by branch or
    department, the edit requests and the journal — the same `sheet.compute` the page uses, so the figures agree to
    the so'm (amounts in whole so'm). `sheet_decide` approves or rejects HR's request to change a closed month: the one
    write finance has, in the name `moliya-mcp:<token fingerprint>`.
  * Every call (and every refusal) is an audit row `hr.finance_mcp.<tool>` / `hr.finance_mcp.refused` with the
    address, the token's fingerprint and the number of rows — never an amount.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from django.db.models import Count, Sum

from .models import PayrollPeriod, PayrollRecord, PeriodStatus

ENV_VAR = "HR_FINANCE_MCP_TOKEN"
PATH = "/api/hr/finance/mcp"
MIN_TOKEN, MAX_TOKEN = 32, 256
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
VISIBLE = (PeriodStatus.CALCULATED, PeriodStatus.FROZEN, PeriodStatus.PAID)
MAX_LINES = 5000

_cache: Dict[str, Tuple[tuple, str]] = {}


# ------------------------------------------------------------------ the token
def env_path() -> Optional[Path]:
    folder = getattr(settings, "COMPANY_DIR", None)
    return Path(folder) / ".env" if folder else None


def configured() -> str:
    """The token in force. A company's .env is the only source when there is a company folder (read again when it
    changes, so a token cleared on the page stops working at once even though the process started with it in its
    environment); without one (a test, a developer's shell) the environment."""
    path = env_path()
    if path is None:
        return os.environ.get(ENV_VAR, "")
    try:
        st = path.stat()
    except OSError:
        return ""
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)              # write_env replaces the file: a new inode every time
    key = str(path)
    hit = _cache.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    from hrapp.envfile import read_env
    value = read_env(path).get(ENV_VAR, "")
    _cache[key] = (stamp, value)
    return value


def fingerprint(token: str) -> Optional[str]:
    return hashlib.sha256(token.encode()).hexdigest()[:12] if token else None


def check(header: str) -> Tuple[bool, Optional[str]]:
    """(allowed, the given token's fingerprint) for an Authorization header."""
    expected = configured()
    scheme, _, given = (header or "").partition(" ")
    given = given.strip()
    if scheme.lower() != "bearer" or not given:
        return False, None
    if len(expected) < MIN_TOKEN:
        return False, fingerprint(given)
    ok = hmac.compare_digest(hashlib.sha256(given.encode()).digest(), hashlib.sha256(expected.encode()).digest())
    return ok, fingerprint(given)


def valid_token(token: Any) -> bool:
    return (isinstance(token, str) and MIN_TOKEN <= len(token) <= MAX_TOKEN and token.isascii() and token.isprintable()
            and not any(ch.isspace() or ch in "\"'#\\" for ch in token))


def set_token(body: dict) -> Tuple[Optional[str], str]:
    """{generate: true} | {token: "..."} | {clear: true} → (the generated token to show once, or None; what was done)."""
    from hrapp.envfile import write_env
    path = env_path()
    if path is None:
        raise ValueError("no_company")
    if body.get("clear") is True:
        write_env(path, {ENV_VAR: None})
        return None, "cleared"
    if body.get("generate") is True:
        token = secrets.token_urlsafe(32)
        write_env(path, {ENV_VAR: token})
        return token, "generated"
    token = body.get("token")
    if not valid_token(token):
        raise ValueError("token")
    write_env(path, {ENV_VAR: token})
    return None, "set"


def last_calls(limit: int = 10) -> List[dict]:
    from hrapp.apps.operations.models import AuditEntry
    out = []
    for ts, kind, detail in (AuditEntry.objects.filter(agent="web", kind__startswith="hr.finance_mcp.")
                             .order_by("-id").values_list("ts", "kind", "detail")[:limit]):
        from datetime import datetime, timezone
        try:
            d = json.loads(detail or "{}")
        except ValueError:
            d = {}
        out.append({"at": datetime.fromtimestamp(ts or 0, tz=timezone.utc).isoformat(), "tool": str(d.get("tool") or kind.rsplit(".", 1)[-1])[:60],
                    "ok": kind != "hr.finance_mcp.refused" and d.get("ok", True) is not False})
    return out


def state(url: str) -> dict:
    token = configured()
    ok = len(token) >= MIN_TOKEN
    return {"url": url, "envVar": ENV_VAR, "tokenSet": ok, "fingerprint": fingerprint(token) if ok else None, "lastCalls": last_calls()}


# ------------------------------------------------------------------ the tools
TOOLS = [
    {"name": "list_periods",
     "description": "Payroll periods finance may read (CALCULATED, FROZEN, PAID; newest first): id, dates, status, final "
                    "(FROZEN or PAID: will not change), stale (CALCULATED but changed since: the figures are out of date "
                    "until HR recalculates), employees and totals in minor units (1 so'm = 100).",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 120}}, "additionalProperties": False}},
    {"name": "period_totals",
     "description": "One period's totals in minor units: employees, gross, deductions, net, and the sum of each kind of "
                    "line (base, commission, KPI, seniority, bonus, fines, advances, debts, corrections, ...).",
     "inputSchema": {"type": "object", "properties": {"period": {"type": "integer"}}, "required": ["period"], "additionalProperties": False}},
    {"name": "payroll_lines",
     "description": "One period, one line per employee: name, employee number, department, gross, deductions, net (minor "
                    "units). No bank details. `final` says whether the period can still change.",
     "inputSchema": {"type": "object", "properties": {"period": {"type": "integer"}}, "required": ["period"], "additionalProperties": False}},
    {"name": "sheet_months",
     "description": "The payroll sheet's months (owner 20.11): every closed month from the archive (final, edited or not, "
                    "pending edit requests) and the current open month (final: false). Totals in whole so'm: qolga (what "
                    "people get in all), karta (paid to cards; demo amounts until the accounting system is connected), people count.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "sheet_month",
     "description": "One month of the payroll sheet, one row per employee: name, employee number, filial, bolim, lavozim "
                    "and every numeric column (oklad, ish_kuni, kelmagan, ushlanma, oklad_davomat, bonus, kpi_foiz, kpi, "
                    "karta, naqd, qolga and the company's own columns), whole so'm; the column list; the totals. "
                    "Optional filters filial/bolim/lavozim narrow the rows and the totals.",
     "inputSchema": {"type": "object", "properties": {"month": {"type": "string", "pattern": "^\\d{4}-\\d{2}$"},
                                                     "filial": {"type": "string"}, "bolim": {"type": "string"}, "lavozim": {"type": "string"}},
                     "required": ["month"], "additionalProperties": False}},
    {"name": "sheet_totals",
     "description": "One month's totals of every numeric column, overall and by filial or by bolim (department), whole so'm.",
     "inputSchema": {"type": "object", "properties": {"month": {"type": "string"}, "by": {"type": "string", "enum": ["filial", "bolim"]}},
                     "required": ["month"], "additionalProperties": False}},
    {"name": "sheet_edit_requests",
     "description": "HR's requests to change a closed month: reason, who asked and when, status (PENDING, APPROVED, "
                    "REJECTED, DONE), who decided, how many changes were made, unused (approved but nothing changed).",
     "inputSchema": {"type": "object", "properties": {"month": {"type": "string"}, "status": {"type": "string",
                     "enum": ["PENDING", "APPROVED", "REJECTED", "DONE"]}}, "additionalProperties": False}},
    {"name": "sheet_decide",
     "description": "Approve or reject one PENDING request (`decision`: approve | reject; a rejection needs a `note`). "
                    "After approval HR may change the closed month; every change is in sheet_changes.",
     "inputSchema": {"type": "object", "properties": {"request": {"type": "integer"}, "decision": {"type": "string", "enum": ["approve", "reject"]},
                                                     "note": {"type": "string"}}, "required": ["request", "decision"], "additionalProperties": False}},
    {"name": "sheet_changes",
     "description": "The journal of a month (kept for ever): closing, decisions, every change with the person, the column, "
                    "before and after, the row's qolga before and after, who and when, under which request.",
     "inputSchema": {"type": "object", "properties": {"month": {"type": "string"}}, "required": ["month"], "additionalProperties": False}},
]


class ToolError(Exception):
    pass


def _period(args: dict) -> PayrollPeriod:
    pid = args.get("period")
    if isinstance(pid, bool) or not isinstance(pid, int):
        raise ToolError("period: the id of a period from list_periods")
    p = PayrollPeriod.objects.filter(id=pid, status__in=VISIBLE).first()
    if p is None:
        raise ToolError("no such period finance may read (only CALCULATED, FROZEN or PAID)")
    return p


def _period_head(p: PayrollPeriod) -> dict:
    return {"id": p.id, "start": p.period_start.isoformat(), "end": p.period_end.isoformat(), "status": p.status,
            "final": p.status in (PeriodStatus.FROZEN, PeriodStatus.PAID), "stale": p.stale,
            "payDate": p.pay_date.isoformat() if p.pay_date else None,
            "currency": "UZS", "unit": "minor (1/100 so'm)"}


def _sheet_month(args: dict):
    from hrapp.apps.hr.access import HrError
    from . import sheet
    try:
        return sheet.parse_month(args.get("month"))
    except HrError:
        raise ToolError("month: YYYY-MM")


def _sheet_tool(name: str, args: dict, actor: str) -> Tuple[Any, int]:
    from hrapp.apps.hr.access import HrError
    from . import sheet
    try:
        if name == "sheet_months":
            items = sheet.months_list(with_open=True)
            for i in items:
                i["final"] = i["status"] == "CLOSED"
            return {"unit": "so'm", "months": items}, len(items)
        if name in ("sheet_month", "sheet_totals"):
            month = _sheet_month(args)
            filters = {k: str(args.get(k) or "") for k in sheet.FILTERS}
            s = sheet.sheet(None, month, filters)
            head = {"month": s["month"], "status": s["status"], "final": s["status"] == "CLOSED", "edited": s["edited"],
                    "unit": "so'm", "onec": s["onec"], "count": s["count"], "totals": s["totals"]}
            if name == "sheet_totals":
                by = args.get("by") or "filial"
                if by not in ("filial", "bolim"):
                    raise ToolError("by: filial | bolim")
                return {**head, "by": by, "groups": s["byFilial"] if by == "filial" else s["byBolim"]}, len(s["byFilial"])
            cols = [{"key": c["key"], "label": c["uz"], "type": c["type"], "custom": c["custom"], "formula": c.get("formula") or None}
                    for c in s["columns"]]
            rows = [{"employee": r["name"], "employeeNo": r["employeeNo"], "kartaSource": r["kartaSource"], **r["values"]} for r in s["rows"]]
            return {**head, "columns": cols, "rows": rows}, len(rows)
        if name == "sheet_edit_requests":
            month = _sheet_month(args) if args.get("month") else None
            status = args.get("status")
            if status is not None and status not in ("PENDING", "APPROVED", "REJECTED", "DONE"):
                raise ToolError("status: PENDING | APPROVED | REJECTED | DONE")
            items = sheet.requests_list(month, status)
            return {"requests": items}, len(items)
        if name == "sheet_decide":
            out = sheet.decide(args.get("request"), {"decision": args.get("decision"), "note": args.get("note") or ""}, actor)
            return {"request": out}, 1
        if name == "sheet_changes":
            items = sheet.changes_list(_sheet_month(args))
            return {"unit": "so'm", "changes": items}, len(items)
    except HrError as exc:
        raise ToolError(str(exc))
    raise ToolError(f"unknown tool {name!r}")


def call(name: str, args: dict, actor: str = "moliya-mcp") -> Tuple[Any, int]:
    """(the tool's answer, how many rows it gave)."""
    if name.startswith("sheet_"):
        return _sheet_tool(name, args, actor)
    if name == "list_periods":
        limit = args.get("limit", 24)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 120:
            raise ToolError("limit: 1..120")
        out = []
        for p in PayrollPeriod.objects.filter(status__in=VISIBLE).order_by("-period_start")[:limit]:
            agg = PayrollRecord.objects.filter(period=p).aggregate(n=Count("id"), gross=Sum("gross"), ded=Sum("total_deductions"), net=Sum("net"))
            out.append({**_period_head(p), "employees": agg["n"] or 0, "gross": agg["gross"] or 0, "deductions": agg["ded"] or 0,
                        "net": agg["net"] or 0})
        return {"periods": out}, len(out)
    if name == "period_totals":
        p = _period(args)
        records = list(PayrollRecord.objects.filter(period=p).prefetch_related("lines"))
        by: Dict[str, int] = {"BASE": sum(r.actual for r in records)}
        for r in records:
            for line in r.lines.all():
                by[line.category] = by.get(line.category, 0) + line.amount
        return {"period": _period_head(p), "employees": len(records), "gross": sum(r.gross for r in records),
                "deductions": sum(r.total_deductions for r in records), "net": sum(r.net for r in records), "byCategory": by}, 1
    if name == "payroll_lines":
        p = _period(args)
        rows = [{"employee": r.employee.full_name, "employeeNo": r.employee.legacy_id or str(r.employee_id),
                 "department": r.employee.department.name if r.employee.department_id else "",
                 "gross": r.gross, "deductions": r.total_deductions, "net": r.net}
                for r in (PayrollRecord.objects.filter(period=p).select_related("employee", "employee__department")
                          .order_by("employee__first_name", "employee__last_name", "id")[:MAX_LINES])]
        return {"period": _period_head(p), "lines": rows, "netTotal": sum(r["net"] for r in rows)}, len(rows)
    raise ToolError(f"unknown tool {name!r}")


# ------------------------------------------------------------------ JSON-RPC
def _error(rid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def handle(message: Any, actor: str = "moliya-mcp") -> Tuple[Optional[dict], dict]:
    """(the JSON-RPC answer or None for a notification, what to audit)."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(None, -32600, "invalid request (one JSON-RPC 2.0 object; batches are not taken)"), {"tool": "invalid", "ok": False}
    rid, method, params = message.get("id"), message["method"], message.get("params") or {}
    if "id" not in message:                                          # a notification: nothing to answer
        return None, {"tool": method[:60], "ok": True}
    if not isinstance(params, dict):
        return _error(rid, -32602, "params: object expected"), {"tool": method[:60], "ok": False}
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "hrapp-hr-finance", "version": "1.0"},
            "instructions": "Payroll for finance. period tools: integer minor units (1 so'm = 100), only CALCULATED, "
                            "FROZEN and PAID periods; `final` = FROZEN or PAID (will not change). sheet_* tools: the month's "
                            "payroll sheet in whole so'm, the same figures as the HR page; sheet_decide approves or rejects "
                            "HR's request to change a closed month."}}, {"tool": "initialize", "ok": True}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}, {"tool": "ping", "ok": True}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}, {"tool": "tools/list", "ok": True}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(args, dict):
            return _error(rid, -32602, "tools/call: name and arguments"), {"tool": "tools/call", "ok": False}
        try:
            data, rows = call(name, args, actor)
        except ToolError as exc:
            return ({"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": str(exc)}], "isError": True}},
                    {"tool": name[:60], "ok": False})
        audit = {"tool": name, "ok": True, "rows": rows}
        if isinstance(args.get("period"), int) and not isinstance(args.get("period"), bool):
            audit["period"] = args["period"]                    # an id only: never what a caller typed
        if isinstance(args.get("request"), int) and not isinstance(args.get("request"), bool):
            audit["edit_request"] = args["request"]
        return ({"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}], "structuredContent": data, "isError": False}},
            audit)
    return _error(rid, -32601, f"method not found: {method[:60]}"), {"tool": method[:60], "ok": False}
