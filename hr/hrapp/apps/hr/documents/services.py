"""Business logic of the documents module (documents, news, checklists). Views stay thin.

Who sees what:
- Shared folders (hr.documents_module): `.edit` sees every folder; others see folders shared with everyone, with their
  department, their office, or an employee group (groups are not modelled yet: everyone sees them).
- Employee documents (hr.documents): the caller's scope (`HrCaller.visible()`).
- News (hr.news): drafts only to `.edit`; `managers` to people with reports (or `.edit`); `department` to its department.
- Checklists (hr.checklists): runs within the caller's scope; a person's own to-dos are always theirs.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable, Optional

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import Department, EmployeeProfile
from hrapp.apps.hr.files import ALLOWED, KIND_OF, MAX_FILE_BYTES, check_upload, files_dir  # noqa: F401 (re-exported)
from hrapp.runtime.clock import company_date, company_today, local

from .models import (AssigneeMode, ChecklistKind, ChecklistRun, ChecklistRunTask, ChecklistTemplate,
                     ChecklistTemplateTask, DocumentFile, DocumentFolder, DocumentShare, DueAnchor, NewsArticle,
                     NewsShare, NewsStatus, RunStatus, ShareScope, TaskType)

BODY_LIMIT = 64 * 1024


# ------------------------------------------------------------------ helpers

def _date(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        raise HrError(f"{field}: a date yyyy-MM-dd is needed", "validation", 400, {field: "date"})


def _text(body: dict, field: str, required: bool = False, limit: int = 500) -> Optional[str]:
    value = body.get(field)
    if value is None:
        if required:
            raise HrError(f"{field} is required", "validation", 400, {field: "required"})
        return None
    value = str(value).strip()
    if required and not value:
        raise HrError(f"{field} is required", "validation", 400, {field: "required"})
    if len(value) > limit:
        raise HrError(f"{field} is too long", "validation", 400, {field: "too_long"})
    return value


def _choice(body: dict, field: str, choices: Iterable[str], default: Optional[str] = None) -> Optional[str]:
    value = body.get(field, default)
    if value is None:
        return None
    if value not in set(choices):
        raise HrError(f"{field}: unknown value", "validation", 400, {field: "choice"})
    return value


def employee_ref(profile: Optional[EmployeeProfile]) -> Optional[str]:
    """How the UI names an employee: its mock id while it has one, else the numeric id as text."""
    if profile is None:
        return None
    return profile.legacy_id or str(profile.id)


def find_employee(value: Any) -> Optional[EmployeeProfile]:
    """An employee by legacy id ("emp-001") or numeric id; None for empty."""
    if value in (None, "", 0):
        return None
    qs = EmployeeProfile.objects
    if isinstance(value, int) or str(value).isdigit():
        found = qs.filter(id=int(value)).first()
    else:
        found = qs.filter(legacy_id=str(value)).first()
    if found is None:
        raise HrError("employee not found", "not_found", 404)
    return found


class _Sanitiser(HTMLParser):
    """Keeps formatting tags only; drops scripts, styles, event handlers and javascript: links."""
    KEEP = {"p", "br", "b", "strong", "i", "em", "u", "s", "ul", "ol", "li", "h1", "h2", "h3", "h4", "blockquote",
            "a", "span", "div", "table", "thead", "tbody", "tr", "td", "th", "hr", "code", "pre"}
    VOID = {"br", "hr"}
    DROP_CONTENT = {"script", "style", "iframe", "object", "embed"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.DROP_CONTENT:
            self.skip += 1
            return
        if tag not in self.KEEP or self.skip:
            return
        kept = ""
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if re.match(r"^(https?:|mailto:|/)", href.strip(), re.I):
                kept = f' href="{href.replace(chr(34), "")}" rel="noopener"'
        self.out.append(f"<{tag}{kept}>" if tag not in self.VOID else f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in self.DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if tag in self.KEEP and tag not in self.VOID and not self.skip:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data.replace("<", "&lt;").replace(">", "&gt;"))

    def handle_entityref(self, name):
        if not self.skip:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self.skip:
            self.out.append(f"&#{name};")


def sanitise_html(html: str, limit: int = BODY_LIMIT) -> str:
    parser = _Sanitiser()
    parser.feed(html or "")
    parser.close()
    clean = "".join(parser.out)
    if len(clean.encode("utf-8")) > limit:
        raise HrError("body is too long", "validation", 400, {"body": "too_long"})
    return clean


# ------------------------------------------------------------------ documents: folders

def _folder_json(folder: DocumentFolder, counts: dict[int, tuple[int, int]]) -> dict:
    files, total = counts.get(folder.id, (0, 0))
    targets = [] if folder.share_scope == ShareScope.EVERYONE else [s.target for s in folder.shares.all()]
    return {
        "id": folder.id, "legacyId": folder.legacy_id, "name": folder.name, "description": folder.description,
        "createdById": employee_ref(folder.owner), "createdAt": local(folder.created_at).date().isoformat(),
        "share": {"scope": folder.share_scope, "targets": targets}, "fileCount": files, "totalBytes": total,
    }


def _counts(folder_ids: Iterable[int]) -> dict[int, tuple[int, int]]:
    out: dict[int, tuple[int, int]] = {}
    for row in DocumentFile.objects.filter(folder_id__in=list(folder_ids)).values_list("folder_id", "size_bytes"):
        n, total = out.get(row[0], (0, 0))
        out[row[0]] = (n + 1, total + row[1])
    return out


def visible_folders(caller: HrCaller, may_edit: bool) -> QuerySet:
    qs = DocumentFolder.objects.prefetch_related("shares").select_related("owner")
    if may_edit or caller.is_operator:
        return qs
    q = Q(share_scope=ShareScope.EVERYONE) | Q(share_scope=ShareScope.EMPLOYEE_GROUP)
    me = caller.employee
    if me is not None:
        q |= Q(owner_id=me.id)
        if me.department_id:
            q |= Q(share_scope=ShareScope.DEPARTMENT, shares__target=me.department.name)
        if me.office_id:
            q |= Q(share_scope=ShareScope.OFFICES, shares__target=me.office.name)
    return qs.filter(q).distinct()


def list_folders(caller: HrCaller, may_edit: bool, params) -> list[dict]:
    qs = visible_folders(caller, may_edit)
    if params.get("from"):
        qs = qs.filter(created_at__date__gte=_date(params["from"], "from"))
    if params.get("to"):
        qs = qs.filter(created_at__date__lte=_date(params["to"], "to"))
    rows = list(qs)
    counts = _counts(f.id for f in rows)
    return [_folder_json(f, counts) for f in rows]


def get_folder(caller: HrCaller, may_edit: bool, folder_id: int) -> DocumentFolder:
    folder = visible_folders(caller, may_edit).filter(id=folder_id).first()
    if folder is None:
        raise HrError("not found", "not_found", 404)
    return folder


def folder_json(folder: DocumentFolder) -> dict:
    return _folder_json(folder, _counts([folder.id]))


def create_folder(caller: HrCaller, body: dict) -> DocumentFolder:
    now = timezone.now()
    folder = DocumentFolder.objects.create(name=_text(body, "name", required=True, limit=200),
                                           description=_text(body, "description") or "", owner=caller.employee,
                                           share_scope=ShareScope.EVERYONE, created_at=now, updated_at=now)
    return folder


def update_folder(folder: DocumentFolder, body: dict) -> DocumentFolder:
    if "name" in body:
        folder.name = _text(body, "name", required=True, limit=200)
    if "description" in body:
        folder.description = _text(body, "description") or ""
    folder.updated_at = timezone.now()
    folder.save(update_fields=["name", "description", "updated_at"])
    return folder


@transaction.atomic
def share_folder(folder: DocumentFolder, body: dict) -> DocumentFolder:
    share = body.get("share") if isinstance(body.get("share"), dict) else body
    scope = _choice(share, "scope", ShareScope.values, ShareScope.EVERYONE)
    targets = share.get("targets") or []
    if not isinstance(targets, list) or any(not isinstance(t, str) or len(t) > 200 for t in targets):
        raise HrError("targets: a list of names", "validation", 400, {"targets": "list"})
    folder.share_scope = scope
    folder.updated_at = timezone.now()
    folder.save(update_fields=["share_scope", "updated_at"])
    folder.shares.all().delete()
    if scope != ShareScope.EVERYONE:
        DocumentShare.objects.bulk_create([DocumentShare(folder=folder, target=t.strip()) for t in dict.fromkeys(targets) if t.strip()])
    return folder


@transaction.atomic
def delete_folder(folder: DocumentFolder) -> None:
    for file in folder.files.all():
        _unlink(file)
    folder.delete()


# ------------------------------------------------------------------ documents: files

def file_json(file: DocumentFile) -> dict:
    ext = file.name.rsplit(".", 1)[-1].lower() if "." in file.name else ""
    return {
        "id": file.id, "legacyId": file.legacy_id, "folderId": file.folder_id,
        "employeeId": employee_ref(file.employee) if file.employee_id else None,
        "name": file.name, "kind": KIND_OF.get(ext, "other"), "mimeType": file.mime, "sizeBytes": file.size_bytes,
        "sha256": file.sha256, "uploadedById": employee_ref(file.uploaded_by),
        "uploadedAt": local(file.uploaded_at).date().isoformat(),
    }


def list_files(folder: DocumentFolder) -> list[dict]:
    return [file_json(f) for f in folder.files.select_related("uploaded_by", "employee").order_by("uploaded_at", "id")]


def store_upload(uploaded, caller: HrCaller, folder: Optional[DocumentFolder] = None,
                 employee: Optional[EmployeeProfile] = None) -> DocumentFile:
    """Checks and keeps one uploaded file (django UploadedFile) for a folder or an employee (hrapp/apps/hr/files.py)."""
    name, mime, chunks, size, sha = hr_files.read_upload(uploaded)
    file = DocumentFile(folder=folder, employee=employee, name=name, mime=mime, size_bytes=size, sha256=sha,
                        uploaded_by=caller.employee, uploaded_at=timezone.now())
    with transaction.atomic():
        file.save()
        file.stored_name = f"{file.id}-{file.sha256[:16]}"
        hr_files.keep(file.stored_name, chunks)
        file.save(update_fields=["stored_name"])
    return file


def stored_path(file: DocumentFile) -> Path:
    return hr_files.path_of(file.stored_name)


def _unlink(file: DocumentFile) -> None:
    hr_files.forget(file.stored_name)


def visible_file(caller: HrCaller, may_edit_folders: bool, file_id: int) -> DocumentFile:
    """A file the caller may see: in a visible folder, or an employee document within the caller's scope."""
    file = DocumentFile.objects.select_related("folder", "employee", "uploaded_by").filter(id=file_id).first()
    if file is None:
        raise HrError("not found", "not_found", 404)
    if file.folder_id:
        if not visible_folders(caller, may_edit_folders).filter(id=file.folder_id).exists():
            raise HrError("not found", "not_found", 404)
    elif not caller.visible().filter(id=file.employee_id).exists():
        raise HrError("not found", "not_found", 404)
    return file


def rename_file(file: DocumentFile, body: dict) -> DocumentFile:
    name = hr_files.safe_name(_text(body, "name", required=True, limit=255) or "", 255)
    if not name:
        raise HrError("name is required", "validation", 400, {"name": "required"})
    old_ext = file.name.rsplit(".", 1)[-1].lower() if "." in file.name else ""
    new_ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if old_ext != new_ext:
        raise HrError("the extension stays", "validation", 400, {"name": "extension"})
    file.name = name
    file.save(update_fields=["name"])
    return file


def delete_file(file: DocumentFile) -> None:
    _unlink(file)
    file.delete()


def employee_files(caller: HrCaller, employee_id: int) -> list[dict]:
    if not caller.visible().filter(id=employee_id).exists():
        raise HrError("not found", "not_found", 404)
    return [file_json(f) for f in DocumentFile.objects.filter(employee_id=employee_id).select_related("uploaded_by", "employee")]


# ------------------------------------------------------------------ news

def news_json(article: NewsArticle) -> dict:
    return {
        "id": article.id, "legacyId": article.legacy_id, "title": article.title, "body": article.body,
        "authorId": employee_ref(article.author), "authorName": article.author.full_name if article.author else "",
        "status": article.status, "share": article.share,
        "departmentId": article.department_id, "coverUrl": article.cover_url, "date": article.date.isoformat(),
        "createdAt": article.created_at.isoformat(), "updatedAt": article.updated_at.isoformat(),
    }


def visible_news(caller: HrCaller, may_edit: bool) -> QuerySet:
    qs = NewsArticle.objects.select_related("author")
    if may_edit or caller.is_operator:
        return qs
    q = Q(status=NewsStatus.PUBLISHED, share=NewsShare.EVERYONE)
    me = caller.employee
    if me is not None:
        if me.reports.exists():
            q |= Q(status=NewsStatus.PUBLISHED, share=NewsShare.MANAGERS)
        if me.department_id:
            q |= Q(status=NewsStatus.PUBLISHED, share=NewsShare.DEPARTMENT) & (Q(department_id=me.department_id) | Q(department__isnull=True))
        q |= Q(author_id=me.id)                                        # one's own drafts
    return qs.filter(q)


def list_news(caller: HrCaller, may_edit: bool, params) -> list[dict]:
    qs = visible_news(caller, may_edit)
    if params.get("status"):
        qs = qs.filter(status=_choice(params, "status", NewsStatus.values))
    if params.get("from"):
        qs = qs.filter(date__gte=_date(params["from"], "from"))
    if params.get("to"):
        qs = qs.filter(date__lte=_date(params["to"], "to"))
    if params.get("q"):
        needle = str(params["q"]).strip()[:200]
        qs = qs.filter(Q(title__icontains=needle) | Q(body__icontains=needle))
    return [news_json(a) for a in qs.order_by("-created_at", "-id")]


def get_news(caller: HrCaller, may_edit: bool, article_id: int) -> NewsArticle:
    article = visible_news(caller, may_edit).filter(id=article_id).first()
    if article is None:
        raise HrError("not found", "not_found", 404)
    return article


def _apply_news(article: NewsArticle, body: dict, caller: HrCaller) -> None:
    if "title" in body:
        article.title = _text(body, "title", required=True, limit=300) or ""
    if "body" in body:
        article.body = sanitise_html(str(body.get("body") or ""))
    if "status" in body:
        article.status = _choice(body, "status", NewsStatus.values) or NewsStatus.DRAFT
    if "share" in body:
        article.share = _choice(body, "share", NewsShare.values) or NewsShare.EVERYONE
    if "coverUrl" in body:
        cover = body.get("coverUrl")
        if cover is not None and (not isinstance(cover, str) or len(cover) > 2_000_000 or not re.match(r"^(https?:|data:image/)", cover)):
            raise HrError("coverUrl: an http(s) or data:image URL", "validation", 400, {"coverUrl": "url"})
        article.cover_url = cover
    if article.share == NewsShare.DEPARTMENT:
        wanted = body.get("departmentId")
        if wanted is not None and not (str(wanted).isdigit() and Department.objects.filter(id=int(wanted)).exists()):
            raise HrError("departmentId: no such department", "validation", 400, {"departmentId": "unknown"})
        if wanted is not None:
            article.department_id = int(wanted)
        elif article.department_id is None:
            article.department_id = caller.employee.department_id if caller.employee else None
    else:
        article.department_id = None


def create_news(caller: HrCaller, body: dict) -> NewsArticle:
    now = timezone.now()
    article = NewsArticle(author=caller.employee, date=company_date(), created_at=now, updated_at=now)
    if "title" not in body:
        raise HrError("title is required", "validation", 400, {"title": "required"})
    _apply_news(article, body, caller)
    article.save()
    return article


def update_news(article: NewsArticle, body: dict, caller: HrCaller) -> NewsArticle:
    was = article.status
    _apply_news(article, body, caller)
    now = timezone.now()
    article.updated_at = now
    if article.status == NewsStatus.PUBLISHED and was != NewsStatus.PUBLISHED or article.status == NewsStatus.DRAFT:
        article.date = company_date()
    article.save()
    return article


# ------------------------------------------------------------------ checklists

def template_json(t: ChecklistTemplate) -> dict:
    return {"id": t.id, "legacyId": t.legacy_id, "kind": t.kind, "name": t.name, "description": t.description,
            "isDefault": t.is_default, "createdAt": local(t.created_at).date().isoformat()}


def template_task_json(t: ChecklistTemplateTask) -> dict:
    return {"id": t.id, "legacyId": t.legacy_id, "templateId": t.template_id, "order": t.order, "name": t.name,
            "type": t.type, "assigneeMode": t.assignee_mode, "assigneeId": employee_ref(t.assignee),
            "dueOffsetDays": t.due_offset_days, "dueAnchor": t.due_anchor, "description": t.description}


def run_task_json(t: ChecklistRunTask) -> dict:
    return {"id": t.id, "legacyId": t.legacy_id, "runId": t.run_id, "order": t.order, "name": t.name, "type": t.type,
            "assigneeMode": t.assignee_mode, "assigneeId": employee_ref(t.assignee),
            "dueDate": t.due_date.isoformat() if t.due_date else None, "description": t.description,
            "completed": t.completed, "completedAt": t.completed_at.isoformat() if t.completed_at else None}


def run_json(run: ChecklistRun, tasks: Optional[list[ChecklistRunTask]] = None) -> dict:
    tasks = list(run.tasks.select_related("assignee").order_by("order", "id")) if tasks is None else tasks
    tasks = [t for t in tasks if t.archived_at is None]            # the archive is not part of the checklist's progress
    done = sum(1 for t in tasks if t.completed)
    total = len(tasks)
    return {"id": run.id, "legacyId": run.legacy_id, "kind": run.kind, "employeeId": employee_ref(run.employee),
            "templateId": run.template_id, "office": run.office, "keyDate": run.key_date.isoformat(),
            "status": run.status, "startedAt": run.started_at.isoformat() if run.started_at else None,
            "completedAt": run.completed_at.isoformat() if run.completed_at else None,
            "tasks": [run_task_json(t) for t in tasks], "done": done, "total": total,
            "percent": 0 if total == 0 else round(done * 100 / total)}


def list_templates(kind: Optional[str]) -> list[dict]:
    qs = ChecklistTemplate.objects.all()
    if kind:
        qs = qs.filter(kind=_choice({"kind": kind}, "kind", ChecklistKind.values))
    return [template_json(t) for t in qs]


def get_template(template_id: int) -> ChecklistTemplate:
    t = ChecklistTemplate.objects.filter(id=template_id).first()
    if t is None:
        raise HrError("not found", "not_found", 404)
    return t


@transaction.atomic
def create_template(body: dict) -> ChecklistTemplate:
    t = ChecklistTemplate.objects.create(kind=_choice(body, "kind", ChecklistKind.values) or ChecklistKind.ONBOARDING,
                                         name=_text(body, "name", required=True, limit=200) or "",
                                         description=_text(body, "description", limit=2000) or "", created_at=timezone.now())
    if body.get("isDefault"):
        _make_default(t)
    return t


def _make_default(t: ChecklistTemplate) -> None:
    """«Asosiy (avtomatik)»: one template per kind starts by itself (vazifalar.default_template)."""
    ChecklistTemplate.objects.filter(kind=t.kind, is_default=True).exclude(id=t.id).update(is_default=False)
    ChecklistTemplate.objects.filter(id=t.id).update(is_default=True)
    t.is_default = True


@transaction.atomic
def update_template(t: ChecklistTemplate, body: dict) -> ChecklistTemplate:
    if "name" in body:
        t.name = _text(body, "name", required=True, limit=200) or ""
    if "description" in body:
        t.description = _text(body, "description", limit=2000) or ""
    t.save(update_fields=["name", "description"])
    if "isDefault" in body:
        if body.get("isDefault"):
            _make_default(t)
        else:
            ChecklistTemplate.objects.filter(id=t.id).update(is_default=False)
            t.is_default = False
    return t


def _apply_task_fields(task, body: dict, create: bool) -> None:
    if "name" in body or create:
        task.name = _text(body, "name", required=True, limit=300) or ""
    if "type" in body:
        task.type = _choice(body, "type", TaskType.values) or TaskType.CHECKLIST
    if "assigneeMode" in body:
        task.assignee_mode = _choice(body, "assigneeMode", AssigneeMode.values) or AssigneeMode.HR_MANAGER
    if "assigneeId" in body:
        task.assignee = find_employee(body.get("assigneeId")) if task.assignee_mode == AssigneeMode.SPECIFIC else None
    if "description" in body:
        task.description = sanitise_html(str(body.get("description") or ""), 16 * 1024)


def list_template_tasks(t: ChecklistTemplate, q: str = "") -> list[dict]:
    qs = t.tasks.select_related("assignee")
    if q:
        qs = qs.filter(name__icontains=q.strip()[:200])
    return [template_task_json(x) for x in qs]


def create_template_task(t: ChecklistTemplate, body: dict) -> ChecklistTemplateTask:
    task = ChecklistTemplateTask(template=t, order=(t.tasks.aggregate(m=models_max("order"))["m"] or 0) + 1)
    _apply_task_fields(task, body, True)
    _apply_due_rule(task, body)
    task.save()
    return task


def _apply_due_rule(task: ChecklistTemplateTask, body: dict) -> None:
    if "dueOffsetDays" in body:
        try:
            task.due_offset_days = max(0, int(body.get("dueOffsetDays") or 0))
        except (TypeError, ValueError):
            raise HrError("dueOffsetDays: a number of days", "validation", 400, {"dueOffsetDays": "int"})
    if "dueAnchor" in body:
        task.due_anchor = _choice(body, "dueAnchor", DueAnchor.values) or DueAnchor.ON


def get_template_task(task_id: int) -> ChecklistTemplateTask:
    task = ChecklistTemplateTask.objects.select_related("template").filter(id=task_id).first()
    if task is None:
        raise HrError("not found", "not_found", 404)
    return task


def update_template_task(task: ChecklistTemplateTask, body: dict) -> ChecklistTemplateTask:
    _apply_task_fields(task, body, False)
    _apply_due_rule(task, body)
    task.save()
    return task


@transaction.atomic
def reorder_template_tasks(t: ChecklistTemplate, body: dict) -> None:
    ids = body.get("ids")
    if not isinstance(ids, list):
        raise HrError("ids: the tasks in their new order", "validation", 400, {"ids": "list"})
    own = {task.id: task for task in t.tasks.all()}
    wanted = [int(i) for i in ids if str(i).isdigit()]
    if set(wanted) != set(own) or len(wanted) != len(own):
        raise HrError("ids must name every task of the template once", "validation", 400, {"ids": "mismatch"})
    for index, task_id in enumerate(wanted, start=1):
        ChecklistTemplateTask.objects.filter(id=task_id).update(order=index)


def reorder_by_task_ids(body: dict) -> ChecklistTemplate:
    """The same without naming the template: it is the one the first task belongs to (what the UI's drag sends)."""
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or not str(ids[0]).isdigit():
        raise HrError("ids: the tasks in their new order", "validation", 400, {"ids": "list"})
    template = get_template_task(int(ids[0])).template
    reorder_template_tasks(template, body)
    return template


def visible_runs(caller: HrCaller) -> QuerySet:
    return ChecklistRun.objects.select_related("employee").filter(employee__in=caller.visible())


def list_runs(caller: HrCaller, params) -> list[dict]:
    qs = visible_runs(caller)
    if params.get("kind"):
        qs = qs.filter(kind=_choice(params, "kind", ChecklistKind.values))
    if params.get("office"):
        qs = qs.filter(office=str(params["office"])[:200])
    if params.get("status"):
        qs = qs.filter(status=_choice(params, "status", RunStatus.values))
    runs = list(qs.prefetch_related("tasks__assignee"))
    out = [run_json(r, sorted(r.tasks.all(), key=lambda x: (x.order, x.id))) for r in runs]
    if params.get("q"):
        needle = str(params["q"]).strip().lower()[:200]
        names = {r.id: f"{r.employee.first_name} {r.employee.last_name}".lower() for r in runs}
        out = [row for row in out if needle in names[row["id"]] or any(needle in t["name"].lower() for t in row["tasks"])]
    return out


def get_run(caller: HrCaller, run_id: int) -> ChecklistRun:
    run = visible_runs(caller).filter(id=run_id).first()
    if run is None:
        raise HrError("not found", "not_found", 404)
    return run


def _due_date(key: date, anchor: str, offset: int) -> date:
    if anchor == DueAnchor.BEFORE:
        return key - timedelta(days=offset)
    if anchor == DueAnchor.AFTER:
        return key + timedelta(days=offset)
    return key


def _resolve_assignee(mode: str, employee: EmployeeProfile, specific: Optional[EmployeeProfile], caller: HrCaller):
    from .vazifalar import resolve
    return resolve(mode, employee, specific, caller)                # HR_MANAGER: who started it, else HR (vazifalar)


@transaction.atomic
def start_run(caller: HrCaller, body: dict) -> ChecklistRun:
    """A run for one employee from a template: its tasks copied with their due dates computed from the key date."""
    from .vazifalar import start_from_template
    employee = find_employee(body.get("employeeId"))
    if employee is None or not caller.visible().filter(id=employee.id).exists():
        raise HrError("not found", "not_found", 404)
    template = None
    if body.get("templateId"):
        template = ChecklistTemplate.objects.filter(id=int(body["templateId"])).first() if str(body["templateId"]).isdigit() else None
        if template is None:
            raise HrError("template not found", "not_found", 404)
    kind = _choice(body, "kind", ChecklistKind.values, template.kind if template else ChecklistKind.ONBOARDING)
    key = _date(body.get("keyDate") or company_today(), "keyDate")
    return start_from_template(employee, template, kind, key, caller, office=_text(body, "office", limit=200) or "")


def update_run(run: ChecklistRun, body: dict) -> ChecklistRun:
    if "office" in body:
        run.office = _text(body, "office", limit=200) or ""
    if "keyDate" in body:
        run.key_date = _date(body["keyDate"], "keyDate")
    if "status" in body:
        run.status = _choice(body, "status", RunStatus.values) or run.status
        run.completed_at = timezone.now() if run.status == RunStatus.COMPLETED else None
    run.save()
    return run


def _refresh_run_status(run: ChecklistRun) -> None:
    """Progress drives the status: none done = NOT_STARTED, some = IN_PROGRESS, all = COMPLETED."""
    every = list(run.tasks.values_list("completed", "archived_at"))
    tasks = [done for done, archived in every if archived is None]   # an archived task neither holds a run open nor closes it
    if every and not tasks:                                         # all put away: done if any of them was done
        tasks = [done for done, _ in every]
        if not any(tasks):
            tasks = []
    done = sum(1 for c in tasks if c)
    if tasks and done == len(tasks):
        run.status, run.completed_at = RunStatus.COMPLETED, timezone.now()
    elif done:
        run.status, run.completed_at = RunStatus.IN_PROGRESS, None
    else:
        run.status, run.completed_at = RunStatus.NOT_STARTED, None
    run.save(update_fields=["status", "completed_at"])


def _assign_by_mode(task: ChecklistRunTask, caller: Optional[HrCaller]) -> None:
    """A run task whose assignee is a role (the employee, the line manager, HR) gets the person behind that role."""
    if caller is not None and task.assignee_mode != AssigneeMode.SPECIFIC:
        task.assignee = _resolve_assignee(task.assignee_mode, task.run.employee, None, caller)


def create_run_task(run: ChecklistRun, body: dict, caller: Optional[HrCaller] = None) -> ChecklistRunTask:
    task = ChecklistRunTask(run=run, order=(run.tasks.aggregate(m=models_max("order"))["m"] or 0) + 1,
                            assignee_mode=AssigneeMode.SPECIFIC, created_at=timezone.now(),
                            created_by_id=caller.user_id if caller is not None else None)
    _apply_task_fields(task, body, True)
    _assign_by_mode(task, caller)
    if body.get("dueDate"):
        task.due_date = _date(body["dueDate"], "dueDate")
    task.save()
    _refresh_run_status(run)
    return task


def get_run_task(task_id: int) -> ChecklistRunTask:
    task = ChecklistRunTask.objects.select_related("run__employee", "assignee").filter(id=task_id).first()
    if task is None:
        raise HrError("not found", "not_found", 404)
    return task


def may_touch_task(caller: HrCaller, task: ChecklistRunTask, may_edit: bool) -> bool:
    """Who may change a run task: `.edit` within scope, or its own assignee (own to-dos are always one's own)."""
    if caller.employee is not None and task.assignee_id == caller.employee.id:
        return True
    return may_edit and visible_runs(caller).filter(id=task.run_id).exists()


def update_run_task(task: ChecklistRunTask, body: dict, caller: Optional[HrCaller] = None) -> ChecklistRunTask:
    before = (task.assignee_id, task.due_date)
    _apply_task_fields(task, body, False)
    if "assigneeMode" in body:
        _assign_by_mode(task, caller)
    if "dueDate" in body:
        task.due_date = _date(body["dueDate"], "dueDate") if body.get("dueDate") else None
    if task.assignee_id != before[0]:
        task.notified_at = None                     # a new assignee is told in the bot afresh (vazifalar.notify_new)
    if task.due_date != before[1]:
        task.reminded_before = task.reminded_due = None
    task.save()
    return task


def set_task_completed(task: ChecklistRunTask, body: dict, user_id: Optional[int]) -> ChecklistRunTask:
    completed = bool(body.get("completed", True))
    task.completed = completed
    task.completed_at = date.fromisoformat(company_today()) if completed else None
    task.completed_by_id = user_id if completed else None
    task.save(update_fields=["completed", "completed_at", "completed_by"])
    _refresh_run_status(task.run)
    return task


def delete_run_task(task: ChecklistRunTask) -> None:
    run = task.run
    task.delete()
    _refresh_run_status(run)


def list_todos(caller: HrCaller, params) -> list[dict]:
    if caller.employee is None:
        return []
    qs = (ChecklistRunTask.objects.select_related("run__employee", "assignee")
          .filter(assignee_id=caller.employee.id, archived_at__isnull=True))
    status = params.get("status") or ""
    if status == "COMPLETED":
        qs = qs.filter(completed=True)
    elif status == "IN_PROGRESS":
        qs = qs.filter(completed=False)
    if params.get("q"):
        qs = qs.filter(name__icontains=str(params["q"]).strip()[:200])
    return [{**run_task_json(t), "runKind": t.run.kind, "runEmployeeId": employee_ref(t.run.employee)}
            for t in qs.order_by("completed", "due_date", "id")]


def models_max(field: str):
    from django.db.models import Max
    return Max(field)
