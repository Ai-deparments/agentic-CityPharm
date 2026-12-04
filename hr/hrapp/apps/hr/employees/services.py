"""Employee management: the business logic behind employees/views.py. Every read starts from `caller.visible()` (ALL /
TEAM / SELF scope); anything outside is `not_found` (404, never 403). Sections of the record are shown and changed only
with their permission (hr.<section>.view / .edit); the directory itself (name, title, department, office, status) is
open to anyone who may open the HR pages. The frontend's status `ON_BOARDING` is the core's `ONBOARDING` (mapped in
the TS api layer, not here)."""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Optional

from django.db import transaction
from django.db.models import Q

from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import Department, EmployeeProfile, EmployeeStatus, EmploymentType, JobTitle, Office, WorkSchedule
from hrapp.apps.hr.tuzilma import manba
from hrapp.apps.staff.models import Employee
from hrapp.runtime.clock import company_today

from .models import (AccountStatus, BirthdayVisibility, DocumentKind, EmergencyContact, EmployeeAddress, EmployeeCard,
                     EmployeeDocument, EmploymentContract, Gender, JobTimelineEvent, MaritalStatus, PersonalInfo)

SECTIONS = ("personal_info", "address", "emergency_contact", "job_information", "profile_picture", "offboarding", "documents")
STATUS_FLOW = {                                   # allowed transitions (DOMAIN_MODEL §2: the employee state machine)
    EmployeeStatus.ONBOARDING: {EmployeeStatus.PROBATION, EmployeeStatus.ACTIVE, EmployeeStatus.OFFBOARDING, EmployeeStatus.INACTIVE},
    EmployeeStatus.PROBATION: {EmployeeStatus.ACTIVE, EmployeeStatus.ON_LEAVE, EmployeeStatus.OFFBOARDING, EmployeeStatus.INACTIVE},
    EmployeeStatus.ACTIVE: {EmployeeStatus.ON_LEAVE, EmployeeStatus.PROBATION, EmployeeStatus.OFFBOARDING, EmployeeStatus.INACTIVE},
    EmployeeStatus.ON_LEAVE: {EmployeeStatus.ACTIVE, EmployeeStatus.OFFBOARDING, EmployeeStatus.INACTIVE},
    EmployeeStatus.OFFBOARDING: {EmployeeStatus.INACTIVE, EmployeeStatus.ACTIVE},
    EmployeeStatus.INACTIVE: {EmployeeStatus.ONBOARDING, EmployeeStatus.ACTIVE},
}
TINTS = ("green", "blue", "violet", "orange", "teal", "yellow")
SORTS = {"name": ("last_name", "first_name"), "joinDate": ("hired_at",), "status": ("status",), "jobTitle": ("job_title__name",),
         "department": ("department__name",), "office": ("office__name",), "employeeNo": ("card__employee_no",)}


# ------------------------------------------------------------------ helpers
def today() -> date:
    """The company's day (runtime/clock.py), never the machine's."""
    return date.fromisoformat(company_today())


def can(person: Any, permission: str) -> bool:
    """Whether the caller holds `permission` ('*' and 'hr.*' grants are counted by the platform's own check)."""
    return bool(person is not None and person.can(permission))


def _date(value: Any, field: str, required: bool = False) -> Optional[date]:
    if value in (None, ""):
        if required:
            raise HrError(f"{field} is required", "validation", 400, {field: "required"})
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise HrError(f"{field} must be an ISO date", "validation", 400, {field: "date"}) from None


def _choice(value: Any, choices: Any, field: str, nullable: bool = False) -> Optional[str]:
    if value in (None, "") and nullable:
        return None
    if value not in choices.values:
        raise HrError(f"{field} must be one of {', '.join(choices.values)}", "validation", 400, {field: "choice"})
    return str(value)


def _text(body: dict, key: str, default: str = "") -> str:
    value = body.get(key, default)
    return "" if value is None else str(value).strip()


def slug(name: str) -> str:
    key = re.sub(r"[^a-z0-9_-]+", "-", name.lower().replace("'", "")).strip("-")[:40]
    return key if re.match(r"^[a-z]", key) else f"d-{key}"[:41]


def department_named(name: str) -> Optional[Department]:
    if not name:
        return None
    row = Department.objects.filter(name=name).first()
    if row is None:
        key, n = slug(name), 1
        while Department.objects.filter(key=key).exists():          # two names with one slug: a numbered key
            n += 1
            key = f"{slug(name)[:37]}-{n}"
        row = Department.objects.create(name=name, key=key)
    return row


def office_named(name: str) -> Optional[Office]:
    return Office.objects.get_or_create(name=name)[0] if name else None


def job_title_named(name: str, department: Optional[Department] = None) -> Optional[JobTitle]:
    return JobTitle.objects.get_or_create(name=name, defaults={"department": department})[0] if name else None


def next_employee_no() -> str:
    numbers = [int(m.group(1)) for m in (re.search(r"(\d+)$", n) for n in EmployeeCard.objects.values_list("employee_no", flat=True)) if m]
    return f"XOD{(max(numbers) if numbers else 1000) + 1}"


def find(caller: HrCaller, ref: str) -> EmployeeProfile:
    """An employee by numeric id or legacy id, within the caller's scope — else not_found."""
    qs = caller.visible().select_related("card", "personal", "address", "job_title", "department", "office", "manager", "work_schedule")
    ref = str(ref)
    if ref.isdigit():
        row = qs.filter(id=int(ref)).first() if len(ref) <= 18 else None
    else:
        row = qs.filter(legacy_id=ref).first()
    if row is None:
        raise HrError("employee not found", "not_found", 404)
    return row


# ------------------------------------------------------------------ serialisation (the UI's EmployeeRecord)
def _iso(value: Optional[date]) -> Optional[str]:
    return value.isoformat() if value else None


def _rel(profile: EmployeeProfile, name: str) -> Any:
    try:
        return getattr(profile, name)
    except (PersonalInfo.DoesNotExist, EmployeeAddress.DoesNotExist, EmployeeCard.DoesNotExist):
        return None


def summary(profile: EmployeeProfile, person: Any = None, mark: Optional[dict] = None) -> dict:
    """The directory row: what every HR page may show (name and work contacts). The phone and the gender are personal:
    they are filled only for a caller with hr.personal_info.view. `source` odoo | manual, `locked` (the fields Odoo
    owns on this person: not editable here) and `odooArchived` — tuzilma/manba.py; a list passes its marks in."""
    card = _rel(profile, "card")
    mark = mark if mark is not None else manba.mark("employee", profile.id)
    personal = _rel(profile, "personal") if can(person, "hr.personal_info.view") else None
    manager = profile.manager if profile.manager_id else None
    return {
        "id": profile.id,
        "legacyId": profile.legacy_id,
        "employeeNo": card.employee_no if card else "",
        "name": profile.full_name,
        "firstName": profile.first_name,
        "lastName": profile.last_name,
        "email": profile.work_email,
        "workPhone": profile.work_phone,
        "phone": personal.phone if personal else "",
        "handle": profile.handle,
        "avatarUrl": profile.avatar_url,
        "hasPhoto": bool(profile.photo),
        "jobTitle": profile.job_title.name if profile.job_title else "",
        "department": profile.department.name if profile.department else "",
        "departmentId": profile.department_id,
        "office": profile.office.name if profile.office else "",
        "officeId": profile.office_id,
        "status": profile.status,
        "employmentType": profile.employment_type,
        "gender": personal.gender if personal else None,
        "managerId": profile.manager_id,
        "managerRef": (manager.legacy_id or str(manager.id)) if manager else None,   # the id the UI links by
        "joinDate": _iso(profile.hired_at),
        "accountStatus": card.account_status if card else AccountStatus.NEED_INVITATION,
        "avatarTint": card.avatar_tint if card else "green",
        "source": mark["source"],
        "locked": mark["locked"],
        "odooArchived": mark["odooArchived"],
    }


def record(profile: EmployeeProfile, person: Any) -> dict:
    """The detail record: each section only with its .view permission (missing sections are absent from the answer)."""
    out = summary(profile, person)
    personal = _rel(profile, "personal")
    if can(person, "hr.personal_info.view"):
        out.update({
            "legalName": personal.legal_name if personal else "",
            "birthDate": _iso(personal.birth_date) if personal else None,
            "nationality": personal.nationality if personal else "",
            "maritalStatus": personal.marital_status if personal else None,
            "personalTaxId": personal.personal_tax_id if personal else "",
            "socialInsurance": personal.social_insurance if personal else "",
            "healthInsurance": personal.health_insurance if personal else "",
            "personalEmail": personal.personal_email if personal else "",
            "timezone": personal.timezone if personal else "",
            "birthdayVisibility": personal.birthday_visibility if personal else BirthdayVisibility.EVERYONE,
        })
    if can(person, "hr.address.view"):
        address = _rel(profile, "address")
        out["address"] = {"primary": address.primary, "country": address.country, "state": address.state, "city": address.city,
                          "postCode": address.post_code} if address else {"primary": "", "country": "", "state": "", "city": "", "postCode": ""}
    if can(person, "hr.emergency_contact.view"):
        contact = profile.emergency_contacts.first()
        out["emergencyContact"] = {"fullName": contact.full_name, "phone": contact.phone} if contact else {"fullName": "", "phone": ""}
    if can(person, "hr.job_information.view"):
        out["jobTimeline"] = [job_event(e) for e in profile.job_events.select_related("line_manager")]
        out["contracts"] = [contract(c) for c in profile.contracts.all()]
    if can(person, "hr.work_schedule.view") and profile.work_schedule:
        out["workSchedule"] = schedule(profile.work_schedule)
    if can(person, "hr.documents.view"):
        out["documents"] = [document(d) for d in profile.documents.all()]
    if can(person, "staff.view"):
        # The staff list row behind this profile (/api/staff: its Telegram binding, invite and unbind) — the id only.
        out["staffId"] = profile.employee_id
    return out


def schedule(ws: WorkSchedule) -> dict:
    """A work schedule as the UI reads it; the hours of a week = the working days × (the day − its break)."""
    off = [d for d in (ws.days_off or []) if isinstance(d, int) and 1 <= d <= 7]
    minutes = (ws.end_time.hour * 60 + ws.end_time.minute) - (ws.start_time.hour * 60 + ws.start_time.minute) - ws.break_minutes
    hours = round(max(0, minutes) * (7 - len(set(off))) / 60, 1)
    return {"id": ws.id, "name": ws.name, "hoursPerWeek": int(hours) if hours == int(hours) else hours,
            "startTime": ws.start_time.isoformat(timespec="minutes"), "endTime": ws.end_time.isoformat(timespec="minutes"),
            "daysOff": sorted(set(off))}


def job_event(e: JobTimelineEvent) -> dict:
    return {"id": e.id, "legacyId": e.legacy_id, "effectiveDate": _iso(e.effective_date), "jobTitle": e.job_title,
            "positionType": e.position_type, "employmentType": e.employment_type,
            "lineManager": e.line_manager.handle if e.line_manager else "", "lineManagerId": e.line_manager_id}


def contract(c: EmploymentContract) -> dict:
    return {"id": c.id, "legacyId": c.legacy_id, "number": c.number, "name": c.name, "type": c.type,
            "startDate": _iso(c.start_date), "endDate": _iso(c.end_date)}


def document(d: EmployeeDocument) -> dict:
    return {"id": d.id, "legacyId": d.legacy_id, "kind": d.kind, "name": d.name, "sizeKb": d.size_kb, "uploadedAt": _iso(d.uploaded_at),
            "hasFile": bool(d.storage_key)}


# ------------------------------------------------------------------ reads
def list_employees(caller: HrCaller, params: Any, person: Any = None) -> dict:
    qs = caller.visible().select_related("card", "personal", "job_title", "department", "office", "manager")
    q = (params.get("query") or params.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(work_email__icontains=q)
                       | Q(job_title__name__icontains=q) | Q(department__name__icontains=q) | Q(card__employee_no__icontains=q))
    for key, field in (("office", "office__name"), ("jobTitle", "job_title__name"), ("department", "department__name")):
        value = (params.get(key) or "").strip()
        if value:
            qs = qs.filter(**{field: value}) if not value.isdigit() else qs.filter(**{field.split("__")[0] + "_id": int(value)})
    status = (params.get("status") or "").strip()
    if status:
        qs = qs.filter(status=_choice(status, EmployeeStatus, "status"))
    source = (params.get("source") or "").strip()            # odoo | manual | odooArchived (tuzilma/manba.py)
    if source:
        if source not in ("odoo", "manual", "odooArchived"):
            raise HrError("source must be odoo, manual or odooArchived", "validation", 400, {"source": "choice"})
        if source == "odooArchived":
            qs = qs.filter(id__in=[i for i, m in manba.marks("employee", manba.linked_ids("employee")).items() if m["odooArchived"]])
        else:
            linked = manba.linked_ids("employee")
            qs = qs.filter(id__in=linked) if source == "odoo" else qs.exclude(id__in=linked)
    manager = (params.get("managerId") or "").strip()
    if manager.isdigit():
        qs = qs.filter(manager_id=int(manager))
    sort = params.get("sort") or "name"
    desc = sort.startswith("-")
    fields = SORTS.get(sort.lstrip("-"))
    if fields is None:
        raise HrError("unknown sort", "validation", 400, {"sort": "choice"})
    qs = qs.order_by(*(f"-{f}" if desc else f for f in fields), "id")
    total = qs.count()
    try:
        page, size = max(1, int(params.get("page") or 1)), min(200, max(1, int(params.get("pageSize") or 200)))
    except ValueError:
        raise HrError("page and pageSize are numbers", "validation", 400) from None
    rows = list(qs[(page - 1) * size: page * size])
    marks = manba.marks("employee", [p.id for p in rows])
    return {"items": [summary(p, person, marks[p.id]) for p in rows], "total": total, "page": page, "pageSize": size}


def org_chart(caller: HrCaller, person: Any = None) -> dict:
    """Everyone visible with their manager: the UI builds the tree (roots = nobody visible above them)."""
    rows = list(caller.visible().select_related("card", "personal", "job_title", "department", "office", "manager"))
    ids = {p.id for p in rows}
    marks = manba.marks("employee", ids)
    items = []
    for p in rows:
        item = summary(p, person, marks[p.id])
        item["reportsTo"] = p.manager_id if p.manager_id in ids else None
        items.append(item)
    return {"items": items}


def get(caller: HrCaller, ref: str, person: Any) -> dict:
    return record(find(caller, ref), person)


# ------------------------------------------------------------------ writes
def _need(person: Any, permission: str) -> None:
    if not can(person, permission):
        raise HrError(f"{permission} required", "forbidden", 403)


# What the payroll calculation reads from the employee record (decision 018, "second round 18.11"): who is paid (status,
# employment type against the pay cycle), the seniority bonus and, since the third round, the base of the hire month
# (hire date). Changing them is changing pay.
PAY_FIELDS = {"joinDate", "employmentType"}


def _decides_pay(caller: HrCaller, profile: EmployeeProfile) -> None:
    """Nobody changes what their own pay reads, and a manager only a direct report's (018: "nobody sets their own pay",
    "a manager only their direct reports"): 403, before anything is written."""
    if caller.employee is not None and caller.employee.id == profile.id:
        raise HrError("not for yourself: your status, employment type and hire date decide your pay", "forbidden", 403,
                      {"employee": "self"})
    if not caller.decides_for(profile):
        raise HrError("only for your direct reports: status, employment type and hire date decide pay", "forbidden", 403,
                      {"employee": "not_direct"})


def _pay_changed(since: Optional[date] = None) -> None:
    """The calculated payroll periods that read it become stale (reason `employee`): recalculated before a freeze."""
    from hrapp.apps.hr.payroll.services import employee_changed
    employee_changed(since)


@transaction.atomic
def create(caller: HrCaller, person: Any, body: dict) -> dict:
    """A new employee: the staff.Employee registry row + the HR profile + card + empty sections, together."""
    _need(person, "hr.job_information.edit")
    first, last = _text(body, "firstName"), _text(body, "lastName")
    fields = {k: "required" for k, v in (("firstName", first), ("lastName", last)) if not v}
    if fields:
        raise HrError("first and last name are required", "validation", 400, fields)
    email = _text(body, "email")
    if email and EmployeeProfile.objects.filter(work_email__iexact=email).exists():
        raise HrError("an employee with this e-mail exists", "conflict", 409, {"email": "taken"})
    hired = _date(body.get("joinDate"), "joinDate")
    department = department_named(_text(body, "department"))
    job_title = job_title_named(_text(body, "jobTitle"), department)
    office = office_named(_text(body, "office"))
    manager = find(caller, str(body["managerId"])) if body.get("managerId") not in (None, "") else None
    status = _choice(body.get("status") or EmployeeStatus.ONBOARDING, EmployeeStatus, "status")
    etype = _choice(body.get("employmentType") or EmploymentType.FULLTIME, EmploymentType, "employmentType")
    if status != EmployeeStatus.INACTIVE:          # paid from the hire date (018, third round): the months it reaches
        _pay_changed(hired)
    registry = Employee.objects.create(full_name=f"{first} {last}", position=(job_title.name if job_title else "")[:100],
                                       department=department.key if department else None, start_date=hired, status="active")
    profile = EmployeeProfile.objects.create(employee=registry, first_name=first, last_name=last, work_email=email,
                                             work_phone=_text(body, "workPhone"), handle=_text(body, "handle") or handle_of(f"{first} {last}"), job_title=job_title,
                                             department=department, office=office, manager=manager, employment_type=etype,
                                             status=status, hired_at=hired, legacy_id=body.get("legacyId") or None)
    count = EmployeeCard.objects.count()
    EmployeeCard.objects.create(profile=profile, employee_no=_text(body, "employeeNo") or next_employee_no(),
                                avatar_tint=body.get("avatarTint") or TINTS[count % len(TINTS)])
    PersonalInfo.objects.create(profile=profile, gender=_choice(body.get("gender"), Gender, "gender", nullable=True),
                                birth_date=_date(body.get("birthDate"), "birthDate"), phone=_text(body, "phone"),
                                legal_name=_text(body, "legalName") or f"{first} {last}")
    EmployeeAddress.objects.create(profile=profile)
    if job_title or hired:
        JobTimelineEvent.objects.create(profile=profile, effective_date=hired or today(), job_title=job_title.name if job_title else "",
                                        employment_type=etype, line_manager=manager)
    return record(profile, person)


def handle_of(name: str) -> str:
    compact = re.sub(r"\s+", "", name)
    return f"@{compact[:1].upper()}{compact[1:].lower()}" if compact else ""


SECTION_FIELDS = {
    "hr.job_information.edit": {"firstName", "lastName", "email", "workPhone", "handle", "jobTitle", "department", "office", "managerId", "employmentType", "joinDate", "employeeNo", "accountStatus"},
    "hr.profile_picture.edit": {"avatarUrl", "avatarTint"},
    "hr.personal_info.edit": {"legalName", "gender", "birthDate", "nationality", "maritalStatus", "personalTaxId", "socialInsurance", "healthInsurance", "phone", "personalEmail", "timezone", "birthdayVisibility"},
    "hr.address.edit": {"address"},
    "hr.emergency_contact.edit": {"emergencyContact"},
    "hr.work_schedule.edit": {"workSchedule"},
}


def _unchanged(profile: EmployeeProfile, patch: dict) -> set[str]:
    """The keys of a patch that repeat what the directory already shows everyone (name, e-mail, title…): the UI's forms
    send them along with the fields that did change, and repeating a value needs no permission. Only directory fields:
    a personal field is never compared here, so a refusal tells nothing about its value."""
    card = _rel(profile, "card")
    manager = profile.manager if profile.manager_id else None
    shown = {"firstName": profile.first_name, "lastName": profile.last_name, "email": profile.work_email,
             "workPhone": profile.work_phone, "handle": profile.handle,
             "avatarUrl": profile.avatar_url, "jobTitle": profile.job_title.name if profile.job_title else "",
             "department": profile.department.name if profile.department else "", "office": profile.office.name if profile.office else "",
             "employmentType": profile.employment_type, "joinDate": _iso(profile.hired_at) or "",
             "employeeNo": card.employee_no if card else "", "accountStatus": card.account_status if card else AccountStatus.NEED_INVITATION,
             "avatarTint": card.avatar_tint if card else "green"}
    same = {k for k, v in shown.items() if k in patch and not isinstance(patch[k], (dict, list)) and str(patch[k] or "").strip() == str(v)}
    if "managerId" in patch:
        given = "" if patch["managerId"] is None else str(patch["managerId"]).strip()
        if given in ({str(manager.id), manager.legacy_id or ""} - {""} if manager else {""}):
            same.add("managerId")
    return same


@transaction.atomic
def update(caller: HrCaller, person: Any, ref: str, patch: dict) -> dict:
    """A partial update: each key belongs to a section and needs that section's .edit. Unknown keys are refused."""
    profile = find(caller, ref)
    keys = set(patch) - {"id", "legacyId", "status", "name", "jobTimeline", "contracts", "documents", "payroll"}
    patch = {k: v for k, v in patch.items() if k not in _unchanged(profile, patch)}
    keys &= set(patch)
    for key in keys:
        permission = next((p for p, fields in SECTION_FIELDS.items() if key in fields), None)
        if permission is None:
            raise HrError(f"unknown field {key}", "validation", 400, {key: "unknown"})
        _need(person, permission)
    manba.guard("employee", profile.id, keys)        # what Odoo owns on this person is changed in Odoo (02.12)
    if keys & PAY_FIELDS:                          # status, type and hire date decide pay: never one's own (018)
        _decides_pay(caller, profile)
    if "firstName" in patch:
        profile.first_name = _text(patch, "firstName") or profile.first_name
    if "lastName" in patch:
        profile.last_name = _text(patch, "lastName") or profile.last_name
    if "email" in patch:
        email = _text(patch, "email")
        if email and EmployeeProfile.objects.filter(work_email__iexact=email).exclude(id=profile.id).exists():
            raise HrError("an employee with this e-mail exists", "conflict", 409, {"email": "taken"})
        profile.work_email = email
    if "workPhone" in patch:
        profile.work_phone = _text(patch, "workPhone")
    if "handle" in patch:
        profile.handle = _text(patch, "handle")
    if "avatarUrl" in patch:
        profile.avatar_url = _text(patch, "avatarUrl")
    if "department" in patch:
        profile.department = department_named(_text(patch, "department"))
    if "jobTitle" in patch:
        profile.job_title = job_title_named(_text(patch, "jobTitle"), profile.department)
    if "office" in patch:
        profile.office = office_named(_text(patch, "office"))
    if "managerId" in patch:
        target = patch["managerId"]
        manager = find(caller, str(target)) if target not in (None, "") else None
        if manager and (manager.id == profile.id or profile.id in manager_chain(manager)):
            raise HrError("a manager cannot report to their own report", "validation", 400, {"managerId": "cycle"})
        profile.manager = manager
    type_moved, hire_moved = False, None             # what the calculation reads: which periods it moves
    if "employmentType" in patch:
        etype = _choice(patch["employmentType"], EmploymentType, "employmentType")
        type_moved = etype != profile.employment_type
        profile.employment_type = etype
    if "joinDate" in patch:
        hired = _date(patch["joinDate"], "joinDate")
        if hired != profile.hired_at:                 # seniority, as of each period's end, moves from the earlier date
            hire_moved = min(hired, profile.hired_at) if hired and profile.hired_at else date.min
        profile.hired_at = hired
    if type_moved or hire_moved is not None:
        _pay_changed(None if type_moved or hire_moved == date.min else hire_moved)
    if "workSchedule" in patch:                    # by name or id; the schedules themselves are Settings' (core)
        ws = patch["workSchedule"]
        name = _text(ws, "name") if isinstance(ws, dict) else ("" if ws is None else str(ws).strip())
        found = None
        if isinstance(ws, dict) and str(ws.get("id") or "").isdigit():
            found = WorkSchedule.objects.filter(id=int(ws["id"])).first()
        elif name:
            found = WorkSchedule.objects.filter(name=name).first()
        if found is None and (name or isinstance(ws, dict)):
            raise HrError("unknown work schedule", "validation", 400, {"workSchedule": "choice"})
        profile.work_schedule = found
    profile.save()
    registry = profile.employee
    registry.full_name, registry.position = profile.full_name, (profile.job_title.name if profile.job_title else "")[:100]
    registry.department, registry.start_date = (profile.department.key if profile.department else None), profile.hired_at
    registry.save(update_fields=["full_name", "position", "department", "start_date"])
    if keys & (SECTION_FIELDS["hr.job_information.edit"] | SECTION_FIELDS["hr.profile_picture.edit"]):
        card, _ = EmployeeCard.objects.get_or_create(profile=profile, defaults={"employee_no": next_employee_no()})
        if "employeeNo" in patch and _text(patch, "employeeNo"):
            card.employee_no = _text(patch, "employeeNo")
        if "accountStatus" in patch:
            card.account_status = _choice(patch["accountStatus"], AccountStatus, "accountStatus")
        if "avatarTint" in patch:
            card.avatar_tint = _text(patch, "avatarTint") or card.avatar_tint
        card.save()
    if keys & SECTION_FIELDS["hr.personal_info.edit"]:
        personal, _ = PersonalInfo.objects.get_or_create(profile=profile)
        for key, field in (("legalName", "legal_name"), ("nationality", "nationality"), ("personalTaxId", "personal_tax_id"),
                           ("socialInsurance", "social_insurance"), ("healthInsurance", "health_insurance"), ("phone", "phone"),
                           ("personalEmail", "personal_email"), ("timezone", "timezone")):
            if key in patch:
                setattr(personal, field, _text(patch, key))
        if "gender" in patch:
            personal.gender = _choice(patch["gender"], Gender, "gender", nullable=True)
        if "maritalStatus" in patch:
            personal.marital_status = _choice(patch["maritalStatus"], MaritalStatus, "maritalStatus", nullable=True)
        if "birthDate" in patch:
            personal.birth_date = _date(patch["birthDate"], "birthDate")
        if "birthdayVisibility" in patch:
            personal.birthday_visibility = _choice(patch["birthdayVisibility"], BirthdayVisibility, "birthdayVisibility")
        personal.save()
    if "address" in patch and isinstance(patch["address"], dict):
        address, _ = EmployeeAddress.objects.get_or_create(profile=profile)
        a = patch["address"]
        address.primary, address.country, address.state = _text(a, "primary"), _text(a, "country"), _text(a, "state")
        address.city, address.post_code = _text(a, "city"), _text(a, "postCode")
        address.save()
    if "emergencyContact" in patch and isinstance(patch["emergencyContact"], dict):
        c = patch["emergencyContact"]
        contact = profile.emergency_contacts.first()
        if contact is None:
            EmergencyContact.objects.create(profile=profile, full_name=_text(c, "fullName") or "-", phone=_text(c, "phone"), relation=_text(c, "relation"))
        else:
            contact.full_name, contact.phone = _text(c, "fullName") or contact.full_name, _text(c, "phone")
            contact.relation = _text(c, "relation") or contact.relation
            contact.save()
    return record(find(caller, str(profile.id)), person)


def manager_chain(profile: EmployeeProfile) -> set[int]:
    seen: set[int] = set()
    cur = profile
    while cur.manager_id and cur.manager_id not in seen:
        seen.add(cur.manager_id)
        cur = EmployeeProfile.objects.get(id=cur.manager_id)
    return seen


@transaction.atomic
def set_status(caller: HrCaller, person: Any, ref: str, status: Any) -> dict:
    """The state machine: OFFBOARDING/INACTIVE need hr.offboarding.edit, the rest hr.job_information.edit."""
    profile = find(caller, ref)
    target = _choice(status, EmployeeStatus, "status")
    _need(person, "hr.offboarding.edit" if target in (EmployeeStatus.OFFBOARDING, EmployeeStatus.INACTIVE) else "hr.job_information.edit")
    if target == profile.status:
        return record(profile, person)
    _decides_pay(caller, profile)                              # a status decides who is paid: never one's own
    if target not in STATUS_FLOW.get(profile.status, set()):
        raise HrError(f"cannot go from {profile.status} to {target}", "state", 409, {"status": "transition"})
    _pay_changed()
    profile.status = target
    profile.save(update_fields=["status", "updated_at"])
    registry = profile.employee
    registry.status = "left" if target == EmployeeStatus.INACTIVE else "active"
    registry.end_date = today() if target == EmployeeStatus.INACTIVE else None
    registry.save(update_fields=["status", "end_date"])
    if target == EmployeeStatus.OFFBOARDING:              # leaving: the offboarding checklist starts by itself, once
        from hrapp.apps.hr.documents.vazifalar import on_leaving
        on_leaving(profile, caller)
    return record(profile, person)


@transaction.atomic
def delete(caller: HrCaller, person: Any, ref: str) -> dict:
    """Removes the HR record and the registry row (cascade). Audit keeps only the id."""
    _need(person, "hr.job_information.edit")
    profile = find(caller, ref)
    manba.guard_delete("employee", profile.id)      # one from Odoo: archived there; one archived there may go
    ident = {"id": profile.id, "legacyId": profile.legacy_id}
    # Payroll of a closed month (FROZEN/PAID) is read-only, in the database too (payroll v2): a person paid in one is
    # kept; their status goes to "left" instead. Checked first for a clear answer, the database refusing as the last line.
    from hrapp.apps.hr.payroll.models import PayrollRecord
    closed = ("FROZEN", "PAID")
    if PayrollRecord.objects.filter(employee=profile, period__status__in=closed).exists():
        raise HrError("has payroll of a closed month: set the status to left instead of deleting", "state", 409)
    from django.db import IntegrityError
    if PayrollRecord.objects.filter(employee=profile).exists():
        _pay_changed()                            # an open period's record goes with them: its totals are stale
    try:
        with transaction.atomic():
            profile.employee.delete()             # cascades to the profile and every section
    except IntegrityError:
        raise HrError("has payroll of a closed month: set the status to left instead of deleting", "state", 409)
    return ident


@transaction.atomic
def add_job_event(caller: HrCaller, person: Any, ref: str, body: dict) -> dict:
    _need(person, "hr.job_information.edit")
    profile = find(caller, ref)
    manager = None
    if body.get("lineManagerId") not in (None, ""):
        manager = find(caller, str(body["lineManagerId"]))
    elif _text(body, "lineManager"):
        manager = caller.visible().filter(handle__iexact=_text(body, "lineManager")).first()     # only someone in scope
    # a history line may repeat the current job; one that changes what Odoo owns (title, manager) is Odoo's to make
    current = profile.job_title.name if profile.job_title_id else ""
    moved = {"jobTitle"} if _text(body, "jobTitle") and _text(body, "jobTitle").lower() != current.lower() else set()
    if manager is not None and manager.id != profile.manager_id:
        moved.add("managerId")
    manba.guard("employee", profile.id, moved)
    JobTimelineEvent.objects.create(profile=profile, effective_date=_date(body.get("effectiveDate"), "effectiveDate", True),
                                    job_title=_text(body, "jobTitle"), position_type=_text(body, "positionType"),
                                    employment_type=_choice(body.get("employmentType") or profile.employment_type, EmploymentType, "employmentType"),
                                    line_manager=manager)
    latest = profile.job_events.order_by("-effective_date", "-id").first()
    if latest:                                     # the latest event is the current job
        if latest.employment_type != profile.employment_type:     # the type decides the pay cycle that pays them
            _decides_pay(caller, profile)
            _pay_changed()
        profile.job_title = job_title_named(latest.job_title, profile.department) if latest.job_title else profile.job_title
        profile.employment_type = latest.employment_type
        if latest.line_manager_id:
            profile.manager_id = latest.line_manager_id
        profile.save()
    return record(find(caller, str(profile.id)), person)


@transaction.atomic
def add_contract(caller: HrCaller, person: Any, ref: str, body: dict) -> dict:
    _need(person, "hr.job_information.edit")
    profile = find(caller, ref)
    start, end = _date(body.get("startDate"), "startDate", True), _date(body.get("endDate"), "endDate")
    if end and end < start:
        raise HrError("endDate is before startDate", "validation", 400, {"endDate": "order"})
    EmploymentContract.objects.create(profile=profile, number=_text(body, "number"), name=_text(body, "name"), type=_text(body, "type"),
                                      start_date=start, end_date=end)
    return record(profile, person)


@transaction.atomic
def add_documents(caller: HrCaller, person: Any, ref: str, body: dict) -> dict:
    """Metadata only (name, kind, size): the older JSON door, kept for callers that have no bytes (seeds, agents). Such
    a row has no file behind it (`storage_key` empty) and its download answers 404; the page uploads (`upload_document`)."""
    _need(person, "hr.documents.edit")
    profile = find(caller, ref)
    kind = _choice(body.get("kind") or DocumentKind.PERSONAL, DocumentKind, "kind")
    files = body.get("files") or []
    if not isinstance(files, list) or not files:
        raise HrError("files is a non-empty list", "validation", 400, {"files": "required"})
    uploaded = today()
    for f in files:
        name = _text(f, "name") if isinstance(f, dict) else ""
        if not name:
            raise HrError("every file needs a name", "validation", 400, {"files": "name"})
        try:
            size = max(0, int(f.get("sizeKb") or 0))
        except (TypeError, ValueError):
            raise HrError("sizeKb is a number", "validation", 400, {"files": "sizeKb"}) from None
        EmployeeDocument.objects.create(profile=profile, kind=kind, name=name[:255], size_kb=size, uploaded_at=uploaded)
    return record(profile, person)


def upload_document(caller: HrCaller, person: Any, ref: str, uploaded, kind: Any) -> EmployeeDocument:
    """One real file (multipart `file`, `kind`) for an employee in scope: checked and kept by hrapp/apps/hr/files.py,
    the row's `storage_key` names the bytes. Out of scope: 404 before anything is read."""
    _need(person, "hr.documents.edit")
    profile = find(caller, ref)
    kind = _choice(kind or DocumentKind.PERSONAL, DocumentKind, "kind")
    if uploaded is None:
        raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
    name, _mime, chunks, size, sha = hr_files.read_upload(uploaded)
    with transaction.atomic(using=hr_files.db_of(EmployeeDocument)):
        doc = EmployeeDocument.objects.create(profile=profile, kind=kind, name=name, size_kb=max(1, (size + 1023) // 1024),
                                              uploaded_at=today())
        doc.storage_key = f"emp-{profile.id}-{doc.id}-{sha[:16]}"
        hr_files.keep(doc.storage_key, chunks)
        doc.save(update_fields=["storage_key"])
    return doc


def upload_photo(caller: HrCaller, person: Any, ref: str, uploaded) -> EmployeeProfile:
    """The person's photo (png/jpg ≤ 10 MB, hr/files.py): shown in the cabinet and sent to a candidate this person
    meets at an interview (recruitment/yollash/taklif.py). Replaces the one before; hr.profile_picture.edit, in scope."""
    _need(person, "hr.profile_picture.edit")
    profile = find(caller, ref)
    if uploaded is None:
        raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
    old = profile.photo
    with transaction.atomic(using=hr_files.db_of(EmployeeProfile)):
        profile.photo = hr_files.keep_uploaded_media("image", f"emp{profile.id}", uploaded)
        profile.save(update_fields=["photo", "updated_at"] if _has_updated(profile) else ["photo"])
        if old and old != profile.photo:
            hr_files.forget_later(old, EmployeeProfile)
    return profile


def remove_photo(caller: HrCaller, person: Any, ref: str) -> EmployeeProfile:
    _need(person, "hr.profile_picture.edit")
    profile = find(caller, ref)
    old = profile.photo
    if old:
        with transaction.atomic(using=hr_files.db_of(EmployeeProfile)):
            profile.photo = ""
            profile.save(update_fields=["photo", "updated_at"] if _has_updated(profile) else ["photo"])
            hr_files.forget_later(old, EmployeeProfile)
    return profile


def photo_of(caller: HrCaller, person: Any, ref: str) -> str:
    """The stored photo's name for whoever may see the record (hr.pages) in scope; none: 404."""
    profile = find(caller, ref)
    if not profile.photo:
        raise HrError("no photo", "not_found", 404)
    return profile.photo


def _has_updated(profile: EmployeeProfile) -> bool:
    return any(f.name == "updated_at" for f in profile._meta.concrete_fields)


def _document(profile: EmployeeProfile, document_ref: str) -> EmployeeDocument:
    qs = profile.documents.all()
    doc = qs.filter(id=int(document_ref)).first() if str(document_ref).isdigit() else qs.filter(legacy_id=str(document_ref)).first()
    if doc is None:
        raise HrError("document not found", "not_found", 404)
    return doc


def document_file(caller: HrCaller, person: Any, ref: str, document_ref: str):
    """(path, name) of a document's bytes for whoever may see the record's documents (hr.documents.view) in scope; the
    rest — out of scope, no permission, a metadata-only row — is 404."""
    if not can(person, "hr.documents.view"):
        raise HrError("document not found", "not_found", 404)
    doc = _document(find(caller, ref), document_ref)
    return hr_files.path_of(doc.storage_key), doc


@transaction.atomic
def remove_document(caller: HrCaller, person: Any, ref: str, document_ref: str) -> dict:
    _need(person, "hr.documents.edit")
    profile = find(caller, ref)
    doc = _document(profile, document_ref)
    stored = doc.storage_key
    doc.delete()
    hr_files.forget_later(stored, EmployeeDocument)
    return record(profile, person)
