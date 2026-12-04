"""The documents module of HR (documents, news, checklists): model constraints, one happy path per endpoint through
django.test.Client, and the permission matrix (no session → 401, view-only → 403 on writes, out of scope → 404)."""

from __future__ import annotations

import json
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client
from django.utils import timezone

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import Department, EmployeeProfile, RoleScope
from hrapp.apps.hr.documents import services
from hrapp.apps.hr.documents.models import (ChecklistRun, ChecklistRunTask, ChecklistTemplate, ChecklistTemplateTask,
                                              DocumentFile, DocumentFolder, DocumentShare, NewsArticle)
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
SECTIONS = ("documents_module", "documents", "news", "checklists")


# ------------------------------------------------------------------ the people of the tests

@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


@pytest.fixture(autouse=True)
def _files_in_tmp(settings, tmp_path):
    settings.HR_FILES_DIR = str(tmp_path / "hr-files")


def employee(legacy_id: str, first: str, last: str = "Xodim", **more) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, **more)


def role(key: str, permissions: list[str], scope: str) -> Role:
    made = Role.objects.create(key=key, name=key)
    RolePermission.objects.bulk_create([RolePermission(role=made, permission=p) for p in permissions])
    RoleScope.objects.create(role=made, scope=scope)
    return made


def account(name: str, role_key: str, profile: EmployeeProfile) -> WebUser:
    user = WebUser.objects.create_user(name, GOOD, name.title(), None, [role_key])
    profile.web_user = user
    profile.save(update_fields=["web_user"])
    return user


class Browser:
    """A signed-in browser: JSON posts with the session's CSRF header, as the HR pages send them."""

    def __init__(self, login: str | None = None):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        self.csrf = ""
        if login:
            r = self.client.post("/api/auth/login", json.dumps({"login": login, "password": GOOD}), content_type="application/json")
            assert r.status_code == 200, r.content
            self.csrf = r.json()["csrf"]

    def get(self, path: str, **query):
        return self.client.get("/api/hr/" + path, query)

    def post(self, path: str, body: dict | None = None):
        return self.client.post("/api/hr/" + path, json.dumps(body or {}), content_type="application/json",
                                HTTP_X_CSRF_TOKEN=self.csrf)

    def upload(self, path: str, name: str = "shartnoma.pdf", content: bytes = PDF, mime: str = "application/pdf"):
        return self.client.post("/api/hr/" + path, {"file": SimpleUploadedFile(name, content, mime)}, HTTP_X_CSRF_TOKEN=self.csrf)


@pytest.fixture
def world(db):
    """HR admin (everything, ALL), a viewer (view only, ALL), a team lead (everything, TEAM: herself and one report)
    and a member (everything, SELF); `other` is an employee outside the lead's team."""
    # COORDINATOR REQUEST (the auth module's tests do the same): accounts' CHECK on web_role_permissions takes two
    # segments only, so no `hr.<section>.view` grant can be stored until an accounts migration relaxes it. Relaxed here
    # inside the test's own transaction (rolled back with it).
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
        cur.execute("ALTER TABLE web_role_permissions ADD CONSTRAINT web_role_permissions_permission_check "
                    "CHECK (permission = '*' OR permission ~ %s)", [r"^[a-z][a-z_]*(\.[a-z_]+)*\.([a-z_]+|\*)$"])
    every = [f"hr.{s}.{a}" for s in SECTIONS for a in ("view", "edit")]
    role("hr_admin_t", ["hr.*"], "ALL")
    role("hr_viewer_t", [f"hr.{s}.view" for s in SECTIONS], "ALL")
    role("hr_lead_t", every, "TEAM")
    role("hr_member_t", every, "SELF")
    it = Department.objects.create(key="it", name="IT")
    people = {
        "admin": employee("emp-t01", "Admin"),
        "viewer": employee("emp-t02", "Kuzatuvchi"),
        "lead": employee("emp-t03", "Rahbar", department=it),
        "member": employee("emp-t05", "Azo"),
        "other": employee("emp-t06", "Begona"),
    }
    people["junior"] = employee("emp-t04", "Kichik", manager=people["lead"], department=it)
    account("hradmin", "hr_admin_t", people["admin"])
    account("hrviewer", "hr_viewer_t", people["viewer"])
    account("hrlead", "hr_lead_t", people["lead"])
    account("hrmember", "hr_member_t", people["member"])
    return type("World", (), {**people, "it": it})


@pytest.fixture
def admin(world):
    return Browser("hradmin")


def folder_of(admin: Browser, name: str = "Soliq hujjatlari") -> int:
    r = admin.post("documents/folders/create", {"name": name, "description": "Hisobotlar"})
    assert r.status_code == 201, r.content
    return r.json()["id"]


def template_with_tasks(admin: Browser) -> tuple[int, list[int]]:
    tid = admin.post("checklists/templates/create", {"kind": "onboarding", "name": "Ishga kiritish"}).json()["id"]
    tasks = []
    for body in ({"name": "Kutib olish", "assigneeMode": "LINE_MANAGER", "dueOffsetDays": 1, "dueAnchor": "BEFORE"},
                 {"name": "Pasport nusxasi", "type": "UPLOAD", "assigneeMode": "EMPLOYEE", "dueOffsetDays": 3, "dueAnchor": "AFTER"},
                 {"name": "Ish o'rni", "assigneeMode": "HR_MANAGER"}):
        r = admin.post(f"checklists/templates/{tid}/tasks/create", body)
        assert r.status_code == 201, r.content
        tasks.append(r.json()["id"])
    return tid, tasks


# ------------------------------------------------------------------ model constraints

@pytest.mark.django_db
def test_model_constraints_hold_in_the_database(world):
    now = timezone.now()
    folder = DocumentFolder.objects.create(name="A", created_at=now, updated_at=now, legacy_id="fld-x")
    bad = [
        lambda: DocumentFolder.objects.create(name="B", share_scope="nobody", created_at=now, updated_at=now),
        lambda: DocumentFolder.objects.create(name="B", created_at=now, updated_at=now, legacy_id="fld-x"),      # unique
        lambda: DocumentFile.objects.create(name="a.pdf", mime="application/pdf", size_bytes=1, uploaded_at=now),  # no owner
        lambda: DocumentFile.objects.create(folder=folder, employee=world.other, name="a.pdf", mime="application/pdf",
                                            size_bytes=1, uploaded_at=now),                                        # two owners
        lambda: DocumentFile.objects.create(folder=folder, name="a.pdf", mime="application/pdf", size_bytes=-1, uploaded_at=now),
        lambda: NewsArticle.objects.create(title="T", status="SENT", date=date(2026, 1, 1), created_at=now, updated_at=now),
        lambda: NewsArticle.objects.create(title="T", share="world", date=date(2026, 1, 1), created_at=now, updated_at=now),
        lambda: ChecklistTemplate.objects.create(kind="midboarding", name="T", created_at=now),
        lambda: ChecklistRun.objects.create(kind="onboarding", employee=world.other, key_date=date(2026, 1, 1), status="DONE"),
    ]
    for make in bad:
        with pytest.raises(IntegrityError), transaction.atomic():
            make()
    DocumentShare.objects.create(folder=folder, target="IT")
    template = ChecklistTemplate.objects.create(kind="onboarding", name="T", created_at=now)
    run = ChecklistRun.objects.create(kind="onboarding", employee=world.other, key_date=date(2026, 1, 1))
    more = [
        lambda: DocumentShare.objects.create(folder=folder, target="IT"),
        lambda: ChecklistTemplateTask.objects.create(template=template, order=1, name="x", type="ESSAY"),
        lambda: ChecklistTemplateTask.objects.create(template=template, order=1, name="x", due_anchor="NEVER"),
        lambda: ChecklistTemplateTask.objects.create(template=template, order=1, name="x", due_offset_days=-1),
        lambda: ChecklistRunTask.objects.create(run=run, order=1, name="x", assignee_mode="ANYONE"),
    ]
    for make in more:
        with pytest.raises(IntegrityError), transaction.atomic():
            make()
    assert DocumentFile.objects.create(employee=world.other, name="a.pdf", mime="application/pdf", size_bytes=1, uploaded_at=now).id


def test_news_html_is_sanitised_and_uploads_are_checked():
    clean = services.sanitise_html('<p onclick="x()">Salom <script>alert(1)</script><a href="javascript:x">a</a>'
                                   '<a href="https://example.uz">b</a><img src=x onerror=y></p>')
    assert clean == '<p>Salom <a>a</a><a href="https://example.uz" rel="noopener">b</a></p>'
    assert services.check_upload("a.PDF", "application/pdf", 10) == "application/pdf"
    for name, mime, size, status in (("a.exe", "application/octet-stream", 10, 415), ("a.pdf", "text/html", 10, 415),
                                     ("a.pdf", "application/pdf", 0, 400), ("a.pdf", "application/pdf", services.MAX_FILE_BYTES + 1, 413)):
        with pytest.raises(services.HrError) as refused:
            services.check_upload(name, mime, size)
        assert refused.value.status == status


# ------------------------------------------------------------------ documents: happy paths

@pytest.mark.django_db
def test_folders_are_made_changed_shared_and_deleted(admin, world):
    fid = folder_of(admin)
    listed = admin.get("documents/folders").json()["items"]
    assert [f["id"] for f in listed] == [fid] and listed[0]["createdById"] == "emp-t01"
    assert listed[0]["share"] == {"scope": "everyone", "targets": []} and listed[0]["fileCount"] == 0
    assert admin.get("documents/folders", **{"from": "2999-01-01"}).json()["items"] == []
    assert admin.get(f"documents/folders/{fid}").json()["name"] == "Soliq hujjatlari"
    changed = admin.post(f"documents/folders/{fid}/update", {"name": "Soliq", "description": ""})
    assert changed.status_code == 200 and changed.json()["name"] == "Soliq" and changed.json()["description"] == ""
    shared = admin.post(f"documents/folders/{fid}/share", {"share": {"scope": "department", "targets": ["IT", "IT"]}})
    assert shared.status_code == 200 and shared.json()["share"] == {"scope": "department", "targets": ["IT"]}
    assert admin.post(f"documents/folders/{fid}/share", {"scope": "galaxy"}).status_code == 400
    assert admin.post("documents/folders/create", {"name": " "}).json()["fields"] == {"name": "required"}
    assert admin.post(f"documents/folders/{fid}/delete").json() == {"ok": True}
    assert admin.get(f"documents/folders/{fid}").status_code == 404 and not DocumentFolder.objects.exists()


@pytest.mark.django_db
def test_files_are_uploaded_listed_downloaded_renamed_and_deleted(admin, world):
    fid = folder_of(admin)
    up = admin.upload(f"documents/folders/{fid}/upload")
    assert up.status_code == 201, up.content
    file = up.json()
    assert file["name"] == "shartnoma.pdf" and file["kind"] == "pdf" and file["sizeBytes"] == len(PDF) and file["folderId"] == fid
    assert [f["id"] for f in admin.get(f"documents/folders/{fid}/files").json()["items"]] == [file["id"]]
    assert admin.get(f"documents/folders/{fid}").json()["totalBytes"] == len(PDF)
    got = admin.get(f"documents/files/{file['id']}/download")
    assert got.status_code == 200 and b"".join(got.streaming_content) == PDF
    assert "attachment" in got["Content-Disposition"] and got["X-Content-Type-Options"] == "nosniff"
    renamed = admin.post(f"documents/files/{file['id']}/rename", {"name": "yangi.pdf"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "yangi.pdf"
    assert admin.post(f"documents/files/{file['id']}/rename", {"name": "yangi.exe"}).status_code == 400
    assert admin.upload(f"documents/folders/{fid}/upload", "virus.exe", b"MZ", "application/octet-stream").status_code == 415
    assert admin.upload(f"documents/folders/{fid}/upload", "a.pdf", b"<html>", "text/html").status_code == 415
    stored = services.stored_path(DocumentFile.objects.get(id=file["id"]))
    assert admin.post(f"documents/files/{file['id']}/delete").json() == {"ok": True}
    assert not stored.exists() and admin.get(f"documents/files/{file['id']}/download").status_code == 404


@pytest.mark.django_db
def test_employee_documents_stay_out_of_the_audit_record(admin, world):
    up = admin.upload(f"documents/employees/{world.other.id}/upload", "pasport-begona.pdf")
    assert up.status_code == 201, up.content
    file = up.json()
    assert file["employeeId"] == "emp-t06" and file["folderId"] is None
    assert [f["id"] for f in admin.get(f"documents/employees/{world.other.id}/files").json()["items"]] == [file["id"]]
    assert admin.get(f"documents/files/{file['id']}/download").status_code == 200
    record = " ".join(str(d) for d in AuditEntry.objects.filter(kind__startswith="hr.documents.").values_list("detail", flat=True))
    assert "employee_file_uploaded" in " ".join(AuditEntry.objects.values_list("kind", flat=True))
    assert "pasport" not in record and "Begona" not in record and file["sha256"] not in record
    assert admin.post(f"documents/files/{file['id']}/delete").json() == {"ok": True}


# ------------------------------------------------------------------ news: happy paths

@pytest.mark.django_db
def test_news_is_written_published_changed_and_deleted(admin, world):
    made = admin.post("news/create", {"title": " Xavfsizlik siyosati ", "body": "<p>Salom<script>x()</script></p>",
                                      "share": "everyone", "status": "DRAFT", "coverUrl": None})
    assert made.status_code == 201, made.content
    article = made.json()
    assert article["title"] == "Xavfsizlik siyosati" and article["body"] == "<p>Salom</p>" and article["authorId"] == "emp-t01"
    assert article["authorName"]                                   # named for readers outside the author's scope
    nid = article["id"]
    assert admin.get(f"news/{nid}").json()["status"] == "DRAFT"
    assert Browser("hrviewer").get(f"news/{nid}").status_code == 404                       # a draft: editors only
    published = admin.post(f"news/{nid}/update", {"status": "PUBLISHED"})
    assert published.status_code == 200 and published.json()["status"] == "PUBLISHED"
    viewer = Browser("hrviewer")
    assert [a["id"] for a in viewer.get("news").json()["items"]] == [nid] and viewer.get(f"news/{nid}").status_code == 200
    assert [a["id"] for a in admin.get("news", q="salom", status="PUBLISHED").json()["items"]] == [nid]
    assert admin.get("news", q="yo'q narsa").json()["items"] == []
    assert admin.post("news/create", {"title": "T", "status": "SENT"}).status_code == 400
    assert admin.post("news/create", {"title": "T", "share": "department", "departmentId": 999999}).status_code == 400
    assert admin.post("news/create", {"body": "x"}).json()["fields"] == {"title": "required"}
    assert admin.post(f"news/{nid}/delete").json() == {"ok": True} and admin.get(f"news/{nid}").status_code == 404


@pytest.mark.django_db
def test_news_for_managers_and_a_department_reaches_only_them(admin, world):
    for title, share, extra in (("Rahbarlarga", "managers", {}), ("IT ga", "department", {"departmentId": world.it.id})):
        assert admin.post("news/create", {"title": title, "share": share, "status": "PUBLISHED", **extra}).status_code == 201
    titles = lambda who: sorted(a["title"] for a in Browser(who).get("news").json()["items"])   # noqa: E731
    assert titles("hrviewer") == []                                   # no reports, no department
    assert titles("hrmember") == ["IT ga", "Rahbarlarga"]             # hr.news.edit sees everything
    world.viewer.department = world.it
    world.viewer.save(update_fields=["department"])
    assert titles("hrviewer") == ["IT ga"]


# ------------------------------------------------------------------ checklists: happy paths

@pytest.mark.django_db
def test_templates_and_their_tasks(admin, world):
    tid, (first, second, third) = template_with_tasks(admin)
    assert [t["id"] for t in admin.get("checklists/templates", kind="onboarding").json()["items"]] == [tid]
    assert admin.get("checklists/templates", kind="offboarding").json()["items"] == []
    assert admin.get(f"checklists/templates/{tid}").json()["name"] == "Ishga kiritish"
    assert admin.post(f"checklists/templates/{tid}/update", {"name": "v.2", "description": "d"}).json()["name"] == "v.2"
    tasks = admin.get(f"checklists/templates/{tid}/tasks").json()["items"]
    assert [(t["id"], t["order"]) for t in tasks] == [(first, 1), (second, 2), (third, 3)]
    assert tasks[1]["type"] == "UPLOAD" and tasks[1]["dueOffsetDays"] == 3 and tasks[1]["dueAnchor"] == "AFTER"
    assert [t["id"] for t in admin.get(f"checklists/templates/{tid}/tasks", q="pasport").json()["items"]] == [second]
    changed = admin.post(f"checklists/template-tasks/{third}/update",
                         {"name": "Ish o'rnini tayyorlash", "assigneeMode": "SPECIFIC", "assigneeId": "emp-t06"})
    assert changed.status_code == 200 and changed.json()["assigneeId"] == "emp-t06"
    moved = admin.post(f"checklists/templates/{tid}/reorder", {"ids": [third, first, second]})
    assert [t["id"] for t in moved.json()["items"]] == [third, first, second]
    again = admin.post("checklists/template-tasks/reorder", {"ids": [second, third, first]})
    assert again.status_code == 200 and [t["id"] for t in again.json()["items"]] == [second, third, first]
    assert admin.post(f"checklists/templates/{tid}/reorder", {"ids": [first]}).status_code == 400
    assert admin.post(f"checklists/template-tasks/{first}/delete").json() == {"ok": True}
    assert admin.post(f"checklists/templates/{tid}/delete").json() == {"ok": True}
    assert not ChecklistTemplateTask.objects.exists() and admin.get(f"checklists/templates/{tid}").status_code == 404


@pytest.mark.django_db
def test_a_run_copies_its_template_and_progress_drives_its_status(admin, world):
    tid, _ = template_with_tasks(admin)
    started = admin.post("checklists/runs/start", {"employeeId": "emp-t04", "templateId": tid, "keyDate": "2026-03-10",
                                                   "office": "Bosh ofis"})
    assert started.status_code == 201, started.content
    run = started.json()
    assert run["kind"] == "onboarding" and run["employeeId"] == "emp-t04" and run["status"] == "NOT_STARTED" and run["total"] == 3
    by_name = {t["name"]: t for t in run["tasks"]}
    assert (by_name["Kutib olish"]["assigneeId"], by_name["Kutib olish"]["dueDate"]) == ("emp-t03", "2026-03-09")       # line manager
    assert (by_name["Pasport nusxasi"]["assigneeId"], by_name["Pasport nusxasi"]["dueDate"]) == ("emp-t04", "2026-03-13")
    assert (by_name["Ish o'rni"]["assigneeId"], by_name["Ish o'rni"]["dueDate"]) == ("emp-t01", "2026-03-10")           # who started it
    rid = run["id"]
    assert [r["id"] for r in admin.get("checklists/runs", kind="onboarding", office="Bosh ofis", q="kichik").json()["items"]] == [rid]
    assert admin.get("checklists/runs", kind="offboarding").json()["items"] == []
    assert admin.get(f"checklists/runs/{rid}").json()["percent"] == 0
    assert admin.post(f"checklists/runs/{rid}/update", {"office": "Filial", "keyDate": "2026-03-11"}).json()["office"] == "Filial"
    extra = admin.post(f"checklists/runs/{rid}/tasks", {"name": "Tushlik", "type": "CHECKLIST", "assigneeMode": "SPECIFIC",
                                                         "assigneeId": "emp-t01", "dueDate": "2026-03-12", "description": "<p>Birga</p>"})
    assert extra.status_code == 201 and extra.json()["order"] == 4 and extra.json()["assigneeId"] == "emp-t01"
    extra_id = extra.json()["id"]
    by_role = admin.post(f"checklists/runs/{rid}/tasks", {"name": "Anketa", "assigneeMode": "EMPLOYEE", "assigneeId": None, "dueDate": ""})
    assert by_role.status_code == 201 and by_role.json()["assigneeId"] == "emp-t04" and by_role.json()["dueDate"] is None
    # a template run's task is archived, not deleted (03.12): the old button refuses, the archive takes it out
    assert admin.post(f"checklists/tasks/{by_role.json()['id']}/delete").status_code == 409
    assert admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [by_role.json()["id"]]}).json()["done"] == 1
    assert admin.post(f"checklists/tasks/{extra_id}/update", {"name": "Jamoa tushligi", "dueDate": "2026-03-13"}).json()["dueDate"] == "2026-03-13"
    mine = admin.get("checklists/todos").json()["items"]
    assert sorted(t["name"] for t in mine) == ["Ish o'rni", "Jamoa tushligi"] and mine[0]["runEmployeeId"] == "emp-t04"
    done = admin.post(f"checklists/tasks/{extra_id}/complete", {"completed": True})
    assert done.status_code == 200 and done.json()["completed"] is True and done.json()["completedAt"]
    assert admin.get(f"checklists/runs/{rid}").json()["status"] == "IN_PROGRESS"
    assert [t["id"] for t in admin.get("checklists/todos", status="COMPLETED").json()["items"]] == [extra_id]
    assert len(admin.get("checklists/todos", status="IN_PROGRESS", q="ish").json()["items"]) == 1
    for task in run["tasks"]:
        assert admin.post(f"checklists/tasks/{task['id']}/complete", {"completed": True}).status_code == 200
    assert admin.get(f"checklists/runs/{rid}").json()["status"] == "COMPLETED"
    assert admin.post(f"checklists/tasks/{extra_id}/complete", {"completed": False}).json()["completedAt"] is None
    assert admin.post("checklists/tasks/bulk", {"action": "archive", "ids": [extra_id]}).json()["done"] == 1
    assert admin.get(f"checklists/runs/{rid}").json()["total"] == 3


# ------------------------------------------------------------------ the permission matrix

def seeded(admin: Browser, world) -> dict:
    """One of everything, made by the HR admin: ids for the matrix below. The run and the employee document belong to
    `other`, who is outside the lead's team."""
    fid = folder_of(admin)
    file = admin.upload(f"documents/folders/{fid}/upload").json()["id"]
    doc = admin.upload(f"documents/employees/{world.other.id}/upload").json()["id"]
    news = admin.post("news/create", {"title": "E'lon", "status": "PUBLISHED"}).json()["id"]
    tid, tasks = template_with_tasks(admin)
    run = admin.post("checklists/runs/start", {"employeeId": world.other.id, "templateId": tid, "keyDate": "2026-03-10"}).json()
    return {"folder": fid, "file": file, "doc": doc, "news": news, "template": tid, "ttask": tasks[0], "run": run["id"],
            "task": run["tasks"][0]["id"], "other": world.other.id}


READS = ["documents/folders", "documents/folders/{folder}", "documents/folders/{folder}/files",
         "documents/files/{file}/download", "documents/employees/{other}/files", "news", "news/{news}",
         "checklists/todos", "checklists/runs", "checklists/runs/{run}", "checklists/templates",
         "checklists/templates/{template}", "checklists/templates/{template}/tasks"]
WRITES = ["documents/folders/create", "documents/folders/{folder}/update", "documents/folders/{folder}/share",
          "documents/folders/{folder}/delete", "documents/files/{file}/rename", "documents/files/{file}/delete",
          "documents/files/{doc}/delete", "news/create", "news/{news}/update", "news/{news}/delete",
          "checklists/runs/start", "checklists/runs/{run}/update", "checklists/runs/{run}/tasks",
          "checklists/tasks/{task}/complete", "checklists/tasks/{task}/update", "checklists/tasks/{task}/delete",
          "checklists/templates/create", "checklists/templates/{template}/update", "checklists/templates/{template}/tasks/create",
          "checklists/templates/{template}/reorder", "checklists/templates/{template}/delete",
          "checklists/template-tasks/reorder", "checklists/template-tasks/{ttask}/update", "checklists/template-tasks/{ttask}/delete"]
UPLOADS = ["documents/folders/{folder}/upload", "documents/employees/{other}/upload"]


@pytest.mark.django_db
def test_without_a_session_every_route_answers_401(admin, world):
    ids = seeded(admin, world)
    nobody = Browser()
    for path in READS:
        assert nobody.get(path.format(**ids)).status_code == 401, path
    for path in WRITES:
        assert nobody.post(path.format(**ids), {"name": "x"}).status_code in (401, 403), path     # 403: no CSRF token either
    signed_out = Browser("hrviewer")
    signed_out.client.post("/api/auth/logout", "{}", content_type="application/json", HTTP_X_CSRF_TOKEN=signed_out.csrf)
    for path in WRITES + UPLOADS:
        probe = Client(HTTP_HOST="127.0.0.1")                                                 # CSRF aside: who are you?
        r = probe.post("/api/hr/" + path.format(**ids), json.dumps({"name": "x"}), content_type="application/json")
        assert r.status_code == 401, path
    assert DocumentFolder.objects.count() == 1 and NewsArticle.objects.count() == 1


@pytest.mark.django_db
def test_view_only_reads_everything_in_scope_and_is_refused_every_write(admin, world):
    ids = seeded(admin, world)
    viewer = Browser("hrviewer")
    for path in READS:
        assert viewer.get(path.format(**ids)).status_code == 200, path
    for path in WRITES:
        r = viewer.post(path.format(**ids), {"name": "x", "ids": [ids["ttask"]], "employeeId": ids["other"]})
        assert r.status_code == 403, (path, r.content)
    for path in UPLOADS:
        assert viewer.upload(path.format(**ids)).status_code == 403, path
    assert DocumentFile.objects.count() == 2 and ChecklistRunTask.objects.filter(completed=True).count() == 0
    assert ChecklistTemplateTask.objects.count() == 3 and NewsArticle.objects.get().title == "E'lon"


@pytest.mark.django_db
@pytest.mark.parametrize("login", ["hrlead", "hrmember"])
def test_outside_the_callers_scope_another_employee_is_404(admin, world, login):
    ids = seeded(admin, world)
    caller = Browser(login)
    assert caller.get(f"documents/employees/{ids['other']}/files").status_code == 404
    assert caller.upload(f"documents/employees/{ids['other']}/upload").status_code == 404
    assert caller.get(f"documents/files/{ids['doc']}/download").status_code == 404
    assert caller.post(f"documents/files/{ids['doc']}/rename", {"name": "x.pdf"}).status_code == 404
    assert caller.post(f"documents/files/{ids['doc']}/delete").status_code == 404
    assert caller.get(f"checklists/runs/{ids['run']}").status_code == 404
    assert caller.post(f"checklists/runs/{ids['run']}/update", {"office": "x"}).status_code == 404
    assert caller.post(f"checklists/runs/{ids['run']}/tasks", {"name": "x"}).status_code == 404
    assert caller.post("checklists/runs/start", {"employeeId": ids["other"]}).status_code == 404
    assert caller.post(f"checklists/tasks/{ids['task']}/update", {"name": "x"}).status_code == 404
    assert caller.post(f"checklists/tasks/{ids['task']}/delete").status_code == 404
    assert caller.get("checklists/runs").json()["items"] == []
    assert caller.get("documents/folders/999999").status_code == 404 and caller.get("news/999999").status_code == 404
    assert DocumentFile.objects.count() == 2 and ChecklistRun.objects.get().office == ""


@pytest.mark.django_db
def test_a_team_lead_reaches_her_reports_and_a_member_only_herself(admin, world):
    lead, member = Browser("hrlead"), Browser("hrmember")
    assert lead.upload(f"documents/employees/{world.junior.id}/upload").status_code == 201
    assert len(lead.get(f"documents/employees/{world.junior.id}/files").json()["items"]) == 1
    assert member.get(f"documents/employees/{world.junior.id}/files").status_code == 404
    assert member.upload(f"documents/employees/{world.member.id}/upload").status_code == 201
    run = lead.post("checklists/runs/start", {"employeeId": world.junior.id, "keyDate": "2026-04-01"})
    assert run.status_code == 201 and [r["id"] for r in lead.get("checklists/runs").json()["items"]] == [run.json()["id"]]
    assert member.get(f"checklists/runs/{run.json()['id']}").status_code == 404


@pytest.mark.django_db
def test_own_todos_are_ones_own_whatever_the_permissions(admin, world):
    """A task's assignee may complete it with no hr.checklists permission at all (SELF write on an own record)."""
    role("nothing_t", ["monitor.view"], "SELF")
    account("oddiy", "nothing_t", world.other)
    run = admin.post("checklists/runs/start", {"employeeId": world.junior.id, "keyDate": "2026-04-01"}).json()
    task = admin.post(f"checklists/runs/{run['id']}/tasks", {"name": "Imzolash", "assigneeMode": "SPECIFIC", "assigneeId": world.other.id}).json()
    theirs = admin.post(f"checklists/runs/{run['id']}/tasks", {"name": "Boshqa", "assigneeMode": "SPECIFIC", "assigneeId": world.lead.id}).json()
    plain = Browser("oddiy")
    assert [t["id"] for t in plain.get("checklists/todos").json()["items"]] == [task["id"]]
    assert plain.post(f"checklists/tasks/{task['id']}/complete", {"completed": True}).json()["completed"] is True
    assert plain.post(f"checklists/tasks/{task['id']}/update", {"name": "x"}).status_code == 403
    assert plain.post(f"checklists/tasks/{theirs['id']}/complete").status_code == 404
    assert plain.get("checklists/runs").status_code == 403 and plain.get("documents/folders").status_code == 403
    assert plain.get("news").status_code == 403


@pytest.mark.django_db
def test_a_shared_folder_is_seen_only_by_those_it_is_shared_with(admin, world):
    fid = folder_of(admin, "IT qo'llanma")
    file = admin.upload(f"documents/folders/{fid}/upload").json()["id"]
    admin.post(f"documents/folders/{fid}/share", {"scope": "department", "targets": ["IT"]})
    viewer = Browser("hrviewer")                                                   # view only, no department
    assert viewer.get("documents/folders").json()["items"] == []
    assert viewer.get(f"documents/folders/{fid}").status_code == 404
    assert viewer.get(f"documents/folders/{fid}/files").status_code == 404
    assert viewer.get(f"documents/files/{file}/download").status_code == 404
    world.viewer.department = world.it
    world.viewer.save(update_fields=["department"])
    assert [f["id"] for f in viewer.get("documents/folders").json()["items"]] == [fid]
    assert viewer.get(f"documents/files/{file}/download").status_code == 200


# ------------------------------------------------------------------ the seed

@pytest.mark.django_db
def test_the_seed_can_run_twice_and_the_pages_read_it(world):
    from hrapp.apps.hr.documents.seed import seed
    first = seed()
    assert seed() == first == {"folders": 7, "files": 16, "news": 4, "checklist_templates": 4, "checklist_template_tasks": 19,
                               "checklist_runs": 11, "checklist_run_tasks": 103}
    assert (DocumentFolder.objects.count(), DocumentFile.objects.count(), ChecklistRunTask.objects.count()) == (7, 16, 103)
    admin = Browser("hradmin")
    tax = next(f for f in admin.get("documents/folders").json()["items"] if f["legacyId"] == "fld-essential-tax")
    assert (tax["fileCount"], tax["createdAt"], tax["createdById"]) == (5, "2023-03-24", "emp-021")
    assert [a["legacyId"] for a in admin.get("news").json()["items"]] == ["news-001", "news-002", "news-003", "news-004"]
    runs = admin.get("checklists/runs", kind="onboarding").json()["items"]
    assert len(runs) == 7 and {r["legacyId"]: r["done"] for r in runs}["run-on-3"] == 7
    # nobody is both joining and leaving; the dates follow today (whole weeks), the defaults start by themselves
    leaving = set(ChecklistRun.objects.filter(kind="offboarding").values_list("employee_id", flat=True))
    joining = set(ChecklistRun.objects.filter(kind="onboarding").values_list("employee_id", flat=True))
    assert leaving and not leaving & joining
    from hrapp.runtime.clock import company_date
    shift = (ChecklistRun.objects.get(legacy_id="run-on-1").key_date - date(2023, 2, 23)).days
    assert shift % 7 == 0 and 0 <= (company_date() - date(2023, 3, 1)).days - shift < 7
    assert set(ChecklistTemplate.objects.filter(is_default=True).values_list("kind", flat=True)) == {"onboarding", "probation", "offboarding"}
    file = DocumentFile.objects.get(legacy_id="file-tax-01")
    assert admin.get(f"documents/files/{file.id}/download").status_code == 404          # a seeded file has no bytes
