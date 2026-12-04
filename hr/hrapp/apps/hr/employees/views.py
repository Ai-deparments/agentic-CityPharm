"""Employee endpoints under /api/hr/ (thin: the rules are in services.py).

    GET  employees                      directory: ?query&office&jobTitle&department&status&managerId&sort&page&pageSize
    GET  employees/org-chart            everyone visible with reportsTo (the UI draws the tree)
    GET  employees/<ref>                the record; ref = numeric id or legacy id (emp-001)
    POST employees                      create (registry row + profile)            hr.job_information.edit
    POST employees/<ref>/update         partial update; each key needs its section's .edit
    POST employees/<ref>/status         {"status": ...}  state machine; OFFBOARDING/INACTIVE need hr.offboarding.edit
    POST employees/<ref>/delete                                                  hr.job_information.edit
    POST employees/<ref>/job-timeline   {"effectiveDate", "jobTitle", "positionType", "employmentType", "lineManager|lineManagerId"}
    POST employees/<ref>/contracts      {"number", "name", "type", "startDate", "endDate"}
    POST employees/<ref>/documents      {"kind", "files": [{"name", "sizeKb"}]}    hr.documents.edit (metadata only)
    POST employees/<ref>/documents/upload  multipart `file` + `kind`              hr.documents.edit (the bytes, kept)
    GET  employees/<ref>/documents/<doc>/download   an attachment                    hr.documents.view, in scope; else 404
    POST employees/<ref>/documents/<doc>/remove

Reads need hr.pages (anyone who may open the HR pages sees the directory); the record's sections appear only with
their hr.<section>.view. Scope: TEAM sees their reports and themselves, SELF themselves; others answer 404.
SELF writes: an employee may edit their own personal_info / address / emergency_contact with the section's .edit
permission on their own record (their scope already limits `find` to themselves)."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.core.middleware import accepts_upload
from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import services


def _run(request: HttpRequest, event: str | None, call, **detail) -> HttpResponse:
    try:
        result = call()
    except (HrError, BodyError) as exc:
        return refused(exc if isinstance(exc, HrError) else HrError(str(exc), "validation", 400))
    except (ValueError, TypeError, KeyError) as exc:
        return refused(HrError(f"bad request: {exc.__class__.__name__}", "validation", 400))
    if event:
        audit_change(request, request.person, event, id=result.get("id") if isinstance(result, dict) else None, **detail)
    return answer(result)


@methods("GET", "POST")
@requires("hr.pages")
def employees(request: HttpRequest) -> HttpResponse:
    caller = hr_caller(request)
    if request.method == "GET":
        return _run(request, None, lambda: services.list_employees(caller, request.GET, request.person))
    return _run(request, "hr.employees.create", lambda: services.create(caller, request.person, json_body(request)))


@methods("GET")
@requires("hr.pages")
def org_chart(request: HttpRequest) -> HttpResponse:
    return _run(request, None, lambda: services.org_chart(hr_caller(request), request.person))


@methods("GET")
@requires("hr.pages")
def employee(request: HttpRequest, ref: str) -> HttpResponse:
    return _run(request, None, lambda: services.get(hr_caller(request), ref, request.person))


@methods("POST")
@requires("hr.pages")
def update(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)
    return _run(request, "hr.employees.update", lambda: services.update(caller, request.person, ref, json_body(request)))


@methods("POST")
@requires("hr.pages")
def status(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)
    return _run(request, "hr.employees.status", lambda: services.set_status(caller, request.person, ref, json_body(request).get("status")))


@methods("POST")
@requires("hr.pages")
def delete(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)
    return _run(request, "hr.employees.delete", lambda: services.delete(caller, request.person, ref))


@methods("POST")
@requires("hr.pages")
def job_timeline(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)
    return _run(request, "hr.employees.job_event", lambda: services.add_job_event(caller, request.person, ref, json_body(request)))


@methods("POST")
@requires("hr.pages")
def contracts(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)
    return _run(request, "hr.employees.contract", lambda: services.add_contract(caller, request.person, ref, json_body(request)))


@methods("POST")
@requires("hr.pages")
def documents(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)
    return _run(request, "hr.employees.document_add", lambda: services.add_documents(caller, request.person, ref, json_body(request)))


@methods("POST")
@requires("hr.pages")
def remove_document(request: HttpRequest, ref: str, doc: str) -> HttpResponse:
    caller = hr_caller(request)
    return _run(request, "hr.employees.document_remove", lambda: services.remove_document(caller, request.person, ref, doc))


@methods("POST")
@requires("hr.pages")
@accepts_upload(hr_files.UPLOAD_LIMIT)
def upload_document(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)

    def go() -> dict:
        doc = services.upload_document(caller, request.person, ref, request.FILES.get("file"), request.POST.get("kind"))
        audit_change(request, request.person, "hr.employees.document_uploaded", id=doc.profile_id, document=doc.id,
                     kind=doc.kind, kb=doc.size_kb)
        return services.record(doc.profile, request.person)
    return _run(request, None, go)


@methods("GET")
@requires("hr.pages")
def download_document(request: HttpRequest, ref: str, doc: str) -> HttpResponse:
    try:
        path, row = services.document_file(hr_caller(request), request.person, ref, doc)
    except HrError as exc:
        return refused(exc)
    audit_change(request, request.person, "hr.employees.document_downloaded", id=row.profile_id, document=row.id)
    return hr_files.attachment(path, row.name)


# ------------------------------------------------------------------ the person's photo (2026-11-27)
@methods("GET")
@requires("hr.pages")
def photo(request: HttpRequest, ref: str) -> HttpResponse:
    try:
        stored = services.photo_of(hr_caller(request), request.person, ref)
        return hr_files.media_response(stored)
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.pages")
@accepts_upload(hr_files.UPLOAD_LIMIT)
def upload_photo(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)

    def go() -> dict:
        profile = services.upload_photo(caller, request.person, ref, request.FILES.get("file"))
        audit_change(request, request.person, "hr.employees.photo_uploaded", id=profile.id)
        return services.record(profile, request.person)
    return _run(request, None, go)


@methods("POST")
@requires("hr.pages")
def remove_photo(request: HttpRequest, ref: str) -> HttpResponse:
    caller = hr_caller(request)

    def go() -> dict:
        profile = services.remove_photo(caller, request.person, ref)
        audit_change(request, request.person, "hr.employees.photo_removed", id=profile.id)
        return services.record(profile, request.person)
    return _run(request, None, go)
