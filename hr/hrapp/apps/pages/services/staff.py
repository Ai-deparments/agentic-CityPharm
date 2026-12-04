"""The Staff page (docs/staff.md): the company's own staff list — who works here, at which branch and in which
department, with exactly one Telegram account each — and its branches.

The people are rows of the `employees` table (hrapp/apps/staff: models, managers); the branches are company.yaml
`branches:` (hrapp/branches.py, under the company.yaml lock), with the older `company.locations` shown as branches
without a position. HR adds and changes people here, marks them as left (nothing is deleted), imports them from an
Excel or CSV file (hrapp/sheets.py reads it and guesses the columns; a person confirms them), and invites each to
bind their Telegram account: a one-time link to the employees' bot — the onboarding bot when the company has one,
else the main bot (groups.employees_front; the owner, 2026-11-21) — (`/start emp_<token>`, runtime/api.py
CompanyAPI.register_employee), valid 7 days, shown once — only its SHA-256 is kept. Binding gives no access to the
agents by itself (except the onboarding agent in the employees' bot: CompanyAPI.person_on): what a person may do comes from the roles they hold (company.yaml `roles:`, the Roles page), given
here (employees.roles, audited `staff.roles`) or on the Bot users page (company.yaml `people:`).

Working hours have a history (hrapp/apps/staff/hours.py, the `employee_hours` table): a change applies from a date —
today by default, a day ahead (shown as upcoming until then), or a past day as a correction at most 62 days back, from
which lateness is recounted — and the days before it keep the hours they were worked under. A change ahead can be taken
back (`hours_cancel`). Audited `staff.hours` (views/staff.py): the person's id and name, the hours and the date.

Only what a business needs is kept: name, position, department, branch, phone, dates, working hours, notes. Never an
ID document, a birth date, a home address, a salary or a photo (the owner's rule: personal data never leaks): an import
never reads such a column, and a note or a position that looks like a passport or PINFL number is refused. The agents
read the list through the `registry` connector without phones or Telegram accounts. The server audits every change
(`staff.*`, views/staff.py), names only.
"""

from __future__ import annotations

import re
import secrets
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from hrapp import branches as registry
from hrapp import roles as role_registry
from hrapp import sheets
from hrapp.apps.staff import hours as H
from hrapp.catalog import DEFAULT_MARKETPLACE, load_catalog
from hrapp.explore import DROP, EXACT_DROP
from hrapp.files import TABLE_TYPES, FileError, plain, read_tables
from hrapp.resolver import resolve
from hrapp.schema import CompanyConfig, text_of
from hrapp.setup_text import text
from hrapp.switch import read_company

INVITE_DAYS = 7
IMPORT_MB = 10
IMPORT_MAX = 5000                                   # people in one file
HISTORY_SHOWN = 12                                  # earlier hours shown per person (newest first)
ID_NUMBER = re.compile(r"(?<!\d)\d{14}(?!\d)|\b[A-Za-z]{2}\s?\d{7}\b")     # PINFL (14 digits), a passport (AA1234567)
# Columns an import never reads, whatever they are mapped to: explore's personal-data rule, and the Uzbek words for
# a passport, an address and pay that a staff sheet uses.
PERSONAL = re.compile(r"pasport|address|адрес|manzil|maosh|oylik|millat|nationality|национальн", re.I)

# The columns an import fills, and the header names each is guessed from (sheets.guess: exact names first, then names
# that contain one), in English, Uzbek and Russian.
FIELDS: Dict[str, Dict[str, Any]] = {          # the names last: "Filial nomi" is the branch, not a person's name
    "phone": {"type": "text", "guess": ["Telefon", "Phone", "Телефон", "Mobile", "Mobil", "Telefon raqami",
                                        "Номер телефона", "Phone number"]},
    "position": {"type": "text", "guess": ["Lavozim", "Lavozimi", "Position", "Должность", "Job title", "Kasbi",
                                           "Vazifasi"]},
    "department": {"type": "text", "guess": ["Bo'lim", "Bo'limi", "Department", "Отдел", "Подразделение", "Dept"]},
    "branch": {"type": "text", "guess": ["Filial", "Filiali", "Branch", "Филиал", "Do'kon", "Магазин", "Store", "Shop",
                                         "Location"]},
    "start_date": {"type": "date", "guess": ["Ishga kirgan sana", "Ishga qabul qilingan sana", "Qabul qilingan sana",
                                             "Ishga kirgan", "Start date", "Hire date", "Hired", "Date of hire",
                                             "Дата приема", "Дата приёма", "Дата найма"]},
    "full_name": {"type": "text", "required": True,
                  "guess": ["F.I.Sh", "FISh", "F.I.O", "FIO", "ФИО", "Ф.И.О", "Full name", "Name", "Employee", "Xodim",
                            "Xodim ismi", "Ism familiya", "Familiya ism", "Ism", "Ismi", "Сотрудник", "Имя", "Ishchi"]},
}


class StaffError(Exception):
    def __init__(self, message: str, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def personal_column(name: str) -> bool:
    """Whether a column's name says it holds personal data an import must never read (ID documents, birth dates,
    addresses, pay, health …)."""
    low = re.sub(r"[ʻʼ’`]", "'", str(name or "").strip().lower())
    return bool(low in EXACT_DROP or DROP.search(low.replace(" ", "_")) or PERSONAL.search(low))


def phone(value: Any) -> Optional[str]:
    """A phone as the list keeps it: + and 7–15 digits; a 9-digit number is taken as Uzbek (+998). None for nothing;
    ValueError for anything else."""
    raw = str(value if value is not None else "").strip()
    if isinstance(value, float) and value.is_integer():
        raw = str(int(value))
    if not raw:
        return None
    if re.search(r"[^\d\s+()\-./]", raw):
        raise ValueError(raw)
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 9:
        digits = "998" + digits
    if not 7 <= len(digits) <= 15:
        raise ValueError(raw)
    return "+" + digits if raw.startswith("+") or digits.startswith("998") or len(digits) > 10 else digits


def day(value: Any) -> Optional[date]:
    """A date typed as YYYY-MM-DD, 06.10.2025, or an Excel date. None for nothing; ValueError for anything else."""
    if value is None or str(value).strip() == "":
        return None
    found = sheets.day(value)
    if found is None:
        raise ValueError(str(value))
    return found


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, (date, datetime)) else value


class Staff:
    def __init__(self, company_dir: Path, store_for: Callable[[], Any], marketplace: Path = DEFAULT_MARKETPLACE,
                 telegram: Optional[Callable[..., Any]] = None):
        self.company_dir = Path(company_dir)
        self.marketplace = Path(marketplace)
        self.store_for = store_for                      # the company's database (the web sign-in's), or an error
        self.telegram = telegram                        # tg_call(token, method, **params); tests give a fake

    # ---------------------------------------------------------------- reading
    @contextmanager
    def _db(self, lang: str) -> Iterator[Any]:
        """The Employee manager on the company's database, for one call (`.hours`: the EmployeeHours manager there)."""
        from django.db import InterfaceError, OperationalError

        from hrapp.apps.staff.models import Employee, EmployeeHours
        try:
            store = self.store_for()
        except Exception:  # noqa: BLE001 — no database yet, or not reachable
            raise StaffError(text("staff.no_db", lang), "staff.no_db", 503) from None
        try:
            with store.using():
                people = store.manager(Employee)
                people.hours = store.manager(EmployeeHours)
                yield people
        except (OperationalError, InterfaceError):
            raise StaffError(text("staff.no_db", lang), "staff.no_db", 503) from None

    def _today(self, data: Optional[Dict[str, Any]] = None) -> date:
        """Today on the company's clock."""
        from hrapp.runtime.clock import company_date
        data = self._company() if data is None else data
        return company_date((data.get("company") or {}).get("timezone"))

    def _company(self) -> Dict[str, Any]:
        return read_company(self.company_dir / "company.yaml")[1]

    def _plan(self, data: Dict[str, Any]):
        cat = load_catalog(self.marketplace, company_dir=self.company_dir)
        return cat, resolve(cat, CompanyConfig(**data))

    @staticmethod
    def _departments(cat, plan, lang: str) -> List[Dict[str, Any]]:
        """The installed departments in the company's order: {id, name (in `lang`), names (every language, to match
        what a file says)}."""
        out = []
        for dept_id in sorted(plan.departments, key=lambda d: (getattr(cat.departments.get(d), "number", 99), d)):
            spec = cat.departments.get(dept_id)
            names = {dept_id, plan.departments[dept_id].name}
            if spec is not None:
                names |= ({spec.name} if isinstance(spec.name, str) else set(spec.name.values()))
            out.append({"id": dept_id, "name": text_of(spec.name, lang) if spec else dept_id, "names": sorted(names)})
        return out

    def _context(self, lang: str) -> Tuple[Dict[str, Any], Any, List[Dict[str, Any]], List[Dict[str, Any]]]:
        data = self._company()
        cat, plan = self._plan(data)
        return data, plan, self._departments(cat, plan, lang), registry.listed(data)

    @staticmethod
    def _hours(history: List[Dict[str, Any]], today: date) -> Dict[str, Any]:
        """A person's hours as the page shows them: `schedule` (in force today; None = the company's), `schedule_since`
        (the day they began, when not always), `hours_next` (changes ahead: {from, schedule, by}) and `hours_before`
        (earlier hours, newest first: {from (None = always), until, schedule, by})."""
        now = H.in_force(history, today)
        earlier = [r for r in history if r["from"] <= today and r is not now]
        shown = lambda d: None if d == H.SINCE_ALWAYS else d.isoformat()          # noqa: E731
        return {"schedule": now["hours"] if now else None,
                "schedule_since": shown(now["from"]) if now else None,
                "hours_next": [{"from": r["from"].isoformat(), "schedule": r["hours"], "by": r["changed_by"]}
                               for r in H.ahead(history, today)],
                "hours_before": [{"from": shown(r["from"]), "until": _iso(H.until(history, r["from"])),
                                  "schedule": r["hours"], "by": r["changed_by"]}
                                 for r in reversed(earlier)][:HISTORY_SHOWN]}

    @staticmethod
    def _row(r: Dict[str, Any], depts: Dict[str, str], places: Dict[str, str], hours: Dict[str, Any]) -> Dict[str, Any]:
        """A person as the page shows them: never the Telegram id, nor anything of the invite but until when it works."""
        from django.utils import timezone
        expires = r.get("invite_expires")
        return {"id": r["id"], "full_name": r["full_name"], "position": r["position"] or "",
                "roles": [x for x in r.get("roles") or [] if isinstance(x, str)],
                "department": r["department"], "department_name": depts.get(r["department"] or "", r["department"] or ""),
                "branch": r["branch"], "branch_name": places.get(r["branch"] or "", r["branch"] or ""),
                "phone": r["phone"], "start_date": _iso(r["start_date"]), "end_date": _iso(r["end_date"]),
                "status": r["status"], "bound": r["telegram_id"] is not None, "telegram_name": r["telegram_name"] or "",
                "invited": bool(expires and expires > timezone.now()), "invite_expires": _iso(expires),
                **hours, "language": r.get("language"), "notes": r["notes"] or "", "updated_at": _iso(r["updated_at"])}

    def _with_hours(self, people: Any, row: Optional[Dict[str, Any]], today: date) -> Optional[Dict[str, Any]]:
        """A person as the managers give them, with their hours as the page shows them."""
        if row is None:
            return None
        return {**row, **self._hours(people.hours.history([row["id"]]).get(row["id"], []), today)}

    def overview(self, lang: str) -> Dict[str, Any]:
        data, plan, depts, places = self._context(lang)
        today = self._today(data)
        with self._db(lang) as people:
            rows = people.everyone()
            history = people.hours.history()
        names = {d["id"]: d["name"] for d in depts}
        place_names = {b["id"]: b["name"] for b in places}
        employees = [self._row(r, names, place_names, self._hours(history.get(r["id"], []), today)) for r in rows]
        working = [e for e in employees if e["status"] == "active"]
        at: Dict[str, int] = {}
        for e in working:
            at[e["branch"] or ""] = at.get(e["branch"] or "", 0) + 1
        inside: Dict[str, int] = {}
        for e in working:
            inside[e["department"] or ""] = inside.get(e["department"] or "", 0) + 1
        named = {}
        for e in employees:
            if e["branch"]:
                named[e["branch"]] = named.get(e["branch"], 0) + 1
        system = plan.connectors.get("staff")
        return {
            "employees": employees,
            "roles": [{"id": rid, "name": role_registry.name_of(r, lang), "features": r["features"]}
                      for rid, r in role_registry.listed(data).items()],
            "branches": [{**b, "employees": at.get(b["id"], 0), "listed": named.get(b["id"], 0)} for b in places],
            "departments": [{"id": d["id"], "name": d["name"]} for d in depts],
            "counts": {"total": len(employees), "active": len(working), "left": len(employees) - len(working),
                       "bound": sum(1 for e in working if e["bound"]), "unbound": sum(1 for e in working if not e["bound"]),
                       "branches": at, "departments": inside},
            "agents": ({"mock": "demo"}.get(system.mode, system.mode) if system else "none"),
            "invite_days": INVITE_DAYS,
            "today": today.isoformat(),                                # the company's: what "from today" means
            "hours_back_days": H.BACK_DAYS, "hours_ahead_days": H.AHEAD_DAYS,
        }

    # ---------------------------------------------------------------- checking what the page sent
    @staticmethod
    def _text(body: Dict[str, Any], key: str, limit: int, label: str, lang: str) -> str:
        value = " ".join(str(body.get(key) or "").split())
        if len(value) > limit:
            raise StaffError(text("staff.text_long", lang, field=label), "staff.text_long")
        return value

    @staticmethod
    def _no_id_number(value: str, lang: str) -> str:
        if ID_NUMBER.search(value or ""):
            raise StaffError(text("staff.personal", lang), "staff.personal")
        return value

    @staticmethod
    def _schedule(value: Any, lang: str) -> Optional[Dict[str, Any]]:
        """Working hours {start, end, days_off}, or None (the company's default). An end before the start is the next
        morning (a night shift, 22:00–06:00: the attendance book counts it as the day it starts); start and end differ;
        days mon … sun."""
        if value in (None, "", {}):
            return None
        if not isinstance(value, dict):
            raise StaffError(text("staff.schedule", lang), "staff.schedule")
        off = value.get("days_off") or []
        if not str(value.get("start") or "").strip() and not str(value.get("end") or "").strip() and not off:
            return None
        if not isinstance(off, list):
            raise StaffError(text("staff.schedule", lang), "staff.schedule")
        try:
            return H.clean(value.get("start"), value.get("end"), off)
        except ValueError:
            raise StaffError(text("staff.schedule", lang), "staff.schedule") from None

    def _hours_from(self, value: Any, lang: str, today: date) -> date:
        """The day a change of hours applies from: today when not given; at most hours.BACK_DAYS back (a correction)
        and hours.AHEAD_DAYS ahead."""
        try:
            when = day(value) or today
        except ValueError:
            raise StaffError(text("staff.date", lang), "staff.date") from None
        first, last = H.window(today)
        if not first <= when <= last:
            raise StaffError(text("staff.hours_from", lang, back=H.BACK_DAYS, first=first.strftime("%d.%m.%Y"),
                                  last=last.strftime("%d.%m.%Y")), "staff.hours_from")
        return when

    def _clean(self, body: Dict[str, Any], lang: str, depts: List[Dict[str, Any]], places: List[Dict[str, Any]],
               adding: bool) -> Dict[str, Any]:
        """The fields the page sent, checked: on a change only those it sent."""
        out: Dict[str, Any] = {}
        has = (lambda k: True) if adding else (lambda k: k in body)
        if has("full_name"):
            out["full_name"] = self._text(body, "full_name", 200, "full_name", lang)
            if not out["full_name"]:
                raise StaffError(text("staff.name", lang), "staff.name")
        if has("position"):
            out["position"] = self._no_id_number(self._text(body, "position", 100, "position", lang), lang)
        if has("notes"):
            out["notes"] = self._no_id_number(str(body.get("notes") or "").strip()[:1001], lang)
            if len(out["notes"]) > 1000:
                raise StaffError(text("staff.text_long", lang, field="notes"), "staff.text_long")
        if has("department"):
            dept = str(body.get("department") or "").strip() or None
            if dept and dept not in {d["id"] for d in depts}:
                raise StaffError(text("staff.department", lang), "staff.department")
            out["department"] = dept
        if has("branch"):
            place = str(body.get("branch") or "").strip() or None
            if place and place not in {b["id"] for b in places}:
                raise StaffError(text("staff.branch", lang), "staff.branch")
            out["branch"] = place
        if has("phone"):
            try:
                out["phone"] = phone(body.get("phone"))
            except ValueError:
                raise StaffError(text("staff.phone", lang), "staff.phone") from None
        for key in ("start_date", "end_date"):
            if has(key):
                try:
                    out[key] = day(body.get(key))
                except ValueError:
                    raise StaffError(text("staff.date", lang), "staff.date") from None
        if has("schedule"):
            out["schedule"] = self._schedule(body.get("schedule"), lang)
        if "language" in body:                                       # the bot's language for them; "" = the company's
            chosen = str(body.get("language") or "").strip() or None
            if chosen is not None and chosen not in ("uz", "ru", "en"):
                raise StaffError(text("staff.language", lang), "staff.language")
            out["language"] = chosen
        if "roles" in body:                                          # company.yaml `roles:` ids (the Roles page)
            picked = body.get("roles") if isinstance(body.get("roles"), list) else []
            known = role_registry.listed(self._company())
            unknown = [str(r) for r in picked if str(r) not in known]
            if unknown:
                raise StaffError(text("staff.role", lang, items=", ".join(unknown[:5])), "staff.role")
            out["roles"] = list(dict.fromkeys(str(r) for r in picked))
        return out

    @staticmethod
    def _same(fields: Dict[str, Any], rows: List[Dict[str, Any]], skip: Optional[int] = None) -> Optional[Tuple[Dict[str, Any], str]]:
        """Someone on the list who is surely this person: the same name and the same phone, or the same name and
        branch. (row, "staff.same_phone" | "staff.same_branch")."""
        name = registry.key(fields.get("full_name"))
        for r in rows:
            if r["id"] == skip or registry.key(r["full_name"]) != name:
                continue
            if fields.get("phone") and r["phone"] == fields["phone"]:
                return r, "staff.same_phone"
            if fields.get("branch") and r["branch"] == fields["branch"]:
                return r, "staff.same_branch"
        return None

    def _one(self, people: Any, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        try:
            row = people.one(int(body.get("id")))
        except (TypeError, ValueError):
            row = None
        if row is None:
            raise StaffError(text("staff.missing", lang), "staff.missing", 404)
        return row

    # ---------------------------------------------------------------- changing people
    def _may_give(self, held: List[str], wanted: List[str], may_grant_access: bool, lang: str) -> None:
        """Giving a role that opens agents or approvals is giving access: only someone who manages the bots' access
        (people.manage) may do it here; staff.manage alone gives only roles without them (e.g. Xodim). Taking roles away
        is always allowed."""
        if may_grant_access:
            return
        defs = role_registry.listed(self._company())
        opening = [r for r in wanted if r not in held and r in defs
                   and (defs[r]["can_ask"] == "*" or defs[r]["can_ask"] or defs[r]["approver_for"])]
        if opening:
            raise StaffError(text("staff.role_access", lang, items=", ".join(opening[:5])), "staff.role_access", 403)

    def add(self, body: Dict[str, Any], lang: str, may_grant_access: bool = True, by: str = "web") -> Dict[str, Any]:
        """Someone new; their own hours (if any) are their first, covering every earlier day."""
        data, plan, depts, places = self._context(lang)
        fields = self._clean(body, lang, depts, places, adding=True)
        self._may_give([], fields.get("roles") or [], may_grant_access, lang)
        if fields.get("start_date") and fields.get("end_date") and fields["end_date"] < fields["start_date"]:
            raise StaffError(text("staff.dates", lang), "staff.dates")
        fields.pop("end_date", None)                                  # someone new is working here
        with self._db(lang) as people:
            same = self._same(fields, people.everyone())
            if same:
                raise StaffError(text("staff.duplicate", lang, name=same[0]["full_name"], where=text(same[1], lang)),
                                 "staff.duplicate", 409)
            row = self._with_hours(people, people.add(fields, changed_by=by), self._today(data))
        hours = {"from": H.SINCE_ALWAYS.isoformat(), "before": None, "after": row["schedule"], "until": None,
                 "recount": False} if row["schedule"] else None
        return {"employee": row, "hours": hours, "message": text("staff.added", lang, name=row["full_name"])}

    def change(self, body: Dict[str, Any], lang: str, may_grant_access: bool = True, by: str = "web") -> Dict[str, Any]:
        """The fields the page sent; working hours (`schedule`) from `hours_from` (today by default) until the next
        dated change: the days before keep theirs."""
        data, plan, depts, places = self._context(lang)
        fields = self._clean(body, lang, depts, places, adding=False)
        today = self._today(data)
        hours_given = "schedule" in fields
        new_hours = fields.pop("schedule", None)
        valid_from = self._hours_from(body.get("hours_from"), lang, today) if hours_given else today
        hours = None
        with self._db(lang) as people:
            before = self._one(people, body, lang)
            if "roles" in fields:
                self._may_give(list(before.get("roles") or []), fields["roles"], may_grant_access, lang)
            if before["status"] == "active":
                fields.pop("end_date", None)                          # an end date comes with "left", not from a change
            merged = {**before, **fields}
            if merged.get("start_date") and merged.get("end_date") and merged["end_date"] < merged["start_date"]:
                raise StaffError(text("staff.dates", lang), "staff.dates")
            same = self._same(merged, people.everyone(), skip=before["id"])
            if same:
                raise StaffError(text("staff.duplicate", lang, name=same[0]["full_name"], where=text(same[1], lang)),
                                 "staff.duplicate", 409)
            changed = sorted(k for k, v in fields.items() if before.get(k) != v)
            row = people.change(before["id"], fields) if changed else before
            if hours_given:
                done = people.hours.set(before["id"], new_hours, valid_from, by)
                if done["changed"]:
                    changed = sorted(changed + ["schedule"])
                    hours = {"from": valid_from.isoformat(), "before": done["before"], "after": done["after"],
                             "until": _iso(done["until"]), "recount": valid_from < today}
            row = self._with_hours(people, row, today)
        message = text("staff.changed", lang, name=row["full_name"])
        if hours and (valid_from != today or hours["until"]):         # say when it holds, unless "from today, for good"
            message += " " + self._hours_said(hours, valid_from, today, lang)
        return {"employee": row, "changed": changed, "roles_before": list(before.get("roles") or []), "hours": hours,
                "message": message}

    @staticmethod
    def _hours_said(hours: Dict[str, Any], valid_from: date, today: date, lang: str) -> str:
        """What a dated change means, in a sentence: from that day (and until when), or recounted from that day."""
        when = valid_from.strftime("%d.%m.%Y")
        said = text("staff.hours_recount" if valid_from < today else "staff.hours_from_day", lang, day=when)
        if hours.get("until"):
            said += " " + text("staff.hours_until", lang, day=date.fromisoformat(hours["until"]).strftime("%d.%m.%Y"))
        return said

    def hours_cancel(self, body: Dict[str, Any], lang: str, by: str = "web") -> Dict[str, Any]:
        """A change of hours dated ahead, taken back: until then nothing used it. Past days are never taken back here
        (a correction is a new change from that day)."""
        today = self._today()
        try:
            when = day(body.get("from"))
        except ValueError:
            when = None
        if when is None or when <= today:
            raise StaffError(text("staff.hours_past", lang), "staff.hours_past", 409)
        with self._db(lang) as people:
            before = self._one(people, body, lang)
            history = people.hours.history([before["id"]]).get(before["id"], [])
            dropped = next((r for r in history if r["from"] == when), None)
            if dropped is None or not people.hours.cancel(before["id"], when):
                raise StaffError(text("staff.hours_none", lang), "staff.hours_none", 404)
            row = self._with_hours(people, before, today)
        return {"employee": row, "hours": {"from": when.isoformat(), "cancelled": dropped["hours"]},
                "message": text("staff.hours_cancelled", lang, name=row["full_name"], day=when.strftime("%d.%m.%Y"))}

    def leave(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """They left (on `end_date`, today on the company's clock by default): listed still; their Telegram account
        and any open invite are let go."""
        from hrapp.runtime.clock import company_date
        data = self._company()
        try:
            end = day(body.get("end_date")) or company_date((data.get("company") or {}).get("timezone"))
        except ValueError:
            raise StaffError(text("staff.date", lang), "staff.date") from None
        with self._db(lang) as people:
            before = self._one(people, body, lang)
            if before["status"] == "left":
                raise StaffError(text("staff.is_left", lang, name=before["full_name"]), "staff.is_left", 409)
            if before["start_date"] and end < before["start_date"]:
                raise StaffError(text("staff.dates", lang), "staff.dates")
            row = self._with_hours(people, people.leave(before["id"], end), self._today(data))
        return {"employee": row, "was_bound": before["telegram_id"] is not None,
                "message": text("staff.left_done", lang, name=row["full_name"])}

    def back(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        with self._db(lang) as people:
            before = self._one(people, body, lang)
            if before["status"] != "left":
                raise StaffError(text("staff.not_left", lang, name=before["full_name"]), "staff.not_left", 409)
            row = self._with_hours(people, people.back(before["id"]), self._today())
        return {"employee": row, "message": text("staff.back_done", lang, name=row["full_name"])}

    def unbind(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        with self._db(lang) as people:
            before = self._one(people, body, lang)
            if before["telegram_id"] is None:
                raise StaffError(text("staff.not_bound", lang, name=before["full_name"]), "staff.not_bound", 409)
            row = self._with_hours(people, people.unbind(before["id"]), self._today())
        return {"employee": row, "message": text("staff.unbound", lang, name=row["full_name"])}

    # ---------------------------------------------------------------- the invite link
    def _bot(self, data: Dict[str, Any], lang: str) -> str:
        """The employees' bot's @username (groups.employees_front: the onboarding bot when the company has one, else
        the main bot; Telegram's getMe, with its token from the company's .env, never shown)."""
        from hrapp.envfile import read_env
        from hrapp.groups import employees_front, token_env
        var = token_env(data, employees_front(data))
        token = read_env(self.company_dir / ".env").get(var or "") if var else None
        if not token:
            raise StaffError(text("staff.no_bot", lang), "staff.no_bot", 503)
        send = self.telegram
        if send is None:
            from hrapp.runtime.telegram import tg_call as send
        try:
            me = send(token, "getMe") or {}
        except Exception:  # noqa: BLE001 — Telegram away, or a token it refuses
            raise StaffError(text("staff.no_bot", lang), "staff.no_bot", 503) from None
        username = str(me.get("username") or "") if isinstance(me, dict) else ""
        if not re.fullmatch(r"[A-Za-z0-9_]{4,64}", username):
            raise StaffError(text("staff.no_bot", lang), "staff.no_bot", 503)
        return username

    def invite(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """A one-time link that binds the person's Telegram account when they press Start: valid INVITE_DAYS days,
        shown now and never again (only its hash is kept); a newer link replaces an older one."""
        from django.utils import timezone
        data = self._company()
        with self._db(lang) as people:
            before = self._one(people, body, lang)
        if before["status"] != "active":
            raise StaffError(text("staff.is_left", lang, name=before["full_name"]), "staff.is_left", 409)
        if before["telegram_id"] is not None:
            raise StaffError(text("staff.bound", lang, name=before["full_name"]), "staff.bound", 409)
        bot = self._bot(data, lang)                                   # before the link exists: no link without a bot
        token = secrets.token_urlsafe(24)
        with self._db(lang) as people:
            row = people.invite(before["id"], token, timezone.now() + timedelta(days=INVITE_DAYS))
        if row is None:                                               # bound or gone a moment ago
            raise StaffError(text("staff.missing", lang), "staff.missing", 409)
        return {"employee": row, "link": f"https://t.me/{bot}?start=emp_{token}", "days": INVITE_DAYS,
                "expires": _iso(row["invite_expires"]),
                "message": text("staff.invited", lang, name=row["full_name"], days=INVITE_DAYS)}

    # ---------------------------------------------------------------- importing a file
    def _sheet(self, name: str, body: bytes, sheet: Optional[str], header_row: Any, lang: str):
        name = str(name or "").strip()
        if Path(name).suffix.lower() not in TABLE_TYPES or "/" in name or "\\" in name:
            raise StaffError(text("staff.import_type", lang), "staff.import_type")
        if len(body) > IMPORT_MB * 2 ** 20:
            raise StaffError(text("staff.too_big", lang, mb=IMPORT_MB), "staff.too_big", 413)
        try:
            tables = read_tables(body, name)
        except FileError as exc:
            raise StaffError(text(exc.code, lang), exc.code) from None
        try:
            table = sheets.pick(tables, sheet or None, name)
        except sheets.SheetError:
            raise StaffError(text("staff.import_sheet", lang, sheet=sheet), "staff.import_sheet") from None
        try:
            at = max(0, min(int(header_row), sheets.HEADER_SCAN) - 1) if header_row else sheets.header_row(table.rows)
        except (TypeError, ValueError):
            at = sheets.header_row(table.rows)
        return [t.name for t in tables], table, at, sheets.headers(table.rows, at)

    @staticmethod
    def _columns(asked: Optional[Dict[str, Any]], headers: List[str], guess: Dict[str, str], lang: str) -> Dict[str, str]:
        """The columns to read: those the page chose (field → column name), else the guesses. Checked: each exists,
        none is personal, none twice, and the names are among them."""
        columns = {f: str(c) for f, c in ((asked if asked is not None else guess) or {}).items() if f in FIELDS and c}
        seen: Dict[str, str] = {}
        for f, col in columns.items():
            if col not in headers:
                raise StaffError(text("staff.import_column", lang, column=col), "staff.import_column")
            if personal_column(col):
                raise StaffError(text("staff.import_personal", lang, column=col), "staff.import_personal")
            if col in seen:
                raise StaffError(text("staff.import_twice", lang, column=col), "staff.import_twice")
            seen[col] = f
        if "full_name" not in columns:
            raise StaffError(text("staff.import_name", lang), "staff.import_name")
        return columns

    def _plan_import(self, table, at: int, headers: List[str], columns: Dict[str, str], depts: List[Dict[str, Any]],
                     places: List[Dict[str, Any]], rows: List[Dict[str, Any]], lang: str) -> Dict[str, Any]:
        """What importing would do, row by row: who is added, who is updated (and with what), who is the same as on
        the list, who is skipped and why, what is left out of a row, and the branches it would add."""
        index = {f: headers.index(c) for f, c in columns.items()}
        dept_of = {}
        for d in depts:
            for n in d["names"]:
                dept_of[registry.key(n)] = d["id"]
        by_name: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            by_name.setdefault(registry.key(r["full_name"]), []).append(r)
        new_places: Dict[str, str] = {}                               # key → the name as the file writes it first
        seen: Dict[tuple, int] = {}
        adds: List[Tuple[int, Dict[str, Any]]] = []
        updates: List[Tuple[int, int, Dict[str, Any]]] = []
        same: List[int] = []
        skipped: List[Dict[str, Any]] = []
        notes: List[Dict[str, Any]] = []
        people = 0
        for n, raw in enumerate(table.rows[at + 1:], start=at + 2):
            if not any(sheets._filled(c) for c in raw):
                continue
            cell = (lambda f: raw[index[f]] if f in index and index[f] < len(raw) else None)
            name = (sheets.text(cell("full_name")) or "")[:200]
            total = any(isinstance(c, str) and registry.key(c) in sheets.TOTALS for c in raw)   # "Jami", "Итого"
            if not name:
                skipped.append({"row": n, "name": "", "why": text("staff.skip_total" if total else "staff.skip_name", lang)})
                continue
            if registry.key(name) in sheets.TOTALS:
                skipped.append({"row": n, "name": name, "why": text("staff.skip_total", lang)})
                continue
            people += 1
            if people > IMPORT_MAX:
                raise StaffError(text("staff.import_many", lang, n=IMPORT_MAX), "staff.import_many", 413)
            rec: Dict[str, Any] = {"full_name": name}
            note = (lambda key, **v: notes.append({"row": n, "name": name, "what": text(key, lang, **v)}))
            if "phone" in index and sheets._filled(cell("phone")):
                try:
                    rec["phone"] = phone(cell("phone"))
                except ValueError:
                    note("staff.note_phone", value=str(cell("phone"))[:40])
            if "position" in index and sheets._filled(cell("position")):
                value = (sheets.text(cell("position")) or "")[:100]
                if ID_NUMBER.search(value):
                    note("staff.note_personal")
                else:
                    rec["position"] = value
            if "department" in index and sheets._filled(cell("department")):
                value = sheets.text(cell("department")) or ""
                if registry.key(value) in dept_of:
                    rec["department"] = dept_of[registry.key(value)]
                else:
                    note("staff.note_department", value=value[:60])
            if "branch" in index and sheets._filled(cell("branch")):
                value = (sheets.text(cell("branch")) or "")[:100]
                found = registry.find(places, value)
                if found:
                    rec["branch"] = found["id"]
                else:
                    rec["branch_new"] = new_places.setdefault(registry.key(value), value)
            if "start_date" in index and sheets._filled(cell("start_date")):
                try:
                    rec["start_date"] = day(cell("start_date"))
                except ValueError:
                    note("staff.note_date", value=str(plain(cell("start_date")))[:40])
            where = rec.get("branch") or ("new:" + registry.key(rec["branch_new"]) if rec.get("branch_new") else "")
            k = (registry.key(name), rec.get("phone") or "", where if not rec.get("phone") else "")
            if k in seen:
                skipped.append({"row": n, "name": name, "why": text("staff.skip_twice", lang, row=seen[k])})
                continue
            seen[k] = n
            candidates = by_name.get(registry.key(name), [])
            match = [c for c in candidates if rec.get("phone") and c["phone"] == rec["phone"]]
            if not match and rec.get("branch"):
                match = [c for c in candidates if c["branch"] == rec["branch"]]
            if not match and not rec.get("phone") and not rec.get("branch") and not rec.get("branch_new"):
                match = [c for c in candidates if not c["phone"] and not c["branch"]]
            if len(match) > 1:
                skipped.append({"row": n, "name": name, "why": text("staff.skip_several", lang)})
            elif match:
                before = match[0]
                diff = {f: v for f, v in rec.items() if f not in ("full_name", "branch_new") and before.get(f) != v}
                if rec.get("branch_new"):
                    diff["branch_new"] = rec["branch_new"]
                if diff.get("start_date") and before.get("end_date") and before["end_date"] < diff["start_date"]:
                    diff.pop("start_date")
                    note("staff.note_date", value=rec["start_date"].isoformat())
                (updates.append((n, before["id"], diff)) if diff else same.append(n))
            else:
                adds.append((n, rec))
        return {"adds": adds, "updates": updates, "same": same, "skipped": skipped, "notes": notes,
                "new_branches": list(new_places.values())}

    @staticmethod
    def _summary(work: Dict[str, Any], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        listed = {r["id"]: r["full_name"] for r in rows}
        return {"add": len(work["adds"]), "update": len(work["updates"]), "same": len(work["same"]),
                "skipped": work["skipped"][:200], "skipped_count": len(work["skipped"]), "notes": work["notes"][:200],
                "notes_count": len(work["notes"]), "new_branches": work["new_branches"],
                "adding": [{"row": n, "name": r["full_name"]} for n, r in work["adds"][:200]],
                "updating": [{"row": n, "name": listed.get(i, ""), "id": i, "fields": sorted(d)}
                             for n, i, d in work["updates"][:200]]}

    def import_preview(self, name: str, body: bytes, sheet: Optional[str], header_row: Any,
                       columns: Optional[Dict[str, Any]], lang: str) -> Dict[str, Any]:
        """A file as the page shows it before anything is imported: its sheets, the header row found, the column names
        (personal ones apart, never offered), the first rows, the columns guessed (or chosen), and what importing would
        do. Nothing is kept: the file is read in memory and forgotten."""
        data, plan, depts, places = self._context(lang)
        names, table, at, headers = self._sheet(name, body, sheet, header_row, lang)
        personal = [h for h in headers if personal_column(h)]
        offered = [h for h in headers if h not in personal]
        guess = sheets.guess({"fields": FIELDS}, offered)
        out: Dict[str, Any] = {"file": Path(name).name, "sheets": names, "sheet": table.name, "header_row": at + 1,
                               "headers": offered, "personal": personal, "guess": guess,
                               "rows": [[plain(r[headers.index(h)]) if headers.index(h) < len(r) else None for h in offered]
                                        for r in table.rows[at + 1:] if any(sheets._filled(c) for c in r)][:6],
                               "total": sum(1 for r in table.rows[at + 1:] if any(sheets._filled(c) for c in r))}
        try:
            chosen = self._columns(columns, headers, guess, lang)
        except StaffError as exc:
            out.update({"columns": {f: c for f, c in (columns if columns is not None else guess).items() if f in FIELDS},
                        "plan": None, "problem": str(exc), "code": exc.code})
            return out
        with self._db(lang) as people:
            rows = people.everyone()
        work = self._plan_import(table, at, headers, chosen, depts, places, rows, lang)
        out.update({"columns": chosen, "plan": self._summary(work, rows), "problem": None, "code": None})
        if not work["adds"] and not work["updates"] and not work["same"]:
            out.update({"problem": text("staff.import_empty", lang), "code": "staff.import_empty"})
        return out

    def import_apply(self, name: str, body: bytes, sheet: Optional[str], header_row: Any,
                     columns: Optional[Dict[str, Any]], lang: str) -> Dict[str, Any]:
        """Import the file as the preview showed it: new people added, those it matched updated with what the file
        gives, nothing deleted; the branches it names that are not listed yet are added first (without a position)."""
        data, plan, depts, places = self._context(lang)
        names, table, at, headers = self._sheet(name, body, sheet, header_row, lang)
        chosen = self._columns(columns, headers, {}, lang) if columns is not None else \
            self._columns(None, headers, sheets.guess({"fields": FIELDS}, [h for h in headers if not personal_column(h)]), lang)
        with self._db(lang) as people:
            rows = people.everyone()
        work = self._plan_import(table, at, headers, chosen, depts, places, rows, lang)
        if not work["adds"] and not work["updates"] and not work["same"]:
            raise StaffError(text("staff.import_empty", lang), "staff.import_empty")
        made: Dict[str, str] = {}
        for place in work["new_branches"]:
            try:
                made[registry.key(place)] = registry.add(self.company_dir, {"name": place})["id"]
            except registry.BranchError:                              # listed a moment ago: find it
                found = registry.find(registry.branches(self.company_dir), place)
                if found:
                    made[registry.key(place)] = found["id"]

        def resolved(rec: Dict[str, Any]) -> Dict[str, Any]:
            rec = dict(rec)
            if rec.get("branch_new"):
                rec["branch"] = made.get(registry.key(rec.pop("branch_new")))
            rec.pop("branch_new", None)
            return rec
        with self._db(lang) as people:
            added, updated = people.apply_import([resolved(r) for _, r in work["adds"]],
                                                 [(i, resolved(d)) for _, i, d in work["updates"]])
        skipped = len(work["skipped"])
        return {"added": added, "updated": updated, "same": len(work["same"]), "skipped": skipped,
                "skipped_rows": work["skipped"][:200], "notes": work["notes"][:200], "branches_added": list(made),
                "new_branches": work["new_branches"], "file": Path(name).name,
                "message": text("staff.imported", lang, added=added, updated=updated, skipped=skipped)}

    # ---------------------------------------------------------------- branches
    def _branch_error(self, exc: registry.BranchError, lang: str) -> StaffError:
        values = dict(exc.values)
        if exc.code == "branch.invalid":
            values["why"] = str(exc)
        return StaffError(text(exc.code, lang, **values) if values else text(exc.code, lang), exc.code,
                          404 if exc.code == "branch.missing" else 409 if exc.code in ("branch.taken", "branch.location") else 400)

    @staticmethod
    def _branch_fields(body: Dict[str, Any]) -> Dict[str, Any]:
        return {k: body[k] for k in ("name", "address", "position", "radius_m", "active") if k in body}

    def branch_add(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        try:
            done = registry.add(self.company_dir, self._branch_fields(body))
        except registry.BranchError as exc:
            raise self._branch_error(exc, lang) from None
        return {"branch": done, "message": text("branch.added", lang, name=done["name"])}

    def branch_change(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        try:
            done = registry.change(self.company_dir, str(body.get("id") or ""), self._branch_fields(body))
        except registry.BranchError as exc:
            raise self._branch_error(exc, lang) from None
        return {"branch": done, "message": text("branch.changed", lang, name=done["name"])}

    def branch_remove(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        bid = str(body.get("id") or "")
        current = registry.find(registry.branches(self.company_dir), bid)
        if current is None or current["id"] != bid:
            raise StaffError(text("branch.missing", lang), "branch.missing", 404)
        with self._db(lang) as people:
            used = people.uses_branch(bid)
        if used:
            raise StaffError(text("branch.in_use", lang, n=used, name=current["name"]), "branch.in_use", 409)
        try:
            done = registry.remove(self.company_dir, bid)
        except registry.BranchError as exc:
            raise self._branch_error(exc, lang) from None
        return {"branch": done, "message": text("branch.removed", lang, name=done["name"])}
