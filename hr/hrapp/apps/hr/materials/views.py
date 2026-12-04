"""/api/hr/materials* — each HR agent's own materials (frontend-hr/src/features/materiallar → Materiallar).

Permissions: materials configure the agents, so they are HR settings — reading `hr.settings.view`, uploading and removing
`hr.settings.edit` (the HR Administrator and HR specialist roles; a line manager and an employee have neither). Every
change is audited `hr.materials.*` with ids and sizes only, never a file's name or text. The listing's text preview of
a material is left out for a viewer whose own lesson on it is open: it is their test's key.
"""

from __future__ import annotations

from typing import Callable

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, methods
from hrapp.apps.core.middleware import accepts_upload
from hrapp.apps.hr.access import HrError, hr_caller, refused
from hrapp.apps.hr.materials import services
from hrapp.apps.hr.materials.models import MaterialAgent, MaterialKind
from hrapp.apps.hr.onboarding.services import studying

VIEW, EDIT = "hr.settings.view", "hr.settings.edit"


def _run(body: Callable[[], HttpResponse]) -> HttpResponse:
    try:
        return body()
    except BodyError as exc:
        return answer({"error": str(exc), "code": "validation"}, 400)
    except HrError as exc:
        return refused(exc)


@methods("GET")
@requires(VIEW)
def materials(request: HttpRequest) -> HttpResponse:
    q = request.GET
    return _run(lambda: answer({
        "items": services.listing(q.get("agent") or None, q.get("kind") or None, q.get("role"),
                                  closed=studying(hr_caller(request).employee)),
        "agents": list(services.AGENTS) + [MaterialAgent.ALL.value],
        "kinds": list(MaterialKind.values),
        "extensions": list(services.EXTENSIONS),
        "maxBytes": services.MAX_BYTES,
        "roles": services.roles()}))


@methods("POST")
@requires(EDIT)
@accepts_upload(services.UPLOAD_LIMIT)
def upload(request: HttpRequest) -> HttpResponse:
    def go() -> HttpResponse:
        uploaded = request.FILES.get("file")
        if uploaded is None:
            raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
        form = request.POST
        material = services.store_upload(uploaded, form.get("agent"), form.get("kind"), form.get("role", ""),
                                         form.get("title", ""), hr_caller(request).user_id)
        audit_change(request, request.person, "hr.materials.uploaded", id=material.id, agent=material.agent,
                     kind=material.kind, bytes=material.size_bytes, status=material.status)
        return answer(services.payload(material), 201)
    return _run(go)


@methods("POST")
@requires(EDIT)
def remove(request: HttpRequest, material_id: int) -> HttpResponse:
    def go() -> HttpResponse:
        material = services.remove(material_id)
        audit_change(request, request.person, "hr.materials.removed", id=material.id, agent=material.agent)
        return answer({"id": material.id, "active": False})
    return _run(go)
