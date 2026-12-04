"""/api/hr/recruitment/* — thin views over recruitment/services.py (API_CONTRACT.md → Recruitment).

Reads need `hr.recruitment.view`, OR membership of a job's hiring team (then only that job and its candidates: the
object rule in services.visible_jobs). Writes need `hr.recruitment.edit`. Every write is audited as
`hr.recruitment.<event>` with ids only — never a candidate's name, e-mail or phone.
"""

from __future__ import annotations

import functools
from typing import Any, Callable

from django.http import HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, forbidden, guard, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.core.middleware import accepts_upload, body_limit
from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import services
from .models import JobHiringTeamMember

VIEW, EDIT = "hr.recruitment.view", "hr.recruitment.edit"


def reads(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """Signed in with `.view`, or on some job's hiring team (object rule). `request.can_view` says which."""
    @functools.wraps(view)
    def guarded(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        person, refusal = guard(request)
        if refusal is not None:
            return refusal
        request.person = person                                             # type: ignore[attr-defined]
        caller = hr_caller(request)
        can_view = person.can(VIEW)
        if not can_view and not (caller.employee and JobHiringTeamMember.objects.filter(employee_id=caller.employee.id).exists()):
            return forbidden(request, VIEW)
        request.can_view = can_view                                         # type: ignore[attr-defined]
        return view(request, *args, **kwargs)
    return guarded


def _run(request: HttpRequest, work: Callable[[], Any], status: int = 200) -> HttpResponse:
    try:
        return answer(work(), status)
    except BodyError:
        return answer({"error": "bad json", "code": "validation"}, 400)
    except HrError as exc:
        return refused(exc)


def _audit(request: HttpRequest, event: str, **ids: Any) -> None:
    audit_change(request, request.person, f"hr.recruitment.{event}", **ids)       # type: ignore[attr-defined]


# ------------------------------------------------------------------ jobs

@methods("GET")
@reads
def jobs(request):
    caller = hr_caller(request)
    return _run(request, lambda: {"items": services.list_jobs(caller, request.can_view, request.GET)})


@methods("GET")
@reads
def job(request, job_id):
    caller = hr_caller(request)
    return _run(request, lambda: services.get_job(caller, request.can_view, job_id))


@methods("GET")
@reads
def job_board(request, job_id):
    caller = hr_caller(request)
    return _run(request, lambda: services.job_board(caller, request.can_view, job_id))


@methods("POST")
@requires(EDIT)
def job_create(request):
    def work():
        out = services.create_job(hr_caller(request), json_body(request))
        _audit(request, "job_created", id=out["id"])
        return out
    return _run(request, work, 201)


@methods("POST")
@requires(EDIT)
def job_update(request, job_id):
    def work():
        out = services.update_job(job_id, json_body(request))
        _audit(request, "job_changed", id=out["id"])
        return out
    return _run(request, work)


@methods("POST")
@requires(EDIT)
def job_status(request, job_id):
    def work():
        out = services.set_job_status(job_id, json_body(request))
        _audit(request, "job_status", id=out["id"], status=out["status"])
        return out
    return _run(request, work)


@methods("POST")
@requires(EDIT)
def job_delete(request, job_id):
    def work():
        services.delete_job(job_id)
        _audit(request, "job_deleted", id=str(job_id))
        return {"ok": True}
    return _run(request, work)


# ------------------------------------------------------------------ stages

@methods("GET")
@reads
def stages(request):
    return _run(request, lambda: {"items": services.list_stages()})


@methods("POST")
@requires(EDIT)
def stage_create(request):
    def work():
        out = services.create_stage(json_body(request))
        _audit(request, "stage_created", id=out["id"])
        return out
    return _run(request, work, 201)


@methods("POST")
@requires(EDIT)
def stage_action(request, stage_id, action):
    def work():
        if action == "rename":
            out = services.rename_stage(stage_id, json_body(request))
        elif action == "delete":
            services.delete_stage(stage_id)
            out = {"ok": True}
        else:
            raise HrError("not found", "not_found", 404)
        _audit(request, f"stage_{action}", id=str(stage_id))
        return out
    return _run(request, work)


@methods("POST")
@requires(EDIT)
def stages_reorder(request):
    def work():
        out = {"items": services.reorder_stages(json_body(request))}
        _audit(request, "stages_reordered")
        return out
    return _run(request, work)


# ------------------------------------------------------------------ candidates

@methods("GET")
@reads
def candidates(request):
    caller = hr_caller(request)
    return _run(request, lambda: {"items": services.list_candidates(caller, request.can_view, request.GET)})


@methods("GET")
@reads
def candidate(request, candidate_id):
    caller = hr_caller(request)
    return _run(request, lambda: services.get_candidate(caller, request.can_view, candidate_id))


@methods("POST")
@requires(EDIT)
def candidate_create(request):
    def work():
        out = services.create_candidate(hr_caller(request), json_body(request), detail="manual")
        _audit(request, "candidate_created", id=out["id"], job=out["jobId"])
        return out
    return _run(request, work, 201)


@methods("POST")
@requires(EDIT)
def candidates_bulk(request):
    def work():
        items = services.bulk_create_candidates(hr_caller(request), json_body(request))
        _audit(request, "candidates_imported", count=len(items))
        return {"items": items}
    return _run(request, work, 201)


@methods("POST")
@requires(EDIT)
@accepts_upload(hr_files.UPLOAD_LIMIT)
def candidate_from_cv(request):
    """The bulk CV upload, one file per request (multipart `file` + `jobId`): a candidate with the CV's bytes kept."""
    def work():
        out = services.create_from_cv(hr_caller(request), request.POST.get("jobId"), request.FILES.get("file"))
        _audit(request, "candidate_created", id=out["id"], job=out["jobId"])
        _audit(request, "file_uploaded", id=out["id"], kind="CV")
        return out
    return _run(request, work, 201)


@methods("POST")
@requires(EDIT)
@accepts_upload(hr_files.UPLOAD_LIMIT)
def candidate_file_upload(request, candidate_id, kind):
    """A candidate's CV / photo / attachment (multipart `file`): kept, replacing the kind's earlier file."""
    def work():
        row = services.store_file(hr_caller(request), request.person.can(VIEW), candidate_id, kind, request.FILES.get("file"))
        _audit(request, "file_uploaded", id=row.candidate_id, kind=row.kind, bytes=row.size)
        return services.get_candidate(hr_caller(request), True, row.candidate_id)
    return _run(request, work, 201)


@methods("GET")
@reads
def candidate_file_download(request, candidate_id, kind):
    """The file as an attachment, to whoever may see the candidate (`.view`, or the job's hiring team); else 404."""
    try:
        path, row = services.candidate_file(hr_caller(request), request.can_view, candidate_id, kind)
    except HrError as exc:
        return refused(exc)
    _audit(request, "file_downloaded", id=row.candidate_id, kind=row.kind)
    return hr_files.attachment(path, row.name)


@methods("POST")
@requires(EDIT)
def candidates_bulk_move(request):
    def work():
        out = services.bulk_move(hr_caller(request), json_body(request))
        _audit(request, "candidates_moved", count=out["moved"])
        return out
    return _run(request, work)


ACTIONS = {
    "update": lambda caller, cid, body: services.update_candidate(caller, cid, body),
    "move": lambda caller, cid, body: services.move_candidate(caller, cid, body),
    "evaluate": lambda caller, cid, body: services.evaluate(caller, cid, body),
    "comment": lambda caller, cid, body: services.comment(caller, cid, body),
    "email": lambda caller, cid, body: services.send_email(caller, cid, body),
}


@methods("POST")
@requires(EDIT)
def candidate_action(request, candidate_id, action):
    """update · move · evaluate · comment · email · delete"""
    def work():
        if action == "delete":
            services.delete_candidate(candidate_id)
            _audit(request, "candidate_deleted", id=str(candidate_id))
            return {"ok": True}
        if action not in ACTIONS:
            raise HrError("not found", "not_found", 404)
        out = ACTIONS[action](hr_caller(request), candidate_id, json_body(request))
        _audit(request, f"candidate_{action}", id=out["id"], stage=out["stageId"] if action == "move" else None)
        return out
    return _run(request, work)


@methods("GET")
@reads
def activities(request):
    caller = hr_caller(request)
    return _run(request, lambda: {"items": services.list_activities(caller, request.can_view, request.GET)})


# ------------------------------------------------------------------ tags, templates

@methods("GET")
@reads
def tags(request):
    return _run(request, lambda: {"items": services.list_tags(request.GET)})


@methods("POST")
@requires(EDIT)
def tag_create(request):
    def work():
        out = services.create_tag(json_body(request))
        _audit(request, "tag_created", id=out["id"])
        return out
    return _run(request, work, 201)


@methods("POST")
@requires(EDIT)
def tag_action(request, tag_id, action):
    def work():
        if action == "rename":
            out = services.rename_tag(tag_id, json_body(request))
        elif action == "delete":
            services.delete_tag(tag_id)
            out = {"ok": True}
        else:
            raise HrError("not found", "not_found", 404)
        _audit(request, f"tag_{action}", id=str(tag_id))
        return out
    return _run(request, work)


@methods("GET")
@reads
def templates(request):
    return _run(request, lambda: {"items": services.list_templates(request.GET)})


@methods("POST")
@requires(EDIT)
def template_create(request):
    def work():
        out = services.create_template(json_body(request))
        _audit(request, "template_created", id=out["id"])
        return out
    return _run(request, work, 201)


@methods("POST")
@requires(EDIT)
def template_action(request, template_id, action):
    def work():
        if action == "update":
            out = services.update_template(template_id, json_body(request))
        elif action == "delete":
            services.delete_template(template_id)
            out = {"ok": True}
        else:
            raise HrError("not found", "not_found", 404)
        _audit(request, f"template_{action}", id=str(template_id))
        return out
    return _run(request, work)


# A job description, a cover letter, a letter and a template are HTML from the editor (services.MAX_TEXT characters),
# and a move or an import names up to 500 people: more than the pages' usual 16 KB of JSON.
for _view in (job_create, job_update, candidate_create, candidates_bulk, candidates_bulk_move, candidate_action,
              template_create, template_action):
    body_limit(96 * 1024)(_view)
