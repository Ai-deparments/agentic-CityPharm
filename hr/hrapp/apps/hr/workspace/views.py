"""/api/hr/settings/* — Integrations, Subscription + billing, and the account's notification switches
(frontend-hr/src/features/settings). The organisation core (company, offices, …) is hrapp/apps/hr/core_views.py.

Permissions: integrations read `hr.settings.view`, write `hr.settings.edit`; subscription/plans/billing read
`hr.billing.view`, subscribe `hr.billing.edit`; notification switches are the caller's own (`hr.pages`). Every write is
audited `hr.workspace.*` with ids only.
"""

from __future__ import annotations

from django.db import transaction
from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.hr.access import HrError, hr_caller, refused
from hrapp.apps.hr.workspace import services
from hrapp.apps.hr.workspace.models import Subscription


# ---- integrations -------------------------------------------------------------------------------------------------
@methods("GET")
@requires("hr.settings.view")
def integrations(request: HttpRequest) -> HttpResponse:
    return answer(services.integrations_payload())


@methods("POST")
@requires("hr.settings.edit")
def integration_connect(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
        key = str(body.get("id", "")).strip()
        connected = bool(body.get("connected", False))
        with transaction.atomic(using=Subscription.objects.db):
            item = services.set_integration(key, connected)
        audit_change(request, request.person, "hr.workspace.integration", id=key, connected=connected)
        return answer(item)
    except BodyError as exc:
        return answer({"error": str(exc), "code": "body"}, 400)
    except HrError as exc:
        return refused(exc)


# ---- subscription + billing ---------------------------------------------------------------------------------------
@methods("GET")
@requires("hr.billing.view")
def subscription(request: HttpRequest) -> HttpResponse:
    return answer(services.subscription_payload())


@methods("GET")
@requires("hr.billing.view")
def plans(request: HttpRequest) -> HttpResponse:
    return answer(services.plans_payload())


@methods("GET")
@requires("hr.billing.view")
def billing(request: HttpRequest) -> HttpResponse:
    return answer(services.billing_payload())


@methods("POST")
@requires("hr.billing.edit")
def subscribe(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
        with transaction.atomic(using=Subscription.objects.db):
            result = services.subscribe(body)
        audit_change(request, request.person, "hr.workspace.subscribe", plan=result["planId"], employees=result["employees"])
        return answer(result)
    except BodyError as exc:
        return answer({"error": str(exc), "code": "body"}, 400)
    except HrError as exc:
        return refused(exc)


# ---- notification switches ----------------------------------------------------------------------------------------
@methods("GET")
@requires("hr.pages")
def notifications(request: HttpRequest) -> HttpResponse:
    return answer(services.notifications_payload(hr_caller(request).user_id))


@methods("POST")
@requires("hr.pages")
def notifications_save(request: HttpRequest) -> HttpResponse:
    try:
        body = json_body(request)
        rows = body.get("items", [])
        with transaction.atomic(using=Subscription.objects.db):
            result = services.save_notifications(hr_caller(request).user_id, rows)
        audit_change(request, request.person, "hr.workspace.notifications")
        return answer(result)
    except BodyError as exc:
        return answer({"error": str(exc), "code": "body"}, 400)
    except HrError as exc:
        return refused(exc)
