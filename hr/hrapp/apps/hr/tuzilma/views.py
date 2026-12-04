"""/api/hr/tuzilma — the org chart canvas and the Odoo import (services.py, odoo.py).

    GET  tuzilma                       departments, people (the caller's scope), the drawing, formulas' values
    POST tuzilma/save                  {version, layout?, blocks?, edges?, colors?, formulas?}   hr.job_information.edit
    POST tuzilma/formula-check         {expr}  → {ok, error?, reads?}
    POST tuzilma/import                {apply: false} → the plan (dry run) · {apply: true} → backup, then the import
                                       hr.job_information.edit; Odoo is only read
    GET  tuzilma/sync                  the last synchronisation with Odoo: when, what it did or why it failed
                                       hr.job_information.edit or hr.settings.view
    POST tuzilma/sync                  synchronise now (the page's «Sinxronlash»): the same as the hourly timer
                                       hr.job_information.edit; an Odoo error changes nothing and is answered (502)
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import odoo, services


@methods("GET")
@requires("hr.pages")
def canvas(request: HttpRequest) -> HttpResponse:
    try:
        return answer(services.view(hr_caller(request), request.person))  # type: ignore[attr-defined]
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.pages")
def save(request: HttpRequest) -> HttpResponse:
    try:
        return answer(services.save(hr_caller(request), request.person, json_body(request)))  # type: ignore[attr-defined]
    except HrError as exc:
        return refused(exc)


@methods("POST")
@requires("hr.pages")
def formula_check(request: HttpRequest) -> HttpResponse:
    return answer(services.check_formula(json_body(request).get("expr"), request.person))  # type: ignore[attr-defined]


@methods("POST")
@requires("hr.pages")
def odoo_import(request: HttpRequest) -> HttpResponse:
    if not request.person.can(services.EDIT):  # type: ignore[attr-defined]
        return refused(HrError("import uchun huquq yoʻq", "forbidden", 403))
    body = json_body(request)
    try:
        snap = odoo.OdooReader(odoo.OdooConfig.from_env()).snapshot()
        result = odoo.apply(snap, backup=odoo.company_backup) if body.get("apply") is True else odoo.plan(snap)
    except odoo.OdooError as exc:
        return answer({"error": str(exc), "code": exc.code}, 400 if exc.code == "odoo.not_configured" else 502)
    except Exception as exc:  # noqa: BLE001 — a failed backup stops the import; the reason is shown, nothing internal
        from hrapp.backup import BackupError
        if isinstance(exc, BackupError):
            return answer({"error": f"zaxira olinmadi, import qilinmadi: {exc}", "code": "odoo.backup"}, 500)
        raise
    return answer(result.as_dict())


@methods("GET", "POST")
@requires("hr.pages")
def odoo_sync(request: HttpRequest) -> HttpResponse:
    person = request.person  # type: ignore[attr-defined]
    if request.method == "GET":
        if not (person.can(services.EDIT) or person.can("hr.settings.view")):
            return refused(HrError("huquq yoʻq", "forbidden", 403))
        return answer({**odoo.status(), "canSync": bool(person.can(services.EDIT))})
    if not person.can(services.EDIT):
        return refused(HrError("sinxronlash uchun huquq yoʻq", "forbidden", 403))
    audit_change(request, person, "hr.odoo.sync")
    try:
        odoo.sync(trigger="button")
    except odoo.OdooError as exc:
        status = 400 if exc.code == "odoo.not_configured" else 409 if exc.code == "odoo.busy" else 502
        return answer({**odoo.status(), "canSync": True, "error": str(exc), "code": exc.code}, status)
    return answer({**odoo.status(), "canSync": True})
