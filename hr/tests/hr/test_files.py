"""Files that are really kept (2026-11-18): an employee's documents tab, a candidate's CV / photo / attachment and the
shared folders' files go up as multipart, come back byte for byte as attachments, and only to whoever may see the
record (scope ALL / TEAM / SELF, a hiring team): anyone else gets 404. Too big (413), a wrong type or a file that is
not what its name says (415) and a `../` in a name are refused or cut off; the audit says who, never a file's name."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope
from hrapp.apps.hr.employees.models import EmployeeCard, EmployeeDocument
from hrapp.apps.hr.recruitment.models import CandidateFile, JobHiringTeamMember
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n" + bytes(range(256))
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
DOCS = ["hr.pages", "hr.documents.view", "hr.documents.edit", "hr.documents_module.view", "hr.documents_module.edit"]

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh(settings, tmp_path):
    LOGIN_THROTTLE.hits.clear()
    settings.HR_FILES_DIR = str(tmp_path / "company" / "var" / "hr-files")


def employee(legacy_id: str, first: str, manager: EmployeeProfile | None = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} Xodim", position="", status="active")
    profile = EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name="Xodim", manager=manager)
    EmployeeCard.objects.create(profile=profile, employee_no=f"F{profile.id}")
    return profile


def account(name: str, permissions: list[str], scope: str, profile: EmployeeProfile | None = None) -> WebUser:
    role = Role.objects.create(key=f"f_{name}", name=name)
    RolePermission.objects.bulk_create([RolePermission(role=role, permission=p) for p in permissions])
    RoleScope.objects.create(role=role, scope=scope)
    user = WebUser.objects.create_user(name, GOOD, name.title(), None, [role.key])
    if profile is not None:
        profile.web_user = user
        profile.save(update_fields=["web_user"])
    return user


class Browser:
    def __init__(self, login: str):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        r = self.client.post("/api/auth/login", json.dumps({"login": login, "password": GOOD}), content_type="application/json")
        assert r.status_code == 200, r.content
        self.csrf = r.json()["csrf"]

    def get(self, path: str, **query):
        return self.client.get("/api/hr/" + path, query)

    def post(self, path: str, body: dict | None = None):
        return self.client.post("/api/hr/" + path, json.dumps(body or {}), content_type="application/json", HTTP_X_CSRF_TOKEN=self.csrf)

    def upload(self, path: str, name: str = "shartnoma.pdf", content: bytes = PDF, mime: str = "application/pdf", csrf: bool = True, **fields):
        extra = {"HTTP_X_CSRF_TOKEN": self.csrf} if csrf else {}
        return self.client.post("/api/hr/" + path, {"file": SimpleUploadedFile(name, content, mime), **fields}, **extra)


def body_of(response) -> bytes:
    return b"".join(response.streaming_content)


@pytest.fixture
def world():
    """admin (everything, ALL); lead (documents, TEAM: herself and junior); member (documents, SELF); a recruiter (ALL);
    a teammate on one job's hiring team (hr.pages only); other: outside every team."""
    from django.db import connection
    with connection.cursor() as cur:            # three-part grants (hr.documents.view) need the CHECK relaxed, as in test_documents
        cur.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
        cur.execute("ALTER TABLE web_role_permissions ADD CONSTRAINT web_role_permissions_permission_check "
                    "CHECK (permission = '*' OR permission ~ %s)", [r"^[a-z][a-z_]*(\.[a-z_]+)*\.([a-z_]+|\*)$"])
    people = {"admin": employee("emp-f01", "Admin"), "lead": employee("emp-f02", "Rahbar"), "member": employee("emp-f03", "Azo"),
              "other": employee("emp-f04", "Begona"), "teammate": employee("emp-f05", "Jamoa")}
    people["junior"] = employee("emp-f06", "Kichik", manager=people["lead"])
    account("fadmin", ["hr.*"], "ALL", people["admin"])
    account("flead", DOCS, "TEAM", people["lead"])
    account("fmember", DOCS, "SELF", people["member"])
    account("frecruiter", ["hr.pages", "hr.recruitment.view", "hr.recruitment.edit"], "ALL")
    account("fteammate", ["hr.pages"], "SELF", people["teammate"])
    return type("World", (), people)


def audit_text(prefix: str) -> str:
    return " ".join(str(d) for d in AuditEntry.objects.filter(kind__startswith=prefix).values_list("detail", flat=True))


# ------------------------------------------------------------------ the shared rules

def test_safe_names_and_the_checks():
    assert hr_files.safe_name("../../etc/passwd.pdf") == "passwd.pdf"
    assert hr_files.safe_name("..\\..\\boot.ini.pdf") == "boot.ini.pdf"
    assert hr_files.safe_name('a"b\r\nc.pdf') == "a_b__c.pdf"
    assert hr_files.safe_name("...hidden.pdf") == "hidden.pdf"
    assert hr_files.safe_name("x" * 300 + ".pdf").endswith(".pdf") and len(hr_files.safe_name("x" * 300 + ".pdf")) == 200
    for name, mime, size, status in (("a.exe", "", 10, 415), ("a.pdf", "text/html", 10, 415), ("a.svg", "", 10, 415),
                                     ("a.pdf", "application/pdf", 0, 400), ("a.pdf", "", hr_files.MAX_FILE_BYTES + 1, 413)):
        with pytest.raises(hr_files.HrError) as refused:
            hr_files.check_upload(name, mime, size)
        assert refused.value.status == status, name
    for bad in ("", "../x", "a/b", ".env"):
        with pytest.raises(hr_files.HrError):
            hr_files.path_of(bad)


def test_without_a_company_folder_nothing_is_kept_next_to_the_code(settings):
    settings.HR_FILES_DIR = None
    settings.COMPANY_DIR = None
    import os
    old = os.environ.pop("COMPANY_DIR", None)
    try:
        with pytest.raises(hr_files.HrError) as refused:
            hr_files.files_dir()
        assert refused.value.status == 409
    finally:
        if old is not None:
            os.environ["COMPANY_DIR"] = old


# ------------------------------------------------------------------ an employee's documents tab

def test_an_employee_document_goes_up_and_comes_back_byte_for_byte(world, django_capture_on_commit_callbacks):
    admin = Browser("fadmin")
    up = admin.upload(f"employees/{world.other.id}/documents/upload", "pasport-begona.pdf", kind="PERSONAL")
    assert up.status_code == 200, up.content
    docs = up.json()["documents"]
    assert len(docs) == 1 and docs[0]["name"] == "pasport-begona.pdf" and docs[0]["hasFile"] is True and docs[0]["kind"] == "PERSONAL"
    row = EmployeeDocument.objects.get(id=docs[0]["id"])
    stored = Path(hr_files.files_dir()) / row.storage_key
    assert stored.read_bytes() == PDF and "pasport" not in row.storage_key and (stored.stat().st_mode & 0o777) == 0o600

    got = admin.get(f"employees/{world.other.id}/documents/{row.id}/download")
    assert got.status_code == 200 and body_of(got) == PDF
    assert got["Content-Disposition"].startswith("attachment") and "pasport-begona.pdf" in got["Content-Disposition"]
    assert got["X-Content-Type-Options"] == "nosniff" and got["Cache-Control"] == "no-store" and got["Content-Type"] == "application/pdf"
    assert admin.get(f"employees/emp-f04/documents/{row.id}/download").status_code == 200        # by legacy id too

    kinds = list(AuditEntry.objects.filter(kind__startswith="hr.employees.document").values_list("kind", flat=True))
    assert kinds == ["hr.employees.document_uploaded", "hr.employees.document_downloaded", "hr.employees.document_downloaded"]
    written = audit_text("hr.employees.document")
    assert "pasport" not in written and "Begona" not in written and '"user": "fadmin"' in written.replace("'", '"')

    with django_capture_on_commit_callbacks(execute=True):                       # the bytes go once the row is gone
        assert admin.post(f"employees/{world.other.id}/documents/{row.id}/remove").status_code == 200
    assert not stored.exists() and admin.get(f"employees/{world.other.id}/documents/{row.id}/download").status_code == 404


def test_scope_decides_who_uploads_and_downloads_and_the_rest_is_404(world):
    admin, lead, member = Browser("fadmin"), Browser("flead"), Browser("fmember")
    doc = admin.upload(f"employees/{world.junior.id}/documents/upload", "diplom.pdf").json()["documents"][0]["id"]
    other_doc = admin.upload(f"employees/{world.other.id}/documents/upload", "begona.pdf").json()["documents"][0]["id"]
    # the lead (TEAM): her report's file both ways; someone outside the team is 404 both ways, before anything is read
    assert body_of(lead.get(f"employees/{world.junior.id}/documents/{doc}/download")) == PDF
    assert lead.upload(f"employees/{world.junior.id}/documents/upload", "yangi.pdf").status_code == 200
    assert lead.get(f"employees/{world.other.id}/documents/{other_doc}/download").status_code == 404
    assert lead.upload(f"employees/{world.other.id}/documents/upload").status_code == 404
    # another employee's document id under one's own record is not found either
    assert lead.get(f"employees/{world.junior.id}/documents/{other_doc}/download").status_code == 404
    # the member (SELF): only their own record
    assert member.get(f"employees/{world.junior.id}/documents/{doc}/download").status_code == 404
    assert member.upload(f"employees/{world.member.id}/documents/upload").status_code == 200
    assert member.upload(f"employees/{world.other.id}/documents/upload").status_code == 404
    # a metadata-only row (the older JSON door) has no bytes: 404, not a placeholder
    meta = admin.post(f"employees/{world.other.id}/documents", {"kind": "PERSONAL", "files": [{"name": "eski.pdf", "sizeKb": 3}]})
    old = [d for d in meta.json()["documents"] if d["name"] == "eski.pdf"][0]
    assert old["hasFile"] is False and admin.get(f"employees/{world.other.id}/documents/{old['id']}/download").status_code == 404
    # nobody signed in
    assert Client(HTTP_HOST="127.0.0.1").get(f"/api/hr/employees/{world.other.id}/documents/{doc}/download").status_code == 401


def test_bad_files_are_refused_and_names_are_cut_to_their_last_part(world, settings):
    admin = Browser("fadmin")
    path = f"employees/{world.other.id}/documents/upload"
    assert admin.upload(path, "virus.exe", b"MZ\x90\x00", "application/octet-stream").status_code == 415
    assert admin.upload(path, "rasm.svg", b"<svg/>", "image/svg+xml").status_code == 415
    assert admin.upload(path, "soxta.pdf", b"<html><script>x()</script>", "application/pdf").status_code == 415    # not a PDF inside
    assert admin.upload(path, "bo'sh.pdf", b"", "application/pdf").status_code == 400
    big = admin.upload(path, "katta.pdf", b"%PDF-" + b"0" * hr_files.MAX_FILE_BYTES, "application/pdf")
    assert big.status_code == 413
    assert admin.upload(path, "nokind.pdf", kind="SOMETHING").status_code == 400
    assert admin.upload(path, csrf=False).status_code == 403                      # the CSRF header is required
    assert EmployeeDocument.objects.filter(profile=world.other).count() == 0
    root = Path(settings.HR_FILES_DIR)
    assert not root.exists() or list(root.iterdir()) == []                       # nothing refused left a file behind

    up = admin.upload(path, "../../../etc/passwd.pdf")
    assert up.status_code == 200
    row = EmployeeDocument.objects.get(profile=world.other)
    assert row.name == "passwd.pdf" and "/" not in row.storage_key and (root / row.storage_key).is_file()
    assert [p.name for p in root.parent.iterdir()] == ["hr-files"]                 # nothing written beside the folder
    got = admin.get(f"employees/{world.other.id}/documents/{row.id}/download")
    assert 'filename="passwd.pdf"' in got["Content-Disposition"]
    png = admin.upload(path, "rasm.PNG", PNG, "image/png", kind="PAYSLIP")
    assert png.status_code == 200 and {d["kind"] for d in png.json()["documents"]} == {"PERSONAL", "PAYSLIP"}


def test_a_file_without_documents_permission_is_404(world):
    admin = Browser("fadmin")
    doc = admin.upload(f"employees/{world.teammate.id}/documents/upload").json()["documents"][0]["id"]
    teammate = Browser("fteammate")                        # hr.pages only, their own record: no hr.documents.view
    assert teammate.get(f"employees/{world.teammate.id}/documents/{doc}/download").status_code == 404
    assert teammate.upload(f"employees/{world.teammate.id}/documents/upload").status_code == 403


# ------------------------------------------------------------------ candidates' CVs

def new_job(client: Browser, **fields) -> dict:
    r = client.post("recruitment/jobs/create", {"title": "Kassir", "department": "Savdo", "office": "Markaz",
                                                "employmentType": "Fulltime", "quantity": 1, "closingDate": "2027-01-31",
                                                "description": "<p>Ish</p>", "hiringTeamIds": [], "stageIds": [], **fields})
    assert r.status_code == 201, r.content
    return r.json()


def test_a_cv_makes_a_candidate_and_comes_back_byte_for_byte(world, django_capture_on_commit_callbacks):
    hr = Browser("frecruiter")
    job = new_job(hr)
    made = hr.upload("recruitment/candidates/from-cv", "Jasur_Karimov.pdf", jobId=str(job["id"]))
    assert made.status_code == 201, made.content
    cand = made.json()
    assert (cand["firstName"], cand["lastName"], cand["cvName"], cand["cvKept"]) == ("Jasur", "Karimov", "Jasur_Karimov.pdf", True)
    assert cand["email"] == "" and cand["phone"] == ""
    got = hr.get(f"recruitment/candidates/{cand['id']}/files/cv/download")
    assert got.status_code == 200 and body_of(got) == PDF and got["Content-Disposition"].startswith("attachment")
    assert hr.get(f"recruitment/candidates/{cand['id']}/files/photo/download").status_code == 404     # none
    assert hr.get(f"recruitment/candidates/{cand['id']}/files/secret/download").status_code == 404    # no such kind

    # a photo and a replaced CV; the old CV's bytes go
    old = CandidateFile.objects.get(candidate_id=cand["id"], kind="CV").stored_name
    assert hr.upload(f"recruitment/candidates/{cand['id']}/files/photo/upload", "yuz.png", PNG, "image/png").json()["photoKept"] is True
    new_cv = PDF + b"v2"
    with django_capture_on_commit_callbacks(execute=True):
        assert hr.upload(f"recruitment/candidates/{cand['id']}/files/cv/upload", "yangi.pdf", new_cv).status_code == 201
    assert body_of(hr.get(f"recruitment/candidates/{cand['id']}/files/cv/download")) == new_cv
    assert not (hr_files.files_dir() / old).exists()
    # a new name typed in the form drops the bytes behind the old one: a name never points at another file
    with django_capture_on_commit_callbacks(execute=True):
        renamed = hr.post(f"recruitment/candidates/{cand['id']}/update", {"cvName": "boshqa.pdf"}).json()
    assert renamed["cvKept"] is False and hr.get(f"recruitment/candidates/{cand['id']}/files/cv/download").status_code == 404

    # bad files make no candidate
    before = CandidateFile.objects.count()
    assert hr.upload("recruitment/candidates/from-cv", "a.exe", b"MZ", "application/octet-stream", jobId=str(job["id"])).status_code == 415
    assert hr.upload("recruitment/candidates/from-cv", "a.pdf", b"<html>", "application/pdf", jobId=str(job["id"])).status_code == 415
    assert hr.upload("recruitment/candidates/from-cv", "../../x/Ali_Vali.pdf", jobId=str(job["id"])).json()["cvName"] == "Ali_Vali.pdf"
    assert CandidateFile.objects.count() == before + 1

    written = audit_text("hr.recruitment.")
    assert "Jasur" not in written and "Karimov" not in written and "yangi" not in written
    kinds = set(AuditEntry.objects.filter(kind__startswith="hr.recruitment.file").values_list("kind", flat=True))
    assert kinds == {"hr.recruitment.file_uploaded", "hr.recruitment.file_downloaded"}

    stored = [n for n in CandidateFile.objects.filter(candidate_id=cand["id"]).values_list("stored_name", flat=True) if n]
    assert stored
    with django_capture_on_commit_callbacks(execute=True):
        assert hr.post(f"recruitment/candidates/{cand['id']}/delete").status_code == 200
    assert not any((hr_files.files_dir() / n).exists() for n in stored)


def test_a_cv_reaches_only_those_who_may_see_the_candidate(world):
    hr = Browser("frecruiter")
    mine = new_job(hr, title="Jamoa vakansiyasi", hiringTeamIds=[world.teammate.id])
    other = new_job(hr, title="Boshqa")
    own = hr.upload("recruitment/candidates/from-cv", "Own_Nomzod.pdf", jobId=str(mine["id"])).json()
    foreign = hr.upload("recruitment/candidates/from-cv", "Chet_Nomzod.pdf", jobId=str(other["id"])).json()
    assert JobHiringTeamMember.objects.filter(employee=world.teammate).count() == 1
    teammate = Browser("fteammate")
    assert body_of(teammate.get(f"recruitment/candidates/{own['id']}/files/cv/download")) == PDF
    assert teammate.get(f"recruitment/candidates/{foreign['id']}/files/cv/download").status_code == 404
    assert teammate.upload(f"recruitment/candidates/{own['id']}/files/cv/upload").status_code == 403        # reading only
    member = Browser("fmember")                               # on no hiring team, no recruitment permission
    assert member.get(f"recruitment/candidates/{own['id']}/files/cv/download").status_code == 403


# ------------------------------------------------------------------ shared folders (Hujjatlar)

def test_a_folder_file_and_the_whole_folder_come_back(world):
    admin = Browser("fadmin")
    fid = admin.post("documents/folders/create", {"name": "Soliq/../hujjatlari", "description": ""}).json()["id"]
    one = admin.upload(f"documents/folders/{fid}/upload", "akt.pdf").json()
    two = admin.upload(f"documents/folders/{fid}/upload", "akt.pdf", PDF + b"2").json()
    admin.upload(f"documents/folders/{fid}/upload", "rasm.png", PNG, "image/png")
    got = admin.get(f"documents/files/{one['id']}/download")
    assert body_of(got) == PDF
    archive = admin.get(f"documents/folders/{fid}/download")
    assert archive.status_code == 200 and archive["Content-Type"] == "application/zip"
    assert archive["Content-Disposition"].startswith("attachment") and "/" not in archive["Content-Disposition"].split("filename")[-1]
    with zipfile.ZipFile(io.BytesIO(body_of(archive))) as z:
        assert sorted(z.namelist()) == ["akt (2).pdf", "akt.pdf", "rasm.png"]
        assert z.read("akt.pdf") == PDF and z.read("akt (2).pdf") == PDF + b"2" and z.read("rasm.png") == PNG
    kinds = list(AuditEntry.objects.filter(kind__in=["hr.documents.file_downloaded", "hr.documents.folder_downloaded"])
                 .values_list("kind", flat=True))
    assert kinds == ["hr.documents.file_downloaded", "hr.documents.folder_downloaded"]
    assert "akt" not in audit_text("hr.documents.")
    empty = admin.post("documents/folders/create", {"name": "Bo'sh", "description": ""}).json()["id"]
    assert admin.get(f"documents/folders/{empty}/download").status_code == 404
    assert two["id"] != one["id"]
