"""/api/hr/* — the organisation core (Settings → Company, Offices, Departments, Job titles, Work schedules) and the
aggregate numbers of Home and Reports. Owned by the ui agent; mounted by the coordinator in `core_urls.py`.

URL names the coordinator is asked to mount (paths relative to /api/hr/):

    path("company",                      core_views.company,          name="hr_company")            GET
    path("company/change",               core_views.company_change,   name="hr_company_change")     POST
    path("departments",                  core_views.departments,      name="hr_departments")        GET
    path("departments/<str:action>",     core_views.departments_act,  name="hr_departments_act")    POST create|change|remove
    path("offices",                      core_views.offices,          name="hr_offices")            GET
    path("offices/<str:action>",         core_views.offices_act,      name="hr_offices_act")        POST create|change|remove|headquarters
    path("job-titles",                   core_views.job_titles,       name="hr_job_titles")         GET ?search=
    path("job-titles/<str:action>",      core_views.job_titles_act,   name="hr_job_titles_act")     POST create|change|remove
    path("work-schedules",               core_views.work_schedules,   name="hr_work_schedules")     GET ?search=
    path("work-schedules/<str:action>",  core_views.work_schedules_act, name="hr_work_schedules_act") POST create|change|remove|default
    path("home/<str:block>",             core_views.home,             name="hr_home")               GET summary|kpis|headcount|performance|employees
    path("reports/<str:name>",           core_views.report,           name="hr_report")             GET summary|employee-profiles|resignations|time-off-balances|time-off-schedule|pipeline

Permissions: `hr.settings.view` reads, `hr.settings.edit` writes (company, offices, departments, job titles, schedules);
Home needs `hr.pages`, Reports `hr.reports.view`. Every write is audited `hr.core.<entity>_<event>` with ids only.

The core models are the coordinator's (`core/models.py`) and are narrower than the former mock UI: a department's
parent, an office's country/active flag/contacts, the company's overview and a schedule's default/active flags have no
column yet, so they are answered as constants and listed under "Coordinator requests" in the ui agent's report. Those
optional columns (Department.parent, Office.country/active/contact_number/contact_email, CompanyProfile.overview) are
read and written as soon as the model has them (`_has`), so adding one needs no change here. Aggregates import other modules' models lazily inside functions so a
module that is not integrated yet costs a zero, never an ImportError.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any, Callable, Optional

from django.core.exceptions import FieldDoesNotExist
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.core.middleware import accepts_upload
from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.access import HrError, hr_caller, refused
from hrapp.apps.hr.core.models import (CompanyProfile, Department, EmployeeProfile, EmployeeStatus, JobTitle, Office,
                                          WorkSchedule)
from hrapp.apps.hr.tuzilma import manba

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]   # ISO 1..7


# ----------------------------------------------------------------------------------------------- helpers

def _has(model, name: str) -> bool:
    """Whether the coordinator's model has this optional column yet (see the module's note)."""
    try:
        model._meta.get_field(name)
        return True
    except FieldDoesNotExist:
        return False


def _text(body: dict, key: str, required: bool = False, default: str = "", limit: int = 400) -> str:
    value = body.get(key, None)
    if value is None or value == "":
        if required:
            raise HrError("required", "validation", 400, {key: "required"})
        return default
    if not isinstance(value, str):
        raise HrError("must be text", "validation", 400, {key: "text"})
    value = value.strip()
    if len(value) > limit:
        raise HrError("too long", "validation", 400, {key: f"at most {limit} characters"})
    return value


def _id(body: dict) -> int:
    try:
        return int(body.get("id"))
    except (TypeError, ValueError):
        raise HrError("id required", "validation", 400, {"id": "required"}) from None


def _row(model, pk: int):
    found = model.objects.filter(pk=pk).first()
    if found is None:
        raise HrError("not found", "not_found", 404)
    return found


def _key(name: str, fallback: str) -> str:
    """A department key from its name: ascii letters, digits, '-' and '_' (matches company.yaml department ids)."""
    out = []
    for ch in name.lower().replace("'", "").replace("‘", "").replace("’", ""):
        if ch.isascii() and (ch.isalnum() or ch in "-_"):
            out.append(ch)
        elif ch in " /.":
            out.append("-")
    key = "".join(out).strip("-")[:40]
    if not key or not key[0].isalpha():
        key = fallback
    return key


def _time(body: dict, key: str, default: time) -> time:
    raw = body.get(key)
    if raw in (None, ""):
        return default
    try:
        hours, minutes = str(raw).split(":")[:2]
        return time(int(hours), int(minutes))
    except (ValueError, TypeError):
        raise HrError("bad time", "validation", 400, {key: "HH:MM"}) from None


def _act(request: HttpRequest, action: str, table: dict[str, Callable[[HttpRequest, dict], dict]]) -> HttpResponse:
    handler = table.get(action)
    if handler is None:
        return answer({"error": "not found", "code": "not_found"}, 404)
    try:
        body = json_body(request)
        with transaction.atomic(using=Department.objects.db):
            return answer(handler(request, body))
    except BodyError as exc:
        return answer({"error": str(exc), "code": "body"}, 400)
    except IntegrityError:
        return answer({"error": "already exists", "code": "conflict"}, 409)
    except HrError as exc:
        return refused(exc)


# ----------------------------------------------------------------------------------------------- company

def _company_row() -> CompanyProfile:
    row = CompanyProfile.objects.order_by("id").first()
    if row is None:
        row = CompanyProfile.objects.create(name="")
    return row


def _company(row: CompanyProfile) -> dict:
    phone = row.phone or ""
    code, number = ("+998", phone)
    if phone.startswith("+"):
        for known in ("+998", "+62", "+44", "+65", "+1"):
            if phone.startswith(known):
                code, number = known, phone[len(known):].strip()
                break
    return {"id": "company", "name": row.name, "legalName": row.legal_name, "taxId": row.tax_id, "website": row.website,
            "phoneCode": code, "phone": number, "email": row.email, "overview": getattr(row, "overview", ""),
            "currency": row.currency}


@methods("GET")
@requires("hr.settings.view")
def company(request: HttpRequest) -> HttpResponse:
    return answer(_company(_company_row()))


@methods("POST")
@requires("hr.settings.edit")
def company_change(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
        row = _company_row()
        for field, key in (("name", "name"), ("legal_name", "legalName"), ("tax_id", "taxId"), ("website", "website"),
                           ("email", "email")):
            if key in body:
                setattr(row, field, _text(body, key))
        if "phone" in body or "phoneCode" in body:
            row.phone = (_text(body, "phoneCode", default="+998", limit=6) + _text(body, "phone", limit=32)).strip()
        if "currency" in body:
            row.currency = _text(body, "currency", default="UZS", limit=3).upper() or "UZS"
        if "overview" in body and _has(CompanyProfile, "overview"):
            row.overview = _text(body, "overview", limit=1000)
        row.save()
        audit_change(request, request.person, "hr.core.company_changed", id=row.id)
        return answer(_company(row))
    except BodyError as exc:
        return answer({"error": str(exc), "code": "body"}, 400)
    except HrError as exc:
        return refused(exc)


# ----------------------------------------------------------------------------------------------- departments

def _department(row: Department, heads: Optional[dict] = None, mark: Optional[dict] = None) -> dict:
    return {"id": row.id, "legacyId": row.legacy_id, "key": row.key, "name": row.name, "description": row.description,
            "parentId": getattr(row, "parent_id", None), "headId": row.head_id, "employees": (heads or {}).get(row.id, 0),
            **(mark if mark is not None else manba.mark("department", row.id))}


def _changed(body: dict, current: dict) -> set:
    """The keys of a form that change something (the pages send the whole form: an unchanged Odoo field is not a change)."""
    def norm(v: Any) -> str:
        return "" if v is None else str(v).strip()
    return {k for k, v in current.items() if k in body and norm(body[k]) != norm(v)}


@methods("GET")
@requires("hr.settings.view")
def departments(request: HttpRequest) -> HttpResponse:
    counts = dict(EmployeeProfile.objects.values_list("department_id").annotate(n=Count("id")).values_list("department_id", "n"))
    rows = list(Department.objects.all())
    marks = manba.marks("department", [r.id for r in rows])
    return answer({"items": [_department(row, counts, marks[row.id]) for row in rows]})


def _ref(body: dict, key: str) -> Optional[int]:
    """An optional id of another row: None, "" → None; anything but a whole number → 400."""
    raw = body.get(key)
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise HrError("bad id", "validation", 400, {key: "id"}) from None


def _department_parent(row: Department, body: dict) -> None:
    """The parent, once the model has it; never the department itself or one below it."""
    if "parentId" not in body or not _has(Department, "parent"):
        return
    parent = _ref(body, "parentId")
    seen, step = set(), parent
    while step is not None and step not in seen:
        if row.pk is not None and step == row.pk:
            raise HrError("a department cannot be under itself", "validation", 400, {"parentId": "cycle"})
        seen.add(step)
        step = Department.objects.filter(pk=step).values_list("parent_id", flat=True).first()
    row.parent_id = parent


def _department_create(request: HttpRequest, body: dict) -> dict:
    name = _text(body, "name", required=True, limit=120)
    key = _text(body, "key", limit=41) or _key(name, f"dep-{Department.objects.count() + 1}")
    row = Department(name=name, key=key, description=_text(body, "description", limit=1000))
    _department_parent(row, body)
    row.save()
    audit_change(request, request.person, "hr.core.department_created", id=row.id)
    return _department(row)


def _department_change(request: HttpRequest, body: dict) -> dict:
    row = _row(Department, _id(body))
    manba.guard("department", row.id, _changed(body, {"name": row.name, "parentId": row.parent_id, "headId": row.head_id}))
    if "name" in body:
        row.name = _text(body, "name", required=True, limit=120)
    if "description" in body:
        row.description = _text(body, "description", limit=1000)
    if "headId" in body:
        row.head_id = _ref(body, "headId")
    _department_parent(row, body)
    row.save()
    audit_change(request, request.person, "hr.core.department_changed", id=row.id)
    return _department(row)


def _department_remove(request: HttpRequest, body: dict) -> dict:
    row = _row(Department, _id(body))
    manba.guard_delete("department", row.id)
    audit_change(request, request.person, "hr.core.department_removed", id=row.id)
    if _has(Department, "parent"):                              # its children move up to its own parent
        Department.objects.filter(parent_id=row.id).update(parent_id=row.parent_id)
    row.delete()
    return {"ok": True}


@methods("POST")
@requires("hr.settings.edit")
def departments_act(request: HttpRequest, action: str) -> HttpResponse:
    return _act(request, action, {"create": _department_create, "change": _department_change, "remove": _department_remove})


# ----------------------------------------------------------------------------------------------- offices

_NO_GEO = object()


def _office(row: Office, counts: Optional[dict] = None, geo: Any = _NO_GEO, mark: Optional[dict] = None) -> dict:
    if geo is _NO_GEO:
        from hrapp.apps.hr.attendance.services import location_json, office_location
        place = office_location(row)
        geo = location_json(place) if place else None
    return {"id": row.id, "legacyId": row.legacy_id, "name": row.name, "address": row.address, "city": row.city,
            "country": getattr(row, "country", "") or row.city, "timezone": row.timezone, "isHq": row.is_headquarters,
            "active": getattr(row, "active", True), "employees": (counts or {}).get(row.id, 0),
            "contactNumber": getattr(row, "contact_number", ""), "contactEmail": getattr(row, "contact_email", ""),
            "directions": row.directions, "hasImage": bool(row.guide_image), "hasVideo": bool(row.guide_video),
            "geo": geo, **(mark if mark is not None else manba.mark("office", row.id))}


def _office_places() -> tuple[dict, dict]:
    """The live attendance places by office id and, untied ones, by name (the first of each, as office_location)."""
    from hrapp.apps.hr.attendance.models import AttendanceLocation
    from hrapp.apps.hr.attendance.services import location_json
    by_id: dict = {}
    by_name: dict = {}
    for place in AttendanceLocation.objects.filter(deleted_at__isnull=True).order_by("id"):
        if place.office_id is not None:
            by_id.setdefault(place.office_id, location_json(place))
        else:
            by_name.setdefault(place.name, location_json(place))
    return by_id, by_name


@methods("GET")
@requires("hr.settings.view")
def offices(request: HttpRequest) -> HttpResponse:
    counts = dict(EmployeeProfile.objects.values_list("office_id").annotate(n=Count("id")).values_list("office_id", "n"))
    by_id, by_name = _office_places()
    rows = list(Office.objects.all())
    marks = manba.marks("office", [r.id for r in rows])
    return answer({"items": [_office(row, counts, by_id.get(row.id) or by_name.get(row.name), marks[row.id]) for row in rows]})


def _office_geo(row: Office, body: dict) -> None:
    """`geo` in the office's form: its geofence (address, radius, point, devices, policy) saved with the office, in the
    same attendance place the Davomat panel edits. Absent or null: the place is left as it is."""
    geo = body.get("geo")
    if geo is None:
        return
    from hrapp.apps.hr.attendance.services import save_office_location
    saved = save_office_location(row, geo)
    if saved.get("address") and not row.address:
        row.address = saved["address"][:400]
        row.save(update_fields=["address", "updated_at"])


def _office_fields(row: Office, body: dict) -> None:
    if "name" in body:
        row.name = _text(body, "name", required=True, limit=120)
    if "address" in body:
        row.address = _text(body, "address", limit=400)
    if "city" in body or "country" in body:
        row.city = _text(body, "city", limit=120) or _text(body, "country", limit=120)
    if "timezone" in body:
        row.timezone = _text(body, "timezone", default="Asia/Tashkent", limit=80)
    for column, key, limit in (("country", "country", 120), ("contact_number", "contactNumber", 32), ("contact_email", "contactEmail", 200)):
        if key in body and _has(Office, column):
            setattr(row, column, _text(body, key, limit=limit))
    if "active" in body and _has(Office, "active"):
        row.active = bool(body["active"])
    if "directions" in body:                    # how to get there: sent to a candidate invited here (yollash/taklif.py)
        row.directions = _text(body, "directions", limit=3500)


def _office_create(request: HttpRequest, body: dict) -> dict:
    row = Office(name=_text(body, "name", required=True, limit=120), is_headquarters=bool(body.get("isHq", False)))
    _office_fields(row, body)
    row.save()
    if row.is_headquarters:
        Office.objects.exclude(pk=row.pk).update(is_headquarters=False)
    _office_geo(row, body)
    audit_change(request, request.person, "hr.core.office_created", id=row.id)
    return _office(row)


def _office_change(request: HttpRequest, body: dict) -> dict:
    row = _row(Office, _id(body))
    manba.guard("office", row.id, _changed(body, {"name": row.name}))   # the address, the way, the map stay HR's
    before = row.name
    _office_fields(row, body)
    row.save()
    if row.name != before:                 # its attendance places carry its name (clock-in and the panel match by it)
        from hrapp.apps.hr.attendance.models import AttendanceLocation
        AttendanceLocation.objects.filter(deleted_at__isnull=True, name=before).filter(
            Q(office_id=row.id) | Q(office__isnull=True)).update(name=row.name, office_id=row.id)
    _office_geo(row, body)
    audit_change(request, request.person, "hr.core.office_changed", id=row.id)
    return _office(row)


def _office_remove(request: HttpRequest, body: dict) -> dict:
    row = _row(Office, _id(body))
    manba.guard_delete("office", row.id)
    audit_change(request, request.person, "hr.core.office_removed", id=row.id)
    row.delete()
    return {"ok": True}


def _office_headquarters(request: HttpRequest, body: dict) -> dict:
    row = _row(Office, _id(body))
    Office.objects.exclude(pk=row.pk).update(is_headquarters=False)
    Office.objects.filter(pk=row.pk).update(is_headquarters=True)
    audit_change(request, request.person, "hr.core.office_headquarters", id=row.id)
    return {"ok": True}


@methods("POST")
@requires("hr.settings.edit")
def offices_act(request: HttpRequest, action: str) -> HttpResponse:
    return _act(request, action, {"create": _office_create, "change": _office_change, "remove": _office_remove,
                                  "headquarters": _office_headquarters})


# ------------------------------------------------------------------ an office's way: picture and video (2026-11-27)
# Sent to a candidate invited to an interview here (recruitment/yollash/taklif.py): a picture (png/jpg ≤ 10 MB) and a
# video (mp4 ≤ 50 MB), kept by hr/files.py. GET shows one (hr.settings.view); POST …/upload and …/remove change it.
MEDIA_FIELD = {"image": "guide_image", "video": "guide_video"}


@methods("GET")
@requires("hr.settings.view")
def office_media(request: HttpRequest, pk: int, kind: str) -> HttpResponse:
    try:
        row = _row(Office, pk)
        stored = getattr(row, MEDIA_FIELD[kind], "") if kind in MEDIA_FIELD else ""
        if not stored:
            raise HrError("no file", "not_found", 404)
        return hr_files.media_response(stored)
    except HrError as exc:
        return refused(exc)


def keep_office_media(row: Office, kind: str, stored: str) -> None:
    """The office's picture or video set to a stored file (the bytes before it removed after the commit)."""
    column = MEDIA_FIELD[kind]
    old = getattr(row, column, "")
    setattr(row, column, stored)
    row.save(update_fields=[column, "updated_at"] if _has(Office, "updated_at") else [column])
    if old and old != stored:
        hr_files.forget_later(old, Office)


@methods("POST")
@requires("hr.settings.edit")
@accepts_upload(hr_files.VIDEO_UPLOAD_LIMIT)
def office_media_upload(request: HttpRequest, pk: int, kind: str) -> HttpResponse:
    if kind not in MEDIA_FIELD:
        return answer({"error": "not found", "code": "not_found"}, 404)
    uploaded = request.FILES.get("file")
    try:
        if uploaded is None:
            raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
        with transaction.atomic(using=hr_files.db_of(Office)):
            row = _row(Office, pk)
            keep_office_media(row, kind, hr_files.keep_uploaded_media(kind, f"office{row.id}", uploaded))
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, f"hr.core.office_{kind}_uploaded", id=row.id)
    return answer(_office(row))


@methods("POST")
@requires("hr.settings.edit")
def office_media_remove(request: HttpRequest, pk: int, kind: str) -> HttpResponse:
    if kind not in MEDIA_FIELD:
        return answer({"error": "not found", "code": "not_found"}, 404)
    try:
        with transaction.atomic(using=hr_files.db_of(Office)):
            row = _row(Office, pk)
            keep_office_media(row, kind, "")
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, f"hr.core.office_{kind}_removed", id=row.id)
    return answer(_office(row))


# ----------------------------------------------------------------------------------------------- job titles

def _job_title(row: JobTitle, counts: Optional[dict] = None, mark: Optional[dict] = None) -> dict:
    return {"id": row.id, "legacyId": row.legacy_id, "title": row.name, "departmentId": row.department_id,
            "employees": (counts or {}).get(row.id, 0), "active": True,
            **(mark if mark is not None else manba.mark("job_title", row.id))}


@methods("GET")
@requires("hr.settings.view")
def job_titles(request: HttpRequest) -> HttpResponse:
    rows = JobTitle.objects.all()
    search = (request.GET.get("search") or "").strip()
    if search:
        rows = rows.filter(name__icontains=search)
    counts = dict(EmployeeProfile.objects.values_list("job_title_id").annotate(n=Count("id")).values_list("job_title_id", "n"))
    rows = list(rows)
    marks = manba.marks("job_title", [r.id for r in rows])
    return answer({"items": [_job_title(row, counts, marks[row.id]) for row in rows]})


def _job_title_create(request: HttpRequest, body: dict) -> dict:
    row = JobTitle.objects.create(name=_text(body, "title", required=True, limit=120),
                                  department_id=_ref(body, "departmentId"))
    audit_change(request, request.person, "hr.core.job_title_created", id=row.id)
    return _job_title(row)


def _job_title_change(request: HttpRequest, body: dict) -> dict:
    row = _row(JobTitle, _id(body))
    manba.guard("job_title", row.id, _changed(body, {"title": row.name, "departmentId": row.department_id}))
    if "title" in body:
        row.name = _text(body, "title", required=True, limit=120)
    if "departmentId" in body:
        row.department_id = _ref(body, "departmentId")
    row.save()
    audit_change(request, request.person, "hr.core.job_title_changed", id=row.id)
    return _job_title(row)


def _job_title_remove(request: HttpRequest, body: dict) -> dict:
    row = _row(JobTitle, _id(body))
    manba.guard_delete("job_title", row.id)
    audit_change(request, request.person, "hr.core.job_title_removed", id=row.id)
    row.delete()
    return {"ok": True}


@methods("POST")
@requires("hr.settings.edit")
def job_titles_act(request: HttpRequest, action: str) -> HttpResponse:
    return _act(request, action, {"create": _job_title_create, "change": _job_title_change, "remove": _job_title_remove})


# ----------------------------------------------------------------------------------------------- work schedules

def _minutes(start: time, end: time, break_minutes: int) -> int:
    span = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    if span <= 0:
        span += 24 * 60
    return max(span - break_minutes, 0)


def _schedule(row: WorkSchedule, default_id: Optional[int]) -> dict:
    off = {int(d) for d in (row.days_off or []) if str(d).isdigit()}
    minutes = _minutes(row.start_time, row.end_time, row.break_minutes)
    days = [{"day": name, "enabled": (i + 1) not in off, "minutes": minutes if (i + 1) not in off else 0,
             "start": row.start_time.strftime("%H:%M"), "end": row.end_time.strftime("%H:%M")} for i, name in enumerate(WEEKDAYS)]
    return {"id": row.id, "legacyId": row.legacy_id, "name": row.name, "isDefault": row.id == default_id, "active": True,
            "effectiveFrom": row.created_at.date().isoformat() if row.created_at else "", "standardMinutesPerDay": minutes,
            "type": "clock", "days": days, "breakMinutes": row.break_minutes}


def _default_schedule_id() -> Optional[int]:
    """The schedule most employees are on, else the first one made (no column for it yet: coordinator request)."""
    top = (EmployeeProfile.objects.exclude(work_schedule=None).values("work_schedule_id").annotate(n=Count("id"))
           .order_by("-n", "work_schedule_id").first())
    if top:
        return top["work_schedule_id"]
    first = WorkSchedule.objects.order_by("id").values_list("id", flat=True).first()
    return first


@methods("GET")
@requires("hr.settings.view")
def work_schedules(request: HttpRequest) -> HttpResponse:
    rows = WorkSchedule.objects.all()
    search = (request.GET.get("search") or "").strip()
    if search:
        rows = rows.filter(name__icontains=search)
    default_id = _default_schedule_id()
    return answer({"items": [_schedule(row, default_id) for row in rows]})


def _schedule_fields(row: WorkSchedule, body: dict) -> None:
    if "name" in body:
        row.name = _text(body, "name", required=True, limit=120)
    days = body.get("days")
    if isinstance(days, list) and days:
        enabled = [d for d in days if isinstance(d, dict) and d.get("enabled")]
        off = [i + 1 for i, d in enumerate(days[:7]) if not (isinstance(d, dict) and d.get("enabled"))]
        row.days_off = off
        if enabled:
            first = enabled[0]
            row.start_time = _time(first, "start", row.start_time or time(9, 0))
            if first.get("end") in (None, "") and isinstance(first.get("minutes"), int) and 0 < first["minutes"] <= 16 * 60:
                # a duration-based day ("7 hours") has no clock times: the day ends that long after its start, plus the break
                pause = body.get("breakMinutes", row.break_minutes)
                last = row.start_time.hour * 60 + row.start_time.minute + first["minutes"] + (pause if isinstance(pause, int) else 60)
                row.end_time = time(last // 60 % 24, last % 60)
            else:
                row.end_time = _time(first, "end", row.end_time or time(18, 0))
    else:
        row.start_time = _time(body, "startTime", row.start_time or time(9, 0))
        row.end_time = _time(body, "endTime", row.end_time or time(18, 0))
        if "daysOff" in body and isinstance(body["daysOff"], list):
            row.days_off = [int(d) for d in body["daysOff"] if str(d).isdigit() and 1 <= int(d) <= 7]
    if "breakMinutes" in body:
        try:
            row.break_minutes = max(0, min(int(body["breakMinutes"]), 480))
        except (TypeError, ValueError):
            raise HrError("bad minutes", "validation", 400, {"breakMinutes": "number"}) from None


def _schedule_create(request: HttpRequest, body: dict) -> dict:
    row = WorkSchedule(name="", start_time=time(9, 0), end_time=time(18, 0), days_off=[6, 7])
    _schedule_fields(row, body)
    if not row.name:
        raise HrError("required", "validation", 400, {"name": "required"})
    row.save()
    audit_change(request, request.person, "hr.core.schedule_created", id=row.id)
    return _schedule(row, _default_schedule_id())


def _schedule_change(request: HttpRequest, body: dict) -> dict:
    row = _row(WorkSchedule, _id(body))
    _schedule_fields(row, body)
    row.save()
    audit_change(request, request.person, "hr.core.schedule_changed", id=row.id)
    return _schedule(row, _default_schedule_id())


def _schedule_remove(request: HttpRequest, body: dict) -> dict:
    row = _row(WorkSchedule, _id(body))
    audit_change(request, request.person, "hr.core.schedule_removed", id=row.id)
    row.delete()
    return {"ok": True}


def _schedule_default(request: HttpRequest, body: dict) -> dict:
    """Puts every employee without a schedule on this one (the only way to say "default" without a column)."""
    row = _row(WorkSchedule, _id(body))
    EmployeeProfile.objects.filter(work_schedule=None).update(work_schedule=row)
    audit_change(request, request.person, "hr.core.schedule_default", id=row.id)
    return {"ok": True, "isDefault": _default_schedule_id() == row.id}


@methods("POST")
@requires("hr.settings.edit")
def work_schedules_act(request: HttpRequest, action: str) -> HttpResponse:
    return _act(request, action, {"create": _schedule_create, "change": _schedule_change, "remove": _schedule_remove,
                                  "default": _schedule_default})


# ----------------------------------------------------------------------------------------------- aggregates
# Home and Reports read the core models only. A number that lives in another module is answered as the empty value and
# named in "dependsOn" (the module that will supply it at integration), never guessed.

STATUS_UI = {EmployeeStatus.ACTIVE: "ACTIVE", EmployeeStatus.ONBOARDING: "ON_BOARDING", EmployeeStatus.PROBATION: "PROBATION",
             EmployeeStatus.ON_LEAVE: "ON_LEAVE", EmployeeStatus.OFFBOARDING: "ACTIVE"}      # the UI's four states
TYPE_UI = {"FULLTIME": "Fulltime", "PARTTIME": "Parttime", "CONTRACTOR": "Contractor"}
RANGE_MONTHS = {"3m": 3, "7m": 7, "12m": 12}


def _today() -> date:
    try:
        from hrapp.runtime.clock import company_date
        return company_date()
    except Exception:  # noqa: BLE001 — no company clock in this process
        from django.utils import timezone
        return timezone.localdate()


def _count(dotted: str, **filters: Any) -> int:
    """Rows of another module's model, or 0 when that module is not integrated yet (lazy import)."""
    try:
        from django.apps import apps
        model = apps.get_model("hr", dotted)
        return model.objects.filter(**filters).count()
    except Exception:  # noqa: BLE001 — model absent, field unknown or table missing
        return 0


def _applicants() -> int:
    """People who applied: every candidate but the outbound reserve — the people the recruiter FOUND in Telegram groups
    and on hh (not on a vacancy, origin TELEGRAM/HH) never applied (the owner's e2e 18.11: «65 arizalar» counted 56 of
    them). They are counted on the Rezerv page, under the vacancy they were found for."""
    try:
        from django.apps import apps
        from django.db.models import Q
        model = apps.get_model("hr", "Candidate")
        return model.objects.exclude(Q(job__isnull=True) & Q(card__origin__in=["TELEGRAM", "HH"])).count()
    except Exception:  # noqa: BLE001 — the recruitment module absent
        return 0


def _period_start(today: date, period: str) -> Optional[date]:
    if period in ("week", "7d"):
        return today - timedelta(days=7)
    if period in ("quarter", "90d"):
        return today - timedelta(days=90)
    if period in ("year", "365d"):
        return today - timedelta(days=365)
    if period == "all":
        return None
    return today - timedelta(days=30)


def _staff():
    """Everyone still on the staff (INACTIVE = left)."""
    return EmployeeProfile.objects.exclude(status=EmployeeStatus.INACTIVE)


def _percent(now: int, before: int) -> float:
    if before <= 0:
        return 100.0 if now > 0 else 0.0
    return round((now - before) / before * 100, 1)


def _home_summary(request: HttpRequest) -> dict:
    """Headcount by department and status, new hires and leavers in the period, turnover; zeros where a module is absent."""
    today = _today()
    since = _period_start(today, (request.GET.get("period") or "month").lower()) or date(2000, 1, 1)
    everyone = EmployeeProfile.objects.all()
    total = everyone.count()
    active = everyone.filter(status=EmployeeStatus.ACTIVE).count()
    by_status = {row["status"]: row["n"] for row in everyone.values("status").annotate(n=Count("id"))}
    by_department = [{"id": row["department_id"], "name": row["department__name"] or "—", "count": row["n"]}
                     for row in everyone.values("department_id", "department__name").annotate(n=Count("id")).order_by("-n")]
    new_hires = everyone.filter(hired_at__gte=since).count()
    leavers = everyone.filter(status=EmployeeStatus.INACTIVE, updated_at__date__gte=since).count()
    turnover = round(leavers / total * 100, 1) if total else 0.0
    return {"asOf": today.isoformat(), "since": since.isoformat(), "total": total, "active": active,
            "byStatus": by_status, "byDepartment": by_department, "newHires": new_hires, "leavers": leavers,
            "turnoverPercent": turnover,
            "onboarding": by_status.get(EmployeeStatus.ONBOARDING, 0),
            "offboarding": by_status.get(EmployeeStatus.OFFBOARDING, 0),
            "onLeave": by_status.get(EmployeeStatus.ON_LEAVE, 0),
            "pendingTimeOff": _count("TimeOffRequest", status="PENDING"),
            "openJobs": _count("JobPosting", status="OPEN")}


def _home_kpis(request: HttpRequest) -> dict:
    """The four tiles: staff now, applicants, joined and left in the last 30 days, each against the 30 days before.
    "Left" = INACTIVE records by the day they last changed (the leaving date itself is the employees module's);
    applicants are the recruitment module's."""
    today = _today()
    month, before = today - timedelta(days=30), today - timedelta(days=60)
    total = _staff().count()
    joined = _staff().filter(hired_at__gt=month).count()
    joined_before = _staff().filter(hired_at__gt=before, hired_at__lte=month).count()
    gone = EmployeeProfile.objects.filter(status=EmployeeStatus.INACTIVE)
    left = gone.filter(updated_at__date__gt=month).count()
    left_before = gone.filter(updated_at__date__gt=before, updated_at__date__lte=month).count()
    applicants = _applicants()

    def tile(key: str, value: int, delta: float, more_is_good: bool = True) -> dict:
        up = delta >= 0
        return {"id": key, "value": value, "deltaPercent": abs(delta), "trend": "up" if up else "down",
                "sentiment": "good" if up == more_is_good else "bad"}

    return {"asOf": today.isoformat(),
            "items": [tile("total", total, _percent(total, total - joined + left)),
                      tile("applicants", applicants, 0.0),
                      tile("new", joined, _percent(joined, joined_before)),
                      tile("resigned", left, _percent(left, left_before), more_is_good=False)],
            "dependsOn": {"applicants": "recruitment", "resigned": "employees (offboarding dates)"}}


def _home_headcount(request: HttpRequest) -> dict:
    """The donut: people joining (ONBOARDING), leaving (OFFBOARDING) and everyone else on the staff; for "year" and
    "month" only those hired in that period."""
    period = (request.GET.get("period") or "all").lower()
    if period not in ("all", "year", "month"):
        raise HrError("unknown period", "validation", 400, {"period": "all | year | month"})
    people = _staff()
    since = _period_start(_today(), period)
    if since is not None:
        people = people.filter(hired_at__gte=since)
    counts = {row["status"]: row["n"] for row in people.values("status").annotate(n=Count("id"))}
    joining, leaving = counts.get(EmployeeStatus.ONBOARDING, 0), counts.get(EmployeeStatus.OFFBOARDING, 0)
    total = sum(counts.values())
    return {"period": period, "total": total,
            "segments": [{"segment": "others", "value": total - joining - leaving},
                         {"segment": "onboarding", "value": joining},
                         {"segment": "offboarding", "value": leaving}]}


def _home_performance(request: HttpRequest) -> dict:
    """Team performance by month (project / product): no HR table holds these numbers, so the months come back empty."""
    months = RANGE_MONTHS.get((request.GET.get("range") or "7m").lower())
    if months is None:
        raise HrError("unknown range", "validation", 400, {"range": "3m | 7m | 12m"})
    today = _today()
    year, month, items = today.year, today.month, []
    for _ in range(months):
        items.append({"id": f"pp-{year}-{month:02d}", "monthStart": date(year, month, 1).isoformat(), "project": 0, "product": 0})
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return {"items": list(reversed(items)), "dependsOn": {"project": "no source yet", "product": "no source yet"}}


def _person(e: EmployeeProfile) -> dict:
    """What a list shows of one person: work data only (nothing personal: no phone, birth date or gender)."""
    return {"id": e.id, "legacyId": e.legacy_id, "name": e.full_name, "email": e.work_email,
            "jobTitle": e.job_title.name if e.job_title else "", "department": e.department.name if e.department else "",
            "office": e.office.name if e.office else "", "status": STATUS_UI.get(e.status, "ACTIVE"),
            "employmentType": TYPE_UI.get(e.employment_type, "Fulltime"), "managerId": e.manager_id,
            "managerName": e.manager.full_name if e.manager else None,
            "joinDate": e.hired_at.isoformat() if e.hired_at else None}


def _people(request: HttpRequest):
    """The staff the caller may see (ALL / TEAM / SELF), with what `_person` reads."""
    visible = hr_caller(request).visible().exclude(status=EmployeeStatus.INACTIVE)
    return visible.select_related("department", "office", "job_title", "manager")


def _home_employees(request: HttpRequest) -> dict:
    return {"items": [_person(e) for e in _people(request)]}


HOME = {"summary": _home_summary, "kpis": _home_kpis, "headcount": _home_headcount, "performance": _home_performance,
        "employees": _home_employees}


@methods("GET")
@requires("hr.pages")
def home(request: HttpRequest, block: str) -> HttpResponse:
    """One block of the Home page. The counts are the whole company's (no names); the employee list is the caller's scope."""
    handler = HOME.get(block)
    if handler is None:
        return answer({"error": "not found", "code": "not_found"}, 404)
    try:
        return answer(handler(request))
    except HrError as exc:
        return refused(exc)


def _report_summary(request: HttpRequest) -> dict:
    """The Reports page's numbers: headcount, joining/leaving; each other module's number is 0 until it is integrated."""
    people = _people(request)
    return {"asOf": _today().isoformat(), "headcount": people.count(),
            "onboarding": people.filter(status=EmployeeStatus.ONBOARDING).count(),
            "offboarding": people.filter(status=EmployeeStatus.OFFBOARDING).count(),
            "timeOff": {"balances": _count("TimeOffBalance"), "requests": _count("TimeOffRequest"),
                        "approved": _count("TimeOffRequest", status="APPROVED")},
            "recruitment": {"candidates": _count("Candidate"), "openJobs": _count("JobPosting", status="OPEN")}}


def _report_profiles(request: HttpRequest) -> dict:
    """Headcount, Onboarding and Employee data: one row per person in the caller's scope. Birth date and gender are
    personal (hr.personal_info.view, the employees module's table): null here."""
    today = _today()
    rows = []
    for e in _people(request):
        months = (today.year - e.hired_at.year) * 12 + today.month - e.hired_at.month - (today.day < e.hired_at.day) if e.hired_at else 0
        rows.append({**_person(e), "tenureMonths": max(months, 0), "birthDate": None, "age": None, "gender": None})
    return {"asOf": today.isoformat(), "items": rows, "dependsOn": {"birthDate": "employees", "age": "employees", "gender": "employees"}}


def _report_of(module: str) -> Callable[[HttpRequest], dict]:
    """A report whose rows are another module's: the shape, empty, until that module answers it."""
    def empty(request: HttpRequest) -> dict:
        return {"asOf": _today().isoformat(), "items": [], "dependsOn": {"items": module}}
    return empty


REPORTS = {"summary": _report_summary, "employee-profiles": _report_profiles,
           "resignations": _report_of("employees (offboarding: dates, reason)"),
           "time-off-balances": _report_of("time_off"), "time-off-schedule": _report_of("time_off"),
           "pipeline": _report_of("recruitment")}


@methods("GET")
@requires("hr.reports.view")
def report(request: HttpRequest, name: str) -> HttpResponse:
    handler = REPORTS.get(name)
    if handler is None:
        return answer({"error": "not found", "code": "not_found"}, 404)
    try:
        return answer(handler(request))
    except HrError as exc:
        return refused(exc)
