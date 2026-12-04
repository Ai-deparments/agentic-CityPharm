"""The procurement (Taʼminot) pages' numbers (agentco/apps/pages/services/taminot.py), for business.view. Read only.

    GET /api/taminot/home        the day: what runs out, the plan, sales by day, branches
    GET /api/taminot/order       what to order, by product and supplier (?budget= fits it into a sum)
    GET /api/taminot/abc         who brings the profit
    GET /api/taminot/dead        stock that does not move, and the money in it
    GET /api/taminot/suppliers   suppliers, debts both ways, payments due, dearer purchases
    GET /api/taminot/branches    each branch's stock
    GET /api/taminot/summary     the platform's home page: the day's numbers, the plan, sales, debts' totals
    GET /api/taminot/drill/<kind>?key=   what lies under a number: a product, a supplier, a branch, a day, a big number
                                         taken apart (services/taminot_drill.py)
Every answer: ?lang=uz|ru (the page's language).
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from agentco.apps.accounts.access import requires
from agentco.apps.core.http import answer, first_line, methods
from agentco.apps.core.site import current
from agentco.apps.pages.services import taminot as service


@methods("GET")
@requires("business.view")
def read(request: HttpRequest, what: str) -> HttpResponse:
    raw = (request.GET.get("budget") or "").replace(" ", "")
    budget = float(raw) if raw.isdigit() and 0 < float(raw) < 1e13 else None
    try:
        return answer(service.read(current().company_dir, what, request.GET.get("lang", "uz"), budget))
    except service.TaminotError as exc:
        return answer({"error": str(exc)}, exc.status)
    except Exception as exc:  # noqa: BLE001 — a sentence for the page, not a dropped connection
        return answer({"error": first_line(exc)}, 500)


@methods("GET")
@requires("business.view")
def drill(request: HttpRequest, kind: str) -> HttpResponse:
    from agentco.apps.pages.services import taminot_drill
    try:
        return answer(taminot_drill.drill(current().company_dir, kind, request.GET.get("key", ""), request.GET.get("lang", "uz")))
    except service.TaminotError as exc:
        return answer({"error": str(exc)}, exc.status)
    except Exception as exc:  # noqa: BLE001
        return answer({"error": first_line(exc)}, 500)


@methods("GET")
@requires("staff.view")
def hr_link(request: HttpRequest) -> HttpResponse:
    """GET /api/hr-link?to=/employees: a one-minute signed link to that HR page for this account (services/hr.py)."""
    from agentco.apps.pages.services import hr
    try:
        return answer(hr.link(request.person.username, request.GET.get("to") or "/"))
    except hr.HrError as exc:
        return answer({"error": str(exc)}, exc.status)
