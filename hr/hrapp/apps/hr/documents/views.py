"""/api/hr/documents/*, /api/hr/news/*, /api/hr/checklists/* — thin views over services.py (CONTRACTS.md §3).

Sections and permissions: shared folders `hr.documents_module`, employee documents `hr.documents`, news `hr.news`,
checklists `hr.checklists`; a person's own to-dos need only a session. State changes are POST with JSON, except the
uploads (multipart, `request.FILES["file"]`, `accepts_upload`). Downloads are permission-checked attachments.
"""

from __future__ import annotations

import tempfile
import zipfile
from typing import Callable

from django.db import transaction
from django.http import FileResponse, HttpRequest, HttpResponse

from hrapp.apps.accounts.access import audit_change, requires
from hrapp.apps.core.http import BodyError, answer, json_body, methods
from hrapp.apps.core.middleware import accepts_upload
from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.access import HrError, hr_caller, refused

from . import services, vazifa_amallar, vazifalar
from .models import ChecklistKind

UPLOAD_LIMIT = hr_files.UPLOAD_LIMIT                    # the multipart envelope around a 10 MB file


def _can(request: HttpRequest, permission: str) -> bool:
    return bool(request.person.can(permission))


def _need(request: HttpRequest, permission: str) -> None:
    """A `.edit` check inside a `.view` route: 403 like `requires` would give."""
    if not _can(request, permission):
        raise HrError("not allowed", "forbidden", 403)


def _run(request: HttpRequest, body: Callable[[], HttpResponse]) -> HttpResponse:
    try:
        return body()
    except (HrError, BodyError) as exc:
        if isinstance(exc, BodyError):
            return answer({"error": str(exc), "code": "validation"}, 400)
        return refused(exc)
    except ValueError:
        return refused(HrError("bad value", "validation", 400))


# ------------------------------------------------------------------ documents: folders

@methods("GET")
@requires("hr.documents_module.view")
def folders(request):
    caller = hr_caller(request)
    return _run(request, lambda: answer({"items": services.list_folders(caller, _can(request, "hr.documents_module.edit"), request.GET)}))


@methods("POST")
@requires("hr.documents_module.edit")
def folder_create(request):
    def go():
        folder = services.create_folder(hr_caller(request), json_body(request))
        audit_change(request, request.person, "hr.documents.folder_created", id=folder.id)
        return answer(services.folder_json(folder), 201)
    return _run(request, go)


@methods("GET")
@requires("hr.documents_module.view")
def folder(request, folder_id: int):
    caller = hr_caller(request)
    return _run(request, lambda: answer(services.folder_json(services.get_folder(caller, _can(request, "hr.documents_module.edit"), folder_id))))


@methods("POST")
@requires("hr.documents_module.edit")
def folder_action(request, folder_id: int, action: str):
    def go():
        caller = hr_caller(request)
        target = services.get_folder(caller, True, folder_id)
        body = json_body(request)
        if action == "update":
            services.update_folder(target, body)
        elif action == "share":
            services.share_folder(target, body)
        elif action == "delete":
            services.delete_folder(target)
            audit_change(request, request.person, "hr.documents.folder_deleted", id=folder_id)
            return answer({"ok": True})
        else:
            raise HrError("not found", "not_found", 404)
        audit_change(request, request.person, f"hr.documents.folder_{action}", id=folder_id)
        return answer(services.folder_json(target))
    return _run(request, go)


@methods("GET")
@requires("hr.documents_module.view")
def folder_files(request, folder_id: int):
    caller = hr_caller(request)
    return _run(request, lambda: answer({"items": services.list_files(services.get_folder(caller, _can(request, "hr.documents_module.edit"), folder_id))}))


@methods("POST")
@requires("hr.documents_module.edit")
@accepts_upload(UPLOAD_LIMIT)
def folder_upload(request, folder_id: int):
    def go():
        caller = hr_caller(request)
        target = services.get_folder(caller, True, folder_id)
        uploaded = request.FILES.get("file")
        if uploaded is None:
            raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
        file = services.store_upload(uploaded, caller, folder=target)
        audit_change(request, request.person, "hr.documents.file_uploaded", id=file.id, folder=folder_id, bytes=file.size_bytes)
        return answer(services.file_json(file), 201)
    return _run(request, go)


# ------------------------------------------------------------------ documents: files

@methods("POST")
@requires()
def file_action(request, file_id: int, action: str):
    """rename · delete: a folder's file needs hr.documents_module.edit, an employee's document hr.documents.edit;
    a file the caller may not even see is 404."""
    def go():
        caller = hr_caller(request)
        file = services.visible_file(caller, _can(request, "hr.documents_module.edit"), file_id)
        if file.employee_id and not _can(request, "hr.documents.view"):
            raise HrError("not found", "not_found", 404)
        _need(request, "hr.documents_module.edit" if file.folder_id else "hr.documents.edit")
        body = json_body(request)
        if action == "rename":
            services.rename_file(file, body)
            audit_change(request, request.person, "hr.documents.file_renamed", id=file_id)
            return answer(services.file_json(file))
        if action == "delete":
            services.delete_file(file)
            audit_change(request, request.person, "hr.documents.file_deleted", id=file_id)
            return answer({"ok": True})
        raise HrError("not found", "not_found", 404)
    return _run(request, go)


@methods("GET")
@requires()
def file_download(request, file_id: int):
    """The bytes, as an attachment, to anyone who may see the file (folder visibility or employee scope)."""
    def go():
        caller = hr_caller(request)
        can_folders = _can(request, "hr.documents_module.view") or _can(request, "hr.documents_module.edit")
        file = services.visible_file(caller, _can(request, "hr.documents_module.edit"), file_id)
        if file.folder_id and not can_folders:
            raise HrError("not found", "not_found", 404)
        if file.employee_id and not _can(request, "hr.documents.view"):
            raise HrError("not found", "not_found", 404)
        path = services.stored_path(file)
        inline = request.GET.get("inline") == "1"            # the preview window: a PDF or a picture shown in place
        audit_change(request, request.person, "hr.documents.file_viewed" if inline else "hr.documents.file_downloaded",
                     id=file.id, folder=file.folder_id, employee=file.employee_id)
        return hr_files.attachment(path, file.name, file.mime, inline=inline)
    return _run(request, go)


ZIP_LIMIT = 200 * 1024 * 1024                    # a folder bigger than this is downloaded file by file


@methods("GET")
@requires("hr.documents_module.view")
def folder_download(request, folder_id: int):
    """The whole folder as one zip (files whose bytes are on this server), to anyone who may see the folder."""
    def go():
        caller = hr_caller(request)
        target = services.get_folder(caller, _can(request, "hr.documents_module.edit"), folder_id)
        rows = list(target.files.order_by("uploaded_at", "id"))
        if sum(f.size_bytes for f in rows) > ZIP_LIMIT:
            raise HrError("the folder is too big for one archive: download its files one by one", "validation", 413)
        spool = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
        used: set[str] = set()
        count = 0
        with zipfile.ZipFile(spool, "w", zipfile.ZIP_DEFLATED) as archive:
            for f in rows:
                try:
                    path = services.stored_path(f)
                except HrError:
                    continue                                 # a seed row without bytes: left out
                name = hr_files.safe_name(f.name) or f"fayl-{f.id}"
                stem, dot, ext = name.rpartition(".")
                n = 1
                while name.lower() in used:
                    n += 1
                    name = f"{stem} ({n}).{ext}" if dot else f"{ext} ({n})"
                used.add(name.lower())
                archive.write(path, arcname=name)
                count += 1
        if count == 0:
            spool.close()
            raise HrError("the folder has no files to download", "not_found", 404)
        spool.seek(0)
        audit_change(request, request.person, "hr.documents.folder_downloaded", id=folder_id, files=count)
        response = FileResponse(spool, content_type="application/zip", as_attachment=True,
                                filename=(hr_files.safe_name(target.name) or f"papka-{folder_id}") + ".zip")
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "no-store"
        return response
    return _run(request, go)


# ------------------------------------------------------------------ documents: employee documents

@methods("GET")
@requires("hr.documents.view")
def employee_files(request, employee_id: int):
    caller = hr_caller(request)
    return _run(request, lambda: answer({"items": services.employee_files(caller, employee_id)}))


@methods("POST")
@requires("hr.documents.edit")
@accepts_upload(UPLOAD_LIMIT)
def employee_upload(request, employee_id: int):
    def go():
        caller = hr_caller(request)
        employee = caller.visible().filter(id=employee_id).first()
        if employee is None:
            raise HrError("not found", "not_found", 404)
        uploaded = request.FILES.get("file")
        if uploaded is None:
            raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
        file = services.store_upload(uploaded, caller, employee=employee)
        audit_change(request, request.person, "hr.documents.employee_file_uploaded", id=file.id, employee=employee_id,
                     bytes=file.size_bytes)
        return answer(services.file_json(file), 201)
    return _run(request, go)


# ------------------------------------------------------------------ news

@methods("GET")
@requires("hr.news.view")
def news(request):
    caller = hr_caller(request)
    return _run(request, lambda: answer({"items": services.list_news(caller, _can(request, "hr.news.edit"), request.GET)}))


@methods("POST")
@requires("hr.news.edit")
def news_create(request):
    def go():
        article = services.create_news(hr_caller(request), json_body(request))
        audit_change(request, request.person, "hr.news.created", id=article.id, status=article.status)
        return answer(services.news_json(article), 201)
    return _run(request, go)


@methods("GET")
@requires("hr.news.view")
def news_one(request, article_id: int):
    caller = hr_caller(request)
    return _run(request, lambda: answer(services.news_json(services.get_news(caller, _can(request, "hr.news.edit"), article_id))))


@methods("POST")
@requires("hr.news.edit")
def news_action(request, article_id: int, action: str):
    def go():
        caller = hr_caller(request)
        article = services.get_news(caller, True, article_id)
        if action == "update":
            services.update_news(article, json_body(request), caller)
            audit_change(request, request.person, "hr.news.updated", id=article_id, status=article.status)
            return answer(services.news_json(article))
        if action == "delete":
            article.delete()
            audit_change(request, request.person, "hr.news.deleted", id=article_id)
            return answer({"ok": True})
        raise HrError("not found", "not_found", 404)
    return _run(request, go)


# ------------------------------------------------------------------ checklists: to-dos

@methods("GET")
@requires()
def todos(request):
    """The caller's own tasks — any signed-in person, whatever their HR permissions."""
    caller = hr_caller(request)
    return _run(request, lambda: answer({"items": services.list_todos(caller, request.GET)}))


@methods("POST")
@requires()
def task_action(request, task_id: int, action: str):
    """complete · update · delete on a run task: its assignee may complete it; the rest needs hr.checklists.edit."""
    def go():
        caller = hr_caller(request)
        task = services.get_run_task(task_id)
        may_edit = _can(request, "hr.checklists.edit")
        if not services.may_touch_task(caller, task, may_edit):
            seen = _can(request, "hr.checklists.view") and services.visible_runs(caller).filter(id=task.run_id).exists()
            raise HrError("not allowed", "forbidden", 403) if seen else HrError("not found", "not_found", 404)
        body = json_body(request)
        if action in ("edit", "comment"):                  # the task panel (vazifa_amallar: its own right checks)
            if not _can(request, "hr.checklists.view"):
                raise HrError("not allowed", "forbidden", 403)
            fn = vazifa_amallar.edit if action == "edit" else vazifa_amallar.comment
            out = fn(caller, may_edit, task_id, body)
            audit_change(request, request.person, f"hr.checklists.task_{action}", id=task_id)
            return answer(out)
        user = vazifa_amallar.actor(caller)
        if action in ("complete", "update", "delete"):
            with transaction.atomic():                      # read under a lock: a bulk change in between is not overwritten
                task = vazifa_amallar._locked([task_id]).get(task_id)
                if task is None:
                    raise HrError("not found", "not_found", 404)
                return _task_old_action(request, caller, user, task, action, body, may_edit)
        raise HrError("not found", "not_found", 404)
    return _run(request, go)


def _task_old_action(request, caller, user, task, action: str, body: dict, may_edit: bool):
    """The row's old buttons (complete / update / delete), now journalled and kept off the archive and the templates."""
    task_id = task.id
    before, before_status = vazifa_amallar.state(task), vazifa_amallar.status_of(task)
    if action == "complete":
        if task.archived_at is not None:
            raise HrError("the task is archived", "archived", 409)
        services.set_task_completed(task, body, caller.user_id)
        vazifa_amallar.record(task_id, "done" if task.completed else "reopen", caller.user_id, vazifa_amallar.who(user),
                              vazifa_amallar.diff(before, task, before_status))
        audit_change(request, request.person, "hr.checklists.task_completed", id=task_id, completed=task.completed)
        return answer(services.run_task_json(task))
    if not may_edit:
        raise HrError("not allowed", "forbidden", 403)
    if action == "update":
        services.update_run_task(task, body, caller)
        changes = vazifa_amallar.diff(before, task, before_status)
        if changes:
            vazifa_amallar.record(task_id, "edit", caller.user_id, vazifa_amallar.who(user), changes)
        audit_change(request, request.person, "hr.checklists.task_updated", id=task_id)
        return answer(services.run_task_json(task))
    if action == "delete":
        if task.run.kind != ChecklistKind.MANUAL:          # a template's task is only archived
            raise HrError("a template's task is archived, not deleted", "template", 409)
        vazifa_amallar.record(task_id, "delete", caller.user_id, vazifa_amallar.who(user),
                              {"snapshot": vazifa_amallar._snapshot(task)})
        services.delete_run_task(task)
        audit_change(request, request.person, "hr.checklists.task_deleted", id=task_id)
        return answer({"ok": True})
    raise HrError("not found", "not_found", 404)


# ------------------------------------------------------------------ checklists: every task (Vazifalar, 03.12)

@methods("GET")
@requires("hr.checklists.view")
def tasks(request):
    """Every task the caller may see: ?source=onboarding|offboarding|probation|manual|agent &state=open|overdue|done|all
    &assignee=<employee> &about=<employee> &q=…; with the summary counts."""
    caller = hr_caller(request)
    return _run(request, lambda: answer(vazifalar.list_tasks(caller, request.GET)))


@methods("GET")
@requires("hr.checklists.view")
def task_one(request, task_id: int):
    """One task for its panel: the row, the journal (changes, comments) and what the caller may do (`can`)."""
    caller = hr_caller(request)
    return _run(request, lambda: answer(vazifa_amallar.detail(caller, _can(request, "hr.checklists.edit"), task_id)))


@methods("POST")
@requires("hr.checklists.view")
def tasks_bulk(request):
    """{action: done|reopen|due|assignee|archive|remind|delete, ids: [...], dueDate?, assigneeId?} — one transaction,
    the right checked on every task: {done: N, skipped: [{id, name, why}], batch} (the batch is what undo takes)."""
    def go():
        out = vazifa_amallar.bulk(hr_caller(request), _can(request, "hr.checklists.edit"), json_body(request))
        audit_change(request, request.person, "hr.checklists.tasks_bulk", action=out["action"], done=out["done"],
                     skipped=len(out["skipped"]), batch=out["batch"])
        return answer(out)
    return _run(request, go)


@methods("POST")
@requires("hr.checklists.view")
def tasks_undo(request):
    """{batch}: puts back what that batch changed (its author only, within minutes, where nobody changed it since)."""
    def go():
        body = json_body(request)
        out = vazifa_amallar.undo(hr_caller(request), _can(request, "hr.checklists.edit"), body)
        audit_change(request, request.person, "hr.checklists.tasks_undo", batch=str(body.get("batch") or "")[:64], done=out["done"])
        return answer(out)
    return _run(request, go)


@methods("POST")
@requires("hr.checklists.edit")
def task_create(request):
    def go():
        task = vazifalar.create_task(hr_caller(request), json_body(request))
        audit_change(request, request.person, "hr.checklists.task_created", id=task.id, run=task.run_id)
        return answer(vazifalar.task_row(task), 201)
    return _run(request, go)


@methods("GET")
@requires("hr.checklists.view")
def person(request, employee_id: str):
    def go():
        caller = hr_caller(request)
        employee = services.find_employee(employee_id)
        if employee is None or not caller.visible().filter(id=employee.id).exists():
            raise HrError("not found", "not_found", 404)
        return answer({"employeeId": services.employee_ref(employee), **vazifalar.person_tasks(caller, employee)})
    return _run(request, go)


# ------------------------------------------------------------------ checklists: runs

@methods("GET")
@requires("hr.checklists.view")
def runs(request):
    caller = hr_caller(request)
    return _run(request, lambda: answer({"items": services.list_runs(caller, request.GET)}))


@methods("POST")
@requires("hr.checklists.edit")
def run_start(request):
    def go():
        run = services.start_run(hr_caller(request), json_body(request))
        audit_change(request, request.person, "hr.checklists.run_started", id=run.id, kind=run.kind)
        return answer(services.run_json(run), 201)
    return _run(request, go)


@methods("GET")
@requires("hr.checklists.view")
def run_one(request, run_id: int):
    caller = hr_caller(request)
    return _run(request, lambda: answer(services.run_json(services.get_run(caller, run_id))))


@methods("POST")
@requires("hr.checklists.edit")
def run_action(request, run_id: int, action: str):
    def go():
        caller = hr_caller(request)
        run = services.get_run(caller, run_id)
        body = json_body(request)
        if action == "update":
            services.update_run(run, body)
            audit_change(request, request.person, "hr.checklists.run_updated", id=run_id, status=run.status)
            return answer(services.run_json(run))
        if action == "tasks":
            task = services.create_run_task(run, body, caller)
            audit_change(request, request.person, "hr.checklists.task_created", id=task.id, run=run_id)
            return answer(services.run_task_json(task), 201)
        raise HrError("not found", "not_found", 404)
    return _run(request, go)


# ------------------------------------------------------------------ checklists: templates

@methods("GET")
@requires("hr.checklists.view")
def templates(request):
    return _run(request, lambda: answer({"items": services.list_templates(request.GET.get("kind"))}))


@methods("POST")
@requires("hr.checklists.edit")
def template_create(request):
    def go():
        t = services.create_template(json_body(request))
        audit_change(request, request.person, "hr.checklists.template_created", id=t.id, kind=t.kind)
        return answer(services.template_json(t), 201)
    return _run(request, go)


@methods("GET")
@requires("hr.checklists.view")
def template_one(request, template_id: int):
    return _run(request, lambda: answer(services.template_json(services.get_template(template_id))))


@methods("GET")
@requires("hr.checklists.view")
def template_tasks(request, template_id: int):
    return _run(request, lambda: answer({"items": services.list_template_tasks(services.get_template(template_id), request.GET.get("q", ""))}))


@methods("POST")
@requires("hr.checklists.edit")
def template_action(request, template_id: int, action: str):
    def go():
        t = services.get_template(template_id)
        body = json_body(request)
        if action == "update":
            services.update_template(t, body)
            audit_change(request, request.person, "hr.checklists.template_updated", id=template_id)
            return answer(services.template_json(t))
        if action == "delete":
            t.delete()
            audit_change(request, request.person, "hr.checklists.template_deleted", id=template_id)
            return answer({"ok": True})
        if action == "tasks":
            task = services.create_template_task(t, body)
            audit_change(request, request.person, "hr.checklists.template_task_created", id=task.id, template=template_id)
            return answer(services.template_task_json(task), 201)
        if action == "reorder":
            services.reorder_template_tasks(t, body)
            audit_change(request, request.person, "hr.checklists.template_reordered", id=template_id)
            return answer({"items": services.list_template_tasks(t)})
        raise HrError("not found", "not_found", 404)
    return _run(request, go)


@methods("POST")
@requires("hr.checklists.edit")
def template_tasks_reorder(request):
    def go():
        t = services.reorder_by_task_ids(json_body(request))
        audit_change(request, request.person, "hr.checklists.template_reordered", id=t.id)
        return answer({"items": services.list_template_tasks(t)})
    return _run(request, go)


@methods("POST")
@requires("hr.checklists.edit")
def template_task_action(request, task_id: int, action: str):
    def go():
        task = services.get_template_task(task_id)
        if action == "update":
            services.update_template_task(task, json_body(request))
            audit_change(request, request.person, "hr.checklists.template_task_updated", id=task_id)
            return answer(services.template_task_json(task))
        if action == "delete":
            task.delete()
            audit_change(request, request.person, "hr.checklists.template_task_deleted", id=task_id)
            return answer({"ok": True})
        raise HrError("not found", "not_found", 404)
    return _run(request, go)
