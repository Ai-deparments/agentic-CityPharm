"""The Kamera pages' numbers (agentco/apps/pages/services/kamera.py), for business.view. Read only.

    GET /api/kamera/overview              cameras online and offline, branches, the last events, events by day
    GET /api/kamera/events?kind=          every event of the seven days (kassa | navbat | standart, or all)
    GET /api/kamera/drill/<kind>?key=     a branch (camb), a camera (cam), an event (camev), a number taken apart (camk)
Every answer: ?lang=uz|ru (the page's language).
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from agentco.apps.accounts.access import requires
from agentco.apps.core.http import answer, first_line, methods
from agentco.apps.core.site import current
from agentco.apps.pages.services import kamera as service
from agentco.apps.pages.services.taminot import TaminotError


def _run(call) -> HttpResponse:
    try:
        return answer(call())
    except TaminotError as exc:
        return answer({"error": str(exc)}, exc.status)
    except Exception as exc:  # noqa: BLE001 — a sentence for the page, not a dropped connection
        return answer({"error": first_line(exc)}, 500)


@methods("GET")
@requires("business.view")
def overview(request: HttpRequest) -> HttpResponse:
    return _run(lambda: service.overview(current().company_dir, request.GET.get("lang", "uz")))


@methods("GET")
@requires("business.view")
def events(request: HttpRequest) -> HttpResponse:
    kind = request.GET.get("kind", "")
    return _run(lambda: service.events(current().company_dir, request.GET.get("lang", "uz"), kind if kind in service.KINDS else ""))


@methods("GET")
@requires("business.view")
def drill(request: HttpRequest, kind: str) -> HttpResponse:
    return _run(lambda: service.drill(current().company_dir, kind, (request.GET.get("key") or "")[:200], request.GET.get("lang", "uz")))
