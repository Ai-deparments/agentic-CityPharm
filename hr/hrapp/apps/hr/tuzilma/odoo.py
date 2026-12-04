"""The company's Odoo into HR — Odoo is only READ; Odoo is the main source of who works where (02.12).

    hrapp odoo-import                 the plan only (dry run, the default): how many departments, offices, job titles,
                                      employees, leave types and leaves would be created or updated; nothing is written
    hrapp odoo-import --apply         a backup of the HR database first, then the same plan written in one transaction
    hrapp odoo-import --from-json F   the same from a file ({"departments": [...], "employees": [...]}, Odoo's shape):
                                      a stand, a test, or an export somebody made by hand
    hrapp odoo-sync                   the regular synchronisation (the hourly timer, the page's «Sinxronlash» button):
                                      read, then write — a backup only once a company day and only when something
                                      changes; its time and counts or its error are kept for the page (sync())

The connection is the company's .env: ODOO_URL, ODOO_DB, ODOO_API_KEY (an API key of a user who may read hr.employee
and hr.department), ODOO_LOGIN (only for the older /jsonrpc way), ODOO_PROTOCOL json2 (Odoo 17+, default) | jsonrpc | mcp (the
Odoo "MCP Server" module: ODOO_API_KEY is its read-only scoped key, ODOO_DB not needed),
ODOO_COMPANY_IDS (optional "1,2": only these companies), ODOO_BRANCH_FROM work_location | company (what an HR office —
a filial — is made of; default work_location, a person without one gets the company's name).

What is read: hr.employee and hr.department (needed), hr.job, hr.work.location, hr.leave.type, hr.leave (each skipped,
and said so, when the key may not read it). Archived rows are read too (to mark, never to make).

Idempotent: every row it makes or finds is linked by its Odoo id (hr_external_ref), so the next run updates the same
rows and never doubles a person. A row typed in by hand with the same name and no link yet is linked, not doubled (an
employee by full name, a department, job title, office or leave type by name): its «added by hand» mark goes.

What it owns on an employee (EMPLOYEE_OWNS): the name, work e-mail, work and mobile phone, birth date, gender, legal
name, job title, department, office, manager and the badge number — each only when Odoo has a value; those fields are
then closed in HR's pages and API (manba.py), the rest (status, schedule, pay, KPI, notes, hire date…) stays HR's. An
empty field in Odoo never erases what HR has. Not read at all: private address, e-mail and phone, ID and passport,
bank accounts, wage and contracts, marital status, nationality, emergency contacts.

Someone archived in Odoo is not created; one already in HR is kept, marked «archived in Odoo» and left to a person to
decide (never deactivated or deleted here) — the same for one deleted in Odoo (gone from a full read).
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from django.db import transaction

from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, JobTitle, Office
from hrapp.apps.hr.employees.models import EmployeeAddress, EmployeeCard, Gender, PersonalInfo
from hrapp.apps.staff.models import Employee

from .models import ExternalRef, OdooSync

SOURCE = "odoo"
READ_METHODS = frozenset({"search_read", "fields_get"})          # nothing else is ever sent to Odoo
DEPARTMENT_FIELDS = ("name", "complete_name", "parent_id", "manager_id", "company_id", "active")
EMPLOYEE_FIELDS = ("name", "job_title", "job_id", "department_id", "parent_id", "work_email", "work_phone", "mobile_phone",
                   "birthday", "sex", "legal_name", "registration_number", "barcode", "work_location_id", "company_id",
                   "active", "first_contract_date", "contract_date_start")
JOB_FIELDS = ("name", "department_id", "company_id", "active")
LOCATION_FIELDS = ("name", "company_id", "active")
LEAVE_TYPE_FIELDS = ("name", "unpaid", "request_unit", "company_id", "active")
LEAVE_FIELDS = ("employee_id", "holiday_status_id", "request_date_from", "request_date_to", "date_from", "date_to",
                "number_of_days", "state", "company_id")
OPTIONAL = (("jobs", "hr.job", JOB_FIELDS), ("locations", "hr.work.location", LOCATION_FIELDS),
            ("leave_types", "hr.leave.type", LEAVE_TYPE_FIELDS), ("leaves", "hr.leave", LEAVE_FIELDS))
PAGE = 500
TIMEOUT = 30
MCP_PAGE = 100          # the MCP Server module gives at most 100 rows a call and has no offset: we walk by id
MCP_PAUSE = 1.0         # seconds between MCP calls: the module rate-limits, and the Odoo is shared with the company
MCP_TOOLS = {"search_read": "odoo_search_read", "fields_get": "odoo_fields_get"}


class OdooError(RuntimeError):
    """code: odoo.not_configured | odoo.http | odoo.denied | odoo.quota | odoo.answer | odoo.write_refused | odoo.busy |
    odoo.backup"""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ reading Odoo
@dataclass
class OdooConfig:
    url: str
    db: str
    key: str
    login: str = ""
    protocol: str = "json2"
    company_ids: Tuple[int, ...] = ()
    branch_from: str = "work_location"

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "OdooConfig":
        e = os.environ if env is None else env
        url, db, key = (e.get("ODOO_URL") or "").strip().rstrip("/"), (e.get("ODOO_DB") or "").strip(), (e.get("ODOO_API_KEY") or "").strip()
        protocol = (e.get("ODOO_PROTOCOL") or "json2").strip().lower()
        if protocol not in ("json2", "jsonrpc", "mcp"):
            raise OdooError("ODOO_PROTOCOL must be json2, jsonrpc or mcp", "odoo.not_configured")
        need = (("ODOO_URL", url), ("ODOO_API_KEY", key)) if protocol == "mcp" else (("ODOO_URL", url), ("ODOO_DB", db), ("ODOO_API_KEY", key))
        missing = [n for n, v in need if not v]
        if missing:
            raise OdooError("Odoo is not connected: empty " + ", ".join(missing) + " in the company's .env", "odoo.not_configured")
        login = (e.get("ODOO_LOGIN") or "").strip()
        if protocol == "jsonrpc" and not login:
            raise OdooError("Odoo is not connected: empty ODOO_LOGIN (needed by ODOO_PROTOCOL=jsonrpc)", "odoo.not_configured")
        companies = tuple(int(x) for x in re.findall(r"\d+", e.get("ODOO_COMPANY_IDS") or ""))
        branch_from = (e.get("ODOO_BRANCH_FROM") or "work_location").strip()
        if branch_from not in ("work_location", "company"):
            branch_from = "work_location"
        return cls(url, db, key, login, protocol, companies, branch_from)

    @staticmethod
    def configured(env: Optional[Dict[str, str]] = None) -> bool:
        try:
            OdooConfig.from_env(env)
            return True
        except OdooError:
            return False


Transport = Callable[[str, Dict[str, str], Dict[str, Any]], Any]


def _http(url: str, headers: Dict[str, str], body: Dict[str, Any]) -> Any:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 — the company's own Odoo URL
            text = r.read().decode()
            if text.lstrip().startswith(("event:", "data:")):   # MCP may answer as a server-sent event
                text = [ln[5:] for ln in text.splitlines() if ln.startswith("data:")][-1]
            return json.loads(text or "null")
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors="replace")[:300]
        code = "odoo.denied" if exc.code in (401, 403) else "odoo.quota" if exc.code == 429 else "odoo.http"
        raise OdooError(f"Odoo answered {exc.code}: {_short(text)}", code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OdooError(f"Odoo is not reachable: {exc}", "odoo.http") from None
    except ValueError:
        raise OdooError("Odoo's answer is not JSON", "odoo.answer") from None


def _refusal(msg: str) -> str:
    low = msg.lower()
    if "quota" in low or "rate limit" in low or "too many" in low or "limit exceeded" in low:
        return "odoo.quota"
    return "odoo.denied" if "scope" in low or "access" in low or "not allowed" in low else "odoo.answer"


def _short(text: str) -> str:
    try:
        body = json.loads(text)
        return str(body.get("message") or body.get("error", {}).get("message") or text)[:200]
    except (ValueError, AttributeError):
        return text[:200]


class OdooReader:
    """Only search_read and fields_get, by either of Odoo's two web APIs. Anything else is refused before the network."""

    def __init__(self, config: OdooConfig, transport: Optional[Transport] = None, sleep: Callable[[float], None] = None,
                 fields_cache: Optional[Dict[str, List[str]]] = None):
        import time
        self.c, self.send, self._uid = config, transport or _http, None
        self._sleep, self._clock, self._last = sleep or time.sleep, time.monotonic, None
        self.fields_cache: Dict[str, List[str]] = dict(fields_cache or {})   # {model: names}: asked once a day (sync)
        self.asked_fields = False                                           # a fields_get went out this run
        self.calls = 0

    def _call(self, model: str, method: str, kwargs: Dict[str, Any]) -> Any:
        if method not in READ_METHODS:
            raise OdooError(f"{method} is not a read: refused", "odoo.write_refused")
        self.calls += 1
        if self.c.protocol == "mcp":
            return self._mcp(model, method, kwargs)
        if self.c.protocol == "json2":
            headers = {"Authorization": f"bearer {self.c.key}", "X-Odoo-Database": self.c.db}
            return self.send(f"{self.c.url}/json/2/{model}/{method}", headers, kwargs)
        uid = self._login()
        args = kwargs.pop("_args", [])
        body = {"jsonrpc": "2.0", "method": "call", "id": 1,
                "params": {"service": "object", "method": "execute_kw",
                           "args": [self.c.db, uid, self.c.key, model, method, args, kwargs]}}
        return self._rpc(body)

    def _mcp(self, model: str, method: str, kwargs: Dict[str, Any]) -> Any:
        """The company's Odoo "MCP Server" module: POST /mcp, tools/call, a key scoped to read-only models."""
        args: Dict[str, Any] = {"model": model}
        if method == "search_read":
            args.update(domain=kwargs.get("domain") or [], fields=kwargs["fields"], limit=kwargs["limit"], order="id")
        if self._last is not None:
            wait = MCP_PAUSE - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        try:
            answer = self.send(f"{self.c.url}/mcp", {"Authorization": f"Bearer {self.c.key}",
                                                     "Accept": "application/json, text/event-stream"},
                               {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": MCP_TOOLS[method], "arguments": args}})
        finally:
            self._last = self._clock()
        if not isinstance(answer, dict):
            raise OdooError("Odoo's MCP answer is not JSON-RPC", "odoo.answer")
        if answer.get("error"):
            msg = str((answer["error"] or {}).get("message") or "error")[:200]
            raise OdooError(f"Odoo refused: {msg}", _refusal(msg))
        result = answer.get("result") or {}
        if result.get("isError"):
            msg = str(((result.get("content") or [{}])[0] or {}).get("text") or "MCP error")[:200]
            raise OdooError(f"Odoo refused: {msg}", _refusal(msg))
        data, key = result.get("structuredContent"), {"search_read": "records", "fields_get": "fields"}[method]
        if not isinstance(data, dict) or key not in data:
            raise OdooError("Odoo's MCP answer has no " + key, "odoo.answer")
        return data[key]

    def _rpc(self, body: Dict[str, Any]) -> Any:
        answer = self.send(f"{self.c.url}/jsonrpc", {}, body)
        if isinstance(answer, dict) and answer.get("error"):
            err = answer["error"]
            msg = str((err.get("data") or {}).get("message") or err.get("message") or "error")[:200]
            raise OdooError(f"Odoo refused: {msg}", "odoo.denied" if "access" in msg.lower() else "odoo.answer")
        return answer.get("result") if isinstance(answer, dict) else answer

    def _login(self) -> int:
        if self._uid is None:
            uid = self._rpc({"jsonrpc": "2.0", "method": "call", "id": 1,
                             "params": {"service": "common", "method": "authenticate",
                                        "args": [self.c.db, self.c.login, self.c.key, {}]}})
            if not uid:
                raise OdooError("Odoo did not accept the login and key", "odoo.denied")
            self._uid = int(uid)
        return self._uid

    def fields(self, model: str) -> set:
        if model in self.fields_cache:
            return set(self.fields_cache[model])
        got = self._call(model, "fields_get", {"attributes": ["type"]})
        if not isinstance(got, dict):
            raise OdooError(f"{model}: no field list", "odoo.answer")
        self.fields_cache[model], self.asked_fields = sorted(got), True
        return set(got)

    def read_all(self, model: str, wanted: Iterable[str], domain: List[Any]) -> List[Dict[str, Any]]:
        have = self.fields(model)
        names = [f for f in wanted if f in have]
        rows: List[Dict[str, Any]] = []
        if self.c.protocol == "mcp":                     # no offset there: walk by id, MCP_PAGE rows a call
            names = names if "id" in names else ["id", *names]
            # no context there: archived rows come only when the domain names `active` (Odoo then drops its own filter)
            archived = [["active", "in", [True, False]]] if "active" in have else []
            last = 0
            while True:
                page = self._call(model, "search_read", {"domain": [["id", ">", last]] + archived + list(domain),
                                                          "fields": names, "limit": MCP_PAGE})
                if not isinstance(page, list):
                    raise OdooError(f"{model}: unexpected answer", "odoo.answer")
                rows.extend(page)
                if len(page) < MCP_PAGE:
                    return rows
                last = max(int(r["id"]) for r in page)
        offset = 0
        while True:
            kw = {"domain": domain, "fields": names, "offset": offset, "limit": PAGE, "order": "id",
                  "context": {"active_test": False}}
            if self.c.protocol == "jsonrpc":
                kw = {"_args": [domain], "fields": names, "offset": offset, "limit": PAGE, "order": "id",
                      "context": {"active_test": False}}
            page = self._call(model, "search_read", kw)
            if not isinstance(page, list):
                raise OdooError(f"{model}: unexpected answer", "odoo.answer")
            rows.extend(page)
            if len(page) < PAGE:
                return rows
            offset += PAGE

    def snapshot(self) -> Dict[str, Any]:
        """Everything HR takes, archived rows included (`with_archived`: a full read, so a linked row missing from it was
        deleted in Odoo). hr.job, hr.work.location, hr.leave.type and hr.leave are optional: a key that may not read
        one gets it skipped (named in `skipped`), never a failed sync; any other error stops the whole read."""
        ids = list(self.c.company_ids)
        domain: List[Any] = [["company_id", "in", ids]] if ids else []
        shared: List[Any] = ["|", ["company_id", "=", False], ["company_id", "in", ids]] if ids else []
        snap: Dict[str, Any] = {"departments": self.read_all("hr.department", DEPARTMENT_FIELDS, domain),
                                "employees": self.read_all("hr.employee", EMPLOYEE_FIELDS, domain),
                                "branch_from": self.c.branch_from, "with_archived": True, "skipped": []}
        for key, model, wanted in OPTIONAL:
            try:
                snap[key] = self.read_all(model, wanted, domain if model == "hr.leave" else shared)
            except OdooError as exc:
                if exc.code != "odoo.denied":
                    raise
                snap["skipped"].append(model)
        return snap


# ------------------------------------------------------------------ the plan
EMPLOYEE_OWNS = ("firstName", "lastName", "email", "workPhone", "phone", "birthDate", "gender", "legalName", "jobTitle",
                 "department", "office", "managerId", "employeeNo")
GENDERS = {"male": Gender.MALE, "female": Gender.FEMALE}          # Odoo's "other" and empty: not set


def _m2o(value: Any) -> Tuple[Optional[str], str]:
    """Odoo's many2one: [id, "name"] | id | False | {"id":…, "display_name":…} → ("id" or None, name)."""
    if isinstance(value, (list, tuple)) and value:
        return str(value[0]), str(value[1]) if len(value) > 1 and value[1] else ""
    if isinstance(value, dict) and value.get("id"):
        return str(value["id"]), str(value.get("display_name") or value.get("name") or "")
    if isinstance(value, int) and not isinstance(value, bool) and value:
        return str(value), ""
    return None, ""


def _text(value: Any) -> str:
    return "" if value in (None, False) else str(value).strip()


def split_name(full: str) -> Tuple[str, str]:
    parts = full.split(None, 1)
    return (parts[0], parts[1]) if len(parts) == 2 else (full, "")


def _date(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def slug(name: str, taken: set) -> str:
    base = re.sub(r"[^a-z0-9_-]+", "-", name.lower().replace("'", "").replace("ʻ", "").replace("ʼ", "")).strip("-")[:36]
    base = base if re.match(r"^[a-z]", base) else f"d-{base}".rstrip("-")[:36] or "d"
    key, n = base, 1
    while key in taken:
        n += 1
        key = f"{base}-{n}"
    taken.add(key)
    return key


def _counts(*keys: str):
    return field(default_factory=lambda: dict.fromkeys(keys, 0))


@dataclass
class Plan:
    departments: Dict[str, int] = _counts("create", "update", "same", "archived", "parent")
    offices: Dict[str, int] = _counts("create", "update", "same", "archived")
    job_titles: Dict[str, int] = _counts("create", "update", "same", "archived")
    employees: Dict[str, int] = _counts("create", "update", "same", "link_by_name", "archived_skipped", "archived_in_hr",
                                        "gone")
    managers: Dict[str, int] = _counts("set", "outside")
    leave_types: Dict[str, int] = _counts("create", "update", "same", "archived")
    leaves: Dict[str, int] = _counts("create", "update", "same", "skipped", "archived")
    in_odoo: Dict[str, int] = _counts("departments", "employees", "active_employees", "with_manager")
    in_hr_before: Dict[str, int] = field(default_factory=dict)
    skipped: List[str] = field(default_factory=list)                # Odoo models the key may not read
    changes: List[Dict[str, Any]] = field(default_factory=list)     # names only with verbose (never on the wire by default)
    applied: bool = False
    backup: str = ""

    KINDS = ("departments", "offices", "job_titles", "employees", "leave_types", "leaves")

    def as_dict(self, verbose: bool = False) -> Dict[str, Any]:
        out = {k: getattr(self, k) for k in ("departments", "offices", "job_titles", "employees", "managers", "leave_types",
                                             "leaves", "in_odoo", "in_hr_before", "skipped", "applied", "backup")}
        if verbose:
            out["changes"] = self.changes
        return out

    def summary(self) -> Dict[str, Any]:
        """What the page shows after a sync: how many rows were made, changed, left as they were, marked archived."""
        created = sum(getattr(self, k)["create"] for k in self.KINDS)
        updated = (sum(getattr(self, k)["update"] for k in self.KINDS) + self.departments["parent"] + self.managers["set"]
                   + self.employees["link_by_name"])
        archived = (sum(getattr(self, k).get("archived", 0) for k in self.KINDS) + self.employees["archived_in_hr"]
                    + self.employees["gone"])
        return {"created": created, "updated": updated, "unchanged": sum(getattr(self, k)["same"] for k in self.KINDS),
                "archived": archived, "employees": self.in_odoo.get("active_employees", 0),
                "departments": self.in_odoo.get("departments", 0),
                "by_kind": {k: dict(getattr(self, k)) for k in self.KINDS}, "skipped": list(self.skipped)}

    def changed(self) -> bool:
        """Whether writing it would change an HR row (refs' own bookkeeping aside): decides the day's backup."""
        s = self.summary()
        return bool(s["created"] or s["updated"])


def _hr_counts() -> Dict[str, int]:
    return {"employees": EmployeeProfile.objects.count(), "departments": Department.objects.count(),
            "offices": Office.objects.count(), "linked": ExternalRef.objects.filter(source=SOURCE, model="hr.employee").count()}


def _refs(model: str) -> Dict[str, ExternalRef]:
    return {r.external_id: r for r in ExternalRef.objects.filter(source=SOURCE, model=model)}


def _linked(*models: str) -> set:
    return set(ExternalRef.objects.filter(source=SOURCE, model__in=models).values_list("object_id", flat=True))


class _Importer:
    """One pass over the snapshot. `write` False: only counts (no row is touched); True: the same decisions, written."""

    def __init__(self, snap: Dict[str, Any], write: bool):
        self.snap, self.write, self.plan = snap, write, Plan()
        self.dept_of: Dict[str, Optional[Department]] = {}       # odoo department id → HR row (unsaved in a dry run's new)
        self.prof_of: Dict[str, Optional[EmployeeProfile]] = {}
        self.job_of: Dict[str, JobTitle] = {}
        self.loc_of: Dict[str, Office] = {}
        self.type_of: Dict[str, Any] = {}
        self.taken_keys = set(Department.objects.values_list("key", flat=True))
        self.new_offices: set = set()
        self.new_titles: set = set()
        self.linked_once: set = set()
        self.pay_touched = False
        rows = snap.get("employees") or []
        self.active_oids = {str(r.get("id")) for r in rows if r.get("active") is not False}
        self.active_depts = {str(r.get("id")) for r in snap.get("departments") or [] if r.get("active") is not False}
        self.full = bool(snap.get("with_archived"))       # a full read: a linked row missing from it is gone from Odoo

    # helpers -----------------------------------------------------------------
    def _link(self, model: str, ext: Optional[str], obj: Any, data: Dict[str, Any]) -> None:
        """The ref of an HR row to its Odoo row (written only for real rows; an HR row stands for one Odoo row a model)."""
        if not self.write or ext is None or obj is None or getattr(obj, "id", None) is None:
            return
        if ExternalRef.objects.filter(source=SOURCE, model=model, object_id=obj.id).exclude(external_id=ext).exists():
            return
        ExternalRef.objects.update_or_create(source=SOURCE, model=model, external_id=str(ext),
                                             defaults={"object_id": obj.id, "data": data})

    def _gone(self, model: str, seen: set, counter: Dict[str, int], key: str = "archived") -> None:
        """Linked rows a full read no longer has: deleted in Odoo — marked, never removed here."""
        if not self.full:
            return
        for ext, ref in _refs(model).items():
            if ext in seen or (ref.data or {}).get("gone"):
                continue
            counter[key] += 1
            if self.write:
                ref.data = {**(ref.data or {}), "archived": True, "gone": True, "owned": []}
                ref.save(update_fields=["data", "synced_at"])

    def _change(self, what: str, do: str, name: str, **more: Any) -> None:
        self.plan.changes.append({"what": what, "do": do, "name": name, **more})

    # departments -----------------------------------------------------------
    def departments(self) -> None:
        refs = _refs("hr.department")
        linked = {r.object_id for r in refs.values()}
        by_name: Dict[str, Department] = {}
        for d in Department.objects.all():
            if d.id not in linked:
                by_name.setdefault(d.name.strip().lower(), d)
        rows = self.snap.get("departments") or []
        self.plan.in_odoo["departments"] = len(rows)
        seen = set()
        for row in rows:
            oid, name = str(row.get("id")), _text(row.get("name")) or _text(row.get("complete_name"))
            seen.add(oid)
            if not name:
                continue
            ref = refs.get(oid)
            dept = Department.objects.filter(id=ref.object_id).first() if ref else None
            if dept is None:
                dept = by_name.pop(name.lower(), None)
            parent_id, _ = _m2o(row.get("parent_id"))
            company_id, company = _m2o(row.get("company_id"))
            head_id, _ = _m2o(row.get("manager_id"))
            if row.get("active") is False:                   # archived in Odoo: never made; one we have is only marked
                if dept is not None:
                    self.plan.departments["archived"] += 1
                    self._link("hr.department", oid, dept, {"archived": True, "owned": [], "company": company_id})
                continue
            owned = ["name"] + (["parentId"] if parent_id in self.active_depts else []) + \
                    (["headId"] if head_id in self.active_oids else [])
            if dept is None:
                self.plan.departments["create"] += 1
                self._change("department", "create", name)
                dept = (Department.objects.create(key=slug(name, self.taken_keys), name=name) if self.write
                        else Department(name=name, key=""))              # a dry run: a stand-in, never saved
            elif dept.name != name:
                self.plan.departments["update"] += 1
                self._change("department", "rename", name, **{"from": dept.name})
                if self.write:
                    dept.name = name
                    dept.save(update_fields=["name", "updated_at"])
            else:
                self.plan.departments["same"] += 1
            self.dept_of[oid] = dept
            self._link("hr.department", oid, dept, {"parent": parent_id, "company": company_id, "company_name": company,
                                                    "owned": owned})
        for row in rows:                                      # the tree: each department under its Odoo parent
            dept = self.dept_of.get(str(row.get("id")))
            parent_oid, _ = _m2o(row.get("parent_id"))
            parent = self.dept_of.get(parent_oid) if parent_oid else None
            if dept is None or parent is None or dept is parent:
                continue
            if dept.id is not None and parent.id is not None and dept.parent_id == parent.id:
                continue
            if dept.id is not None and parent.id is not None and self._under(parent, dept):
                continue                                      # a hand-made branch would loop: left as it is
            self.plan.departments["parent"] += 1
            if self.write:
                dept.parent = parent
                dept.save(update_fields=["parent", "updated_at"])
        self._gone("hr.department", seen, self.plan.departments)

    @staticmethod
    def _under(row: Department, top: Department) -> bool:
        """Whether `row` is `top` or below it (walking up the saved parents)."""
        seen, step = set(), row.id
        while step is not None and step not in seen:
            if step == top.id:
                return True
            seen.add(step)
            step = Department.objects.filter(id=step).values_list("parent_id", flat=True).first()
        return False

    # job titles (hr.job) ---------------------------------------------------------
    def jobs(self) -> None:
        rows = self.snap.get("jobs")
        if rows is None:
            return
        refs = _refs("hr.job")
        linked = _linked("hr.job", "hr.employee.job_title")
        by_name = {t.name.strip().lower(): t for t in JobTitle.objects.all() if t.id not in linked}
        self.plan.in_odoo["jobs"] = len(rows)
        seen = set()
        for row in rows:
            oid, name = str(row.get("id")), _text(row.get("name"))
            seen.add(oid)
            if not name:
                continue
            ref = refs.get(oid)
            title = JobTitle.objects.filter(id=ref.object_id).first() if ref else None
            if title is None:
                title = by_name.pop(name.lower(), None)
            if row.get("active") is False:
                if title is not None:
                    self.plan.job_titles["archived"] += 1
                    self._link("hr.job", oid, title, {"archived": True, "owned": []})
                continue
            if title is None:
                same = JobTitle.objects.filter(name=name).first()     # two Odoo jobs of one name: one HR title
                if same is not None or name in self.new_titles:
                    if same is not None:
                        self.job_of[oid] = same
                    continue
            dept_oid, _ = _m2o(row.get("department_id"))
            dept = self.dept_of.get(dept_oid) if dept_oid else None
            owned = ["title"] + (["departmentId"] if dept is not None else [])
            if title is None:
                self.plan.job_titles["create"] += 1
                self.new_titles.add(name)
                self._change("job_title", "create", name)
                title = (JobTitle.objects.create(name=name, department=dept if dept is not None and dept.id else None)
                         if self.write else JobTitle(name=name))
            else:
                diff: Dict[str, Any] = {}
                if title.name != name and not JobTitle.objects.filter(name=name).exclude(id=title.id).exists():
                    diff["name"] = name
                if dept is not None and (dept.id is None or title.department_id != dept.id):
                    diff["department"] = dept
                self.plan.job_titles["update" if diff else "same"] += 1
                if diff:
                    self._change("job_title", "update", name, fields=sorted(diff))
                    if self.write:
                        for k, v in diff.items():
                            setattr(title, k, v)
                        title.save(update_fields=list(diff))
            self.job_of[oid] = title
            self._link("hr.job", oid, title, {"owned": owned})
        self._gone("hr.job", seen, self.plan.job_titles)

    # offices (hr.work.location) ----------------------------------------------------
    def locations(self) -> None:
        rows = self.snap.get("locations")
        if rows is None:
            return
        refs = _refs("hr.work.location")
        linked = _linked("hr.work.location", "res.company")
        by_name = {o.name.strip().lower(): o for o in Office.objects.all() if o.id not in linked}
        self.plan.in_odoo["locations"] = len(rows)
        seen = set()
        for row in rows:
            oid, name = str(row.get("id")), _text(row.get("name"))
            seen.add(oid)
            if not name:
                continue
            ref = refs.get(oid)
            office = Office.objects.filter(id=ref.object_id).first() if ref else None
            if office is None:
                office = by_name.pop(name.lower(), None)
            if row.get("active") is False:
                if office is not None:
                    self.plan.offices["archived"] += 1
                    self._link("hr.work.location", oid, office, {"archived": True, "owned": []})
                continue
            if office is None:
                same = Office.objects.filter(name=name).first()
                if same is not None or name in self.new_offices:
                    if same is not None:
                        self.loc_of[oid] = same
                    continue
                self.plan.offices["create"] += 1
                self.new_offices.add(name)
                self._change("office", "create", name)
                office = Office.objects.create(name=name) if self.write else Office(name=name)
            elif office.name != name and not Office.objects.filter(name=name).exclude(id=office.id).exists():
                self.plan.offices["update"] += 1
                self._change("office", "rename", name, **{"from": office.name})
                if self.write:
                    office.name = name
                    office.save(update_fields=["name", "updated_at"])
            else:
                self.plan.offices["same"] += 1
            self.new_offices.add(office.name)
            self.loc_of[oid] = office
            self._link("hr.work.location", oid, office, {"owned": ["name"]})
        self._gone("hr.work.location", seen, self.plan.offices)

    def office(self, row: Dict[str, Any]) -> Optional[Office]:
        loc_id, loc = _m2o(row.get("work_location_id"))
        company_id, company = _m2o(row.get("company_id"))
        by_location = self.snap.get("branch_from", "work_location") == "work_location" and bool(loc)
        if by_location and loc_id in self.loc_of:
            return self.loc_of[loc_id]
        name = (loc if by_location else company).strip()
        if not name:
            return None
        found = Office.objects.filter(name=name).first()
        if found is None and name not in self.new_offices:
            self.new_offices.add(name)
            self.plan.offices["create"] += 1
        elif found is not None and name not in self.new_offices:
            self.new_offices.add(name)
            self.plan.offices["same"] += 1
        if found is None:
            found = Office.objects.create(name=name) if self.write else Office(name=name)
        model, ext = ("hr.work.location", loc_id) if by_location else ("res.company", company_id)
        if (model, ext) not in self.linked_once:
            self.linked_once.add((model, ext))
            if not _linked_any(found, ("hr.work.location", "res.company")):
                self._link(model, ext, found, {"owned": ["name"]})
        return found

    def title(self, row: Dict[str, Any], dept: Optional[Department]) -> Optional[JobTitle]:
        job_id, job_name = _m2o(row.get("job_id"))
        text = _text(row.get("job_title"))
        job = self.job_of.get(job_id) if job_id else None
        if job is not None and (not text or text == job.name):
            return job
        name = text or job_name
        if not name:
            return None
        found = JobTitle.objects.filter(name=name).first()
        if name not in self.new_titles:
            self.new_titles.add(name)
            self.plan.job_titles["create" if found is None else "same"] += 1
        if found is None:
            found = (JobTitle.objects.create(name=name, department=dept if dept is not None and dept.id else None)
                     if self.write else JobTitle(name=name))
        if ("title", name) not in self.linked_once:
            self.linked_once.add(("title", name))
            if not _linked_any(found, ("hr.job", "hr.employee.job_title")):
                if job_id and self.snap.get("jobs") is None and name == job_name:
                    self._link("hr.job", job_id, found, {"owned": ["title"]})
                else:            # the person's own title text in Odoo (no hr.job of that name): from Odoo all the same
                    self._link("hr.employee.job_title", name.lower()[:200], found, {"owned": ["title"]})
        return found

    # employees ---------------------------------------------------------------
    def employees(self) -> None:
        refs = _refs("hr.employee")
        linked_ids = {r.object_id for r in refs.values()}
        unlinked_by_name: Dict[str, List[EmployeeProfile]] = {}
        for p in EmployeeProfile.objects.exclude(id__in=linked_ids):
            unlinked_by_name.setdefault(p.full_name.strip().lower(), []).append(p)
        rows = self.snap.get("employees") or []
        self.plan.in_odoo["employees"] = len(rows)
        self.plan.in_odoo["active_employees"] = len(self.active_oids)
        self.plan.in_odoo["with_manager"] = sum(1 for r in rows if r.get("active") is not False and _m2o(r.get("parent_id"))[0])
        from hrapp.apps.hr.employees.services import TINTS, handle_of, next_employee_no
        seen = set()
        for row in rows:
            oid, full = str(row.get("id")), re.sub(r"\s+", " ", _text(row.get("name")))
            seen.add(oid)
            if not full:
                continue
            ref = refs.get(oid)
            prof = EmployeeProfile.objects.filter(id=ref.object_id).first() if ref else None
            linked_now = False
            if prof is None:
                same = unlinked_by_name.get(full.lower()) or []
                if len(same) == 1:
                    prof, linked_now = same.pop(0), True
            company_id, company = _m2o(row.get("company_id"))
            if row.get("active") is False:
                if prof is None:
                    self.plan.employees["archived_skipped"] += 1
                else:
                    self.plan.employees["archived_in_hr"] += 1
                    self.prof_of[oid] = prof
                    # kept as it is and marked: nothing of it is Odoo's to keep up any more — a person decides
                    self._link("hr.employee", oid, prof, {"archived": True, "owned": [], "company": company_id,
                                                          "company_name": company})
                continue
            dept_oid, _ = _m2o(row.get("department_id"))
            dept = self.dept_of.get(dept_oid) if dept_oid else None
            office = self.office(row)
            title = self.title(row, dept)
            first, last = split_name(full)
            email = _text(row.get("work_email"))
            work_phone = _text(row.get("work_phone"))
            mobile = _text(row.get("mobile_phone"))
            birthday = _date(row.get("birthday"))
            gender = GENDERS.get(_text(row.get("sex")).lower())
            legal = re.sub(r"\s+", " ", _text(row.get("legal_name")))
            badge = _text(row.get("registration_number")) or _text(row.get("barcode"))
            hired = _date(row.get("first_contract_date")) or _date(row.get("contract_date_start"))
            boss_oid, _ = _m2o(row.get("parent_id"))
            owned = ["firstName", "lastName"]
            for key, value in (("email", email), ("workPhone", work_phone), ("phone", mobile), ("birthDate", birthday),
                               ("gender", gender), ("legalName", legal), ("jobTitle", title), ("department", dept),
                               ("office", office), ("managerId", boss_oid in self.active_oids and boss_oid != oid),
                               ("employeeNo", badge)):
                if value:
                    owned.append(key)
            data = {"company": company_id, "company_name": company, "manager": boss_oid, "owned": owned}
            if prof is None:
                self.plan.employees["create"] += 1
                self._change("employee", "create", full, department=dept.name if dept else "", job=title.name if title else "")
                if self.write:
                    self.pay_touched = True
                    reg = Employee.objects.create(full_name=full[:200], position=(title.name if title else "")[:100],
                                                  department=dept.key if dept else None, start_date=hired, status="active")
                    prof = EmployeeProfile.objects.create(employee=reg, first_name=first, last_name=last, work_email=email,
                                                          work_phone=work_phone, handle=handle_of(full), job_title=title,
                                                          department=dept, office=office, status=EmployeeStatus.ACTIVE,
                                                          hired_at=hired)
                    free = badge and not EmployeeCard.objects.filter(employee_no=badge).exists()
                    EmployeeCard.objects.create(profile=prof, employee_no=badge if free else next_employee_no(),
                                                avatar_tint=TINTS[EmployeeCard.objects.count() % len(TINTS)])
                    PersonalInfo.objects.create(profile=prof, legal_name=legal or full, phone=mobile, birth_date=birthday,
                                                gender=gender)
                    EmployeeAddress.objects.create(profile=prof)
            else:
                if linked_now:
                    self.plan.employees["link_by_name"] += 1
                diff = self._diff(prof, first, last, email, work_phone, title, dept, office, hired)
                personal = self._personal_diff(prof, mobile, birthday, gender, legal)
                card = self._card_diff(prof, badge)
                if diff or personal or card:
                    self.plan.employees["update"] += 1
                    self._change("employee", "update", full, fields=sorted([*diff, *personal, *card]))
                    if self.write:
                        if diff:
                            for k, v in diff.items():
                                setattr(prof, k, v)
                            prof.save(update_fields=[*diff, "updated_at"])
                            self._registry(prof)
                            self.pay_touched = self.pay_touched or "hired_at" in diff
                        if personal:
                            info, _ = PersonalInfo.objects.get_or_create(profile=prof)
                            for k, v in personal.items():
                                setattr(info, k, v)
                            info.save()
                        if card:
                            EmployeeCard.objects.update_or_create(profile=prof, defaults=card)
                else:
                    self.plan.employees["same"] += 1
            self.prof_of[oid] = prof
            self._link("hr.employee", oid, prof, data)
        self._gone("hr.employee", seen, self.plan.employees, "gone")

    @staticmethod
    def _diff(prof: EmployeeProfile, first: str, last: str, email: str, work_phone: str, title: Optional[JobTitle],
              dept: Optional[Department], office: Optional[Office], hired: Optional[date]) -> Dict[str, Any]:
        """Odoo's values that differ from HR's — an empty one in Odoo never erases HR's (02.12)."""
        want: Dict[str, Any] = {"first_name": first, "last_name": last}
        if email:
            want["work_email"] = email
        if work_phone:
            want["work_phone"] = work_phone
        if title is not None:
            want["job_title"] = title
        if dept is not None:
            want["department"] = dept
        if office is not None:
            want["office"] = office
        if hired is not None and prof.hired_at is None:      # the hire date stays HR's: only an empty one is filled
            want["hired_at"] = hired
        out = {}
        for k, v in want.items():
            if k in ("job_title", "department", "office"):
                cur = getattr(prof, k + "_id")
                # a dry run's new row is not made yet (no id): it differs from whatever is there
                if v.id is None or v.id != cur:
                    out[k] = v
            elif getattr(prof, k) != v:
                out[k] = v
        return out

    @staticmethod
    def _personal_diff(prof: EmployeeProfile, phone: str, birth: Optional[date], gender: Optional[str], legal: str) -> Dict[str, Any]:
        want = {k: v for k, v in (("phone", phone), ("birth_date", birth), ("gender", gender), ("legal_name", legal)) if v}
        if not want:
            return {}
        info = PersonalInfo.objects.filter(profile=prof).first()
        return {k: v for k, v in want.items() if info is None or getattr(info, k) != v}

    @staticmethod
    def _card_diff(prof: EmployeeProfile, badge: str) -> Dict[str, Any]:
        if not badge:
            return {}
        card = EmployeeCard.objects.filter(profile=prof).first()
        if card is not None and card.employee_no == badge:
            return {}
        if EmployeeCard.objects.filter(employee_no=badge).exclude(profile=prof).exists():
            return {}                                         # somebody else's number here: left as it is
        return {"employee_no": badge}

    @staticmethod
    def _registry(prof: EmployeeProfile) -> None:
        reg = prof.employee
        reg.full_name = prof.full_name[:200]
        reg.position = (prof.job_title.name if prof.job_title else "")[:100]
        reg.department = prof.department.key if prof.department else None
        reg.start_date = prof.hired_at
        reg.save(update_fields=["full_name", "position", "department", "start_date"])

    # managers and heads ----------------------------------------------------
    def managers(self) -> None:
        for row in self.snap.get("employees") or []:
            if row.get("active") is False:
                continue
            oid = str(row.get("id"))
            boss_oid, _ = _m2o(row.get("parent_id"))
            if not boss_oid or boss_oid == oid:
                continue
            prof, boss = self.prof_of.get(oid), self.prof_of.get(boss_oid)
            if boss_oid not in self.prof_of or boss_oid not in self.active_oids:
                self.plan.managers["outside"] += 1           # the manager is archived or in another company
                continue
            if prof is None or boss is None or prof.manager_id != boss.id:
                if prof is not None and boss is not None and boss.id is not None and prof.id is not None \
                        and self._reports_to(boss, prof):
                    continue                                  # a hand-made chain would loop: left as it is
                self.plan.managers["set"] += 1
                if self.write and prof is not None and boss is not None and prof.id != boss.id:
                    prof.manager = boss
                    prof.save(update_fields=["manager", "updated_at"])
        for row in self.snap.get("departments") or []:
            dept = self.dept_of.get(str(row.get("id")))
            head_oid, _ = _m2o(row.get("manager_id"))
            head = self.prof_of.get(head_oid) if head_oid in self.active_oids else None
            if self.write and dept is not None and dept.id and head is not None and dept.head_id != head.id:
                dept.head = head
                dept.save(update_fields=["head", "updated_at"])

    @staticmethod
    def _reports_to(person: EmployeeProfile, top: EmployeeProfile) -> bool:
        seen, step = set(), person.manager_id
        while step is not None and step not in seen:
            if step == top.id:
                return True
            seen.add(step)
            step = EmployeeProfile.objects.filter(id=step).values_list("manager_id", flat=True).first()
        return False

    # leave types and leaves ----------------------------------------------------
    def leave_types(self) -> None:
        rows = self.snap.get("leave_types")
        if rows is None:
            return
        from hrapp.apps.hr.time_off.models import LeaveType, LeaveUnit
        refs = _refs("hr.leave.type")
        linked = _linked("hr.leave.type")
        by_name = {t.name.strip().lower(): t for t in LeaveType.objects.filter(deleted_at__isnull=True) if t.id not in linked}
        self.plan.in_odoo["leave_types"] = len(rows)
        seen = set()
        for row in rows:
            oid, name = str(row.get("id")), _text(row.get("name"))[:60]
            seen.add(oid)
            if not name:
                continue
            ref = refs.get(oid)
            lt = LeaveType.objects.filter(id=ref.object_id).first() if ref else None
            if lt is None:
                lt = by_name.pop(name.lower(), None)
            if row.get("active") is False:
                if lt is not None:
                    self.plan.leave_types["archived"] += 1
                    self._link("hr.leave.type", oid, lt, {"archived": True, "owned": []})
                continue
            want = {"name": name, "paid": not bool(row.get("unpaid")),
                    "unit": LeaveUnit.HOURS if _text(row.get("request_unit")) == "hour" else LeaveUnit.DAYS}
            if lt is None:
                taken = LeaveType.objects.filter(name__iexact=name, deleted_at__isnull=True).first()
                if taken is not None:                          # one HR type stands for one Odoo type: the other is it too
                    self.type_of[oid] = taken
                    continue
                self.plan.leave_types["create"] += 1
                self._change("leave_type", "create", name)
                lt = (LeaveType.objects.create(sort_order=LeaveType.objects.count(), **want) if self.write
                      else LeaveType(**want))
            else:
                diff = {k: v for k, v in want.items() if getattr(lt, k) != v}
                if "name" in diff and LeaveType.objects.filter(name__iexact=name, deleted_at__isnull=True).exclude(id=lt.id).exists():
                    diff.pop("name")
                self.plan.leave_types["update" if diff else "same"] += 1
                if diff:
                    self._change("leave_type", "update", name, fields=sorted(diff))
                    if self.write:
                        for k, v in diff.items():
                            setattr(lt, k, v)
                        lt.save()
            self.type_of[oid] = lt
            self._link("hr.leave.type", oid, lt, {"owned": ["name", "paid", "unit"]})
        self._gone("hr.leave.type", seen, self.plan.leave_types)

    LEAVE_STATES = {"draft": "PENDING", "confirm": "PENDING", "validate1": "PENDING", "validate": "APPROVED",
                    "refuse": "REJECTED", "cancel": "CANCELLED"}

    def leaves(self) -> None:
        """hr.leave as HR's requests, read-only here (their whole is Odoo's): made, their dates and status kept up;
        an approved one takes its days off the balance once, one no longer approved gives them back once."""
        rows = self.snap.get("leaves")
        if rows is None:
            return
        from decimal import Decimal, InvalidOperation
        from hrapp.apps.hr.time_off.models import LeaveRequest
        refs = _refs("hr.leave")
        self.plan.in_odoo["leaves"] = len(rows)
        seen = set()
        for row in rows:
            oid = str(row.get("id"))
            seen.add(oid)
            emp_oid, _ = _m2o(row.get("employee_id"))
            type_oid, _ = _m2o(row.get("holiday_status_id"))
            start = _date(row.get("request_date_from")) or _date(row.get("date_from"))
            end = _date(row.get("request_date_to")) or _date(row.get("date_to"))
            if emp_oid not in self.prof_of or type_oid not in self.type_of or not start or not end or end < start:
                self.plan.leaves["skipped"] += 1               # a person or a type HR does not have, or no dates
                continue
            prof, lt = self.prof_of[emp_oid], self.type_of[type_oid]
            try:
                days = Decimal(str(row.get("number_of_days") or 0)).quantize(Decimal("0.01"))
            except InvalidOperation:
                days = Decimal(0)
            if days <= 0:
                days = Decimal((end - start).days + 1)
            status = self.LEAVE_STATES.get(_text(row.get("state")), "PENDING")
            ref = refs.get(oid)
            req = LeaveRequest.objects.filter(id=ref.object_id).first() if ref else None
            data = {"owned": ["*"], "state": _text(row.get("state"))}
            if req is None:
                self.plan.leaves["create"] += 1
                if self.write and prof is not None and prof.id and lt is not None and lt.id:
                    req = LeaveRequest.objects.create(employee=prof, leave_type=lt, date_from=start, date_to=end,
                                                      total_days=days, status="PENDING")
                    self._leave_status(req, status)
                    self._link("hr.leave", oid, req, data)
                continue
            want = {"date_from": start, "date_to": end, "total_days": days, "leave_type_id": lt.id}
            diff = {k: v for k, v in want.items() if getattr(req, k) != v}
            moved = bool(diff) or req.status != status
            self.plan.leaves["update" if moved else "same"] += 1
            if self.write and moved:
                before = (req.leave_type, req.date_from.year)
                for k, v in diff.items():
                    setattr(req, k, v)
                if diff:
                    req.save()
                self._leave_status(req, status)
                if before != (req.leave_type, req.date_from.year):
                    from hrapp.apps.hr.time_off.services import recompute_balance
                    recompute_balance(req.employee, *before)
            self._link("hr.leave", oid, req, data)
        self._gone("hr.leave", seen, self.plan.leaves)

    @staticmethod
    def _leave_status(req: Any, to: str) -> None:
        from django.utils import timezone
        from hrapp.apps.hr.time_off.models import BalanceEvent, BalanceEventType, LeaveRequestEvent
        from hrapp.apps.hr.time_off.services import post_event, recompute_balance
        was = req.status
        if was != to:
            req.status, req.decision_comment = to, "Odoo"
            req.decided_at = timezone.now() if to != "PENDING" else None
            req.save(update_fields=["status", "decision_comment", "decided_at", "updated_at"])
            LeaveRequestEvent.objects.create(request=req, from_status=was, to_status=to, comment="Odoo")
        took = BalanceEvent.objects.filter(request=req, event=BalanceEventType.TAKE_TIME_OFF).exists()
        back = BalanceEvent.objects.filter(request=req, event=BalanceEventType.ADJUSTMENT).exists()
        if to == "APPROVED" and not took:
            post_event(req.employee, req.leave_type, BalanceEventType.TAKE_TIME_OFF, -req.total_days, req.date_from,
                       request=req, note="Odoo")
        elif to != "APPROVED" and took and not back:
            post_event(req.employee, req.leave_type, BalanceEventType.ADJUSTMENT, req.total_days, req.date_from,
                       request=req, note="Odoo")
        else:
            recompute_balance(req.employee, req.leave_type, req.date_from.year)

    def run(self) -> Plan:
        self.plan.in_hr_before = _hr_counts()
        if self.full and not self.snap.get("employees") and ExternalRef.objects.filter(source=SOURCE, model="hr.employee").exists():
            # an empty answer would mark everybody gone: an Odoo that says "nobody works here" is not believed
            raise OdooError("Odoo returned no employees while HR has people linked to it: nothing changed", "odoo.answer")
        self.departments()
        self.jobs()
        self.locations()
        self.employees()
        self.managers()
        self.leave_types()
        self.leaves()
        self.plan.skipped = list(self.snap.get("skipped") or [])
        return self.plan


def _linked_any(obj: Any, models: Tuple[str, ...]) -> bool:
    return obj is not None and getattr(obj, "id", None) is not None and \
        ExternalRef.objects.filter(source=SOURCE, model__in=models, object_id=obj.id).exists()


def plan(snap: Dict[str, Any]) -> Plan:
    """What an import would do — nothing is written (every read; a transaction rolled back is not even needed)."""
    return _Importer(snap, write=False).run()


def apply(snap: Dict[str, Any], backup: Optional[Callable[[], str]] = None) -> Plan:
    """The import written: `backup()` first (its file name is kept in the answer); any error undoes everything."""
    where = backup() if backup is not None else ""
    with transaction.atomic():
        importer = _Importer(snap, write=True)
        result = importer.run()
        if importer.pay_touched:
            from hrapp.apps.hr.payroll.services import employee_changed
            employee_changed(None)
    result.applied, result.backup = True, where
    return result


def snapshot_from_file(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("employees"), list):
        raise OdooError(f"{path}: expected {{\"departments\": [...], \"employees\": [...]}}", "odoo.answer")
    data.setdefault("departments", [])
    return data


def company_backup() -> str:
    """A backup of the company's HR database and folder (hrapp/backup.py) — the file's name."""
    from pathlib import Path
    from hrapp.backup import make
    folder = os.environ.get("COMPANY_DIR")
    if not folder:
        raise OdooError("COMPANY_DIR is not set: no backup, no import", "odoo.not_configured")
    return Path(make(Path(folder))).name


# ------------------------------------------------------------------ the regular synchronisation
STALE = 15 * 60                  # seconds: a "running" mark older than this is a crashed run, not a running one
FIELDS_TTL = 24 * 3600           # Odoo's field lists are asked once a day (the key's 1000 calls a day: ~7 an hour)
HISTORY = 20


def _now():
    from django.utils import timezone
    return timezone.now()


def _company_day() -> date:
    from hrapp.runtime.clock import company_today
    return date.fromisoformat(company_today())


def status() -> Dict[str, Any]:
    """The page's line: connected or not, running, when the last sync was and what it did or why it failed."""
    st = OdooSync.objects.filter(key="odoo").first()
    now = _now()
    out: Dict[str, Any] = {"configured": OdooConfig.configured(), "running": False, "lastAt": None, "lastOk": None,
                           "lastTrigger": "", "lastOkAt": None, "result": {}, "error": "", "errorCode": "", "history": []}
    if st is None:
        return out
    out.update(running=bool(st.running_since and (now - st.running_since).total_seconds() < STALE),
               lastAt=st.last_at.isoformat() if st.last_at else None, lastOk=st.last_ok, lastTrigger=st.last_trigger,
               lastOkAt=st.last_ok_at.isoformat() if st.last_ok_at else None, result=st.last_result or {},
               error=st.last_error if st.last_ok is False else "", errorCode=st.last_error_code if st.last_ok is False else "",
               history=(st.history or [])[:5])
    return out


_COMPANY_BACKUP = object()


def sync(trigger: str = "cli", transport: Optional[Transport] = None, backup: Any = _COMPANY_BACKUP,
         sleep: Optional[Callable[[float], None]] = None) -> Dict[str, Any]:
    """Read Odoo, write HR — what the hourly timer and the page's button run. One at a time (a second answers
    odoo.busy). A backup first only when the read would change an HR row and none was made by a sync this company day
    (the nightly pg_dump is the rest). Every outcome is kept (status()): an Odoo error changes nothing in HR and is
    shown, never raised past the caller as anything but OdooError."""
    OdooConfig.from_env()                                  # not connected: said at once, nothing recorded
    if backup is _COMPANY_BACKUP:                          # looked up now (a stand or a test puts its own in)
        backup = company_backup
    now = _now()
    with transaction.atomic():
        st = OdooSync.objects.select_for_update().filter(key="odoo").first()
        if st is None:
            st, _ = OdooSync.objects.get_or_create(key="odoo")
            st = OdooSync.objects.select_for_update().get(id=st.id)
        if st.running_since and (now - st.running_since).total_seconds() < STALE:
            raise OdooError("a sync is already running", "odoo.busy")
        st.running_since = now
        st.save(update_fields=["running_since", "updated_at"])
    entry: Dict[str, Any] = {"at": now.isoformat(), "trigger": trigger}
    try:
        fresh = st.fields_cached_at is not None and (now - st.fields_cached_at).total_seconds() < FIELDS_TTL
        reader = OdooReader(OdooConfig.from_env(), transport or _http, sleep, fields_cache=st.fields_cache if fresh else {})
        try:
            snap = reader.snapshot()
        finally:
            entry["calls"] = reader.calls
        made = ""
        if backup is not None and plan(snap).changed() and st.backup_day != _company_day():
            try:
                made = backup()
            except OdooError:
                raise
            except Exception as exc:  # noqa: BLE001 — the reason is kept and shown; nothing is written without it
                raise OdooError(f"zaxira olinmadi, hech narsa yozilmadi / бэкап не снят, ничего не записано: {exc}",
                                "odoo.backup") from None
            st.backup_day, st.backup_name = _company_day(), made
        result = apply(snap)
        summary = {**result.summary(), "backup": made, "calls": reader.calls}
        st.last_ok, st.last_result, st.last_ok_at, st.last_error, st.last_error_code = True, summary, _now(), "", ""
        if reader.asked_fields:
            st.fields_cache, st.fields_cached_at = reader.fields_cache, now
        entry.update(ok=True, created=summary["created"], updated=summary["updated"], archived=summary["archived"])
        return {"ok": True, **summary}
    except OdooError as exc:
        st.last_ok, st.last_error, st.last_error_code = False, str(exc)[:500], exc.code
        entry.update(ok=False, code=exc.code, error=str(exc)[:200])
        raise
    except Exception as exc:  # noqa: BLE001 — kept for the page; HR's data is untouched (apply is one transaction)
        st.last_ok, st.last_error, st.last_error_code = False, f"{exc.__class__.__name__}: {exc}"[:500], "odoo.internal"
        entry.update(ok=False, code="odoo.internal", error=exc.__class__.__name__)
        raise OdooError(f"sync failed: {exc.__class__.__name__}", "odoo.internal") from exc
    finally:
        st.running_since, st.last_at, st.last_trigger = None, _now(), trigger
        st.history = [entry, *(st.history or [])][:HISTORY]
        st.save()
