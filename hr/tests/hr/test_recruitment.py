"""Recruitment (hrapp/apps/hr/recruitment): the tables' rules, every /api/hr/recruitment/* address once through the
browser's door, the state machines, and who may do what: nobody signed in → 401, `.view` alone → 403 on every change,
a hiring-team member without `.view` → their own jobs only (anything else 404). Every name here is invented."""

from __future__ import annotations

import json

import pytest
from django.db import IntegrityError, transaction
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope
from hrapp.apps.hr.recruitment import seed as recruitment_seed
from hrapp.apps.hr.recruitment import services
from hrapp.apps.hr.recruitment.models import (Candidate, CandidateActivity, CandidateEvaluation, CandidateFile, Job,
                                                JobHiringTeamMember, RecruitmentStage, RecruitmentTag)
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
API = "/api/hr/recruitment/"

pytestmark = pytest.mark.django_db


# The platform's table of role grants takes `area.name` only (CHECK web_role_permissions_permission_check), so an HR key
# of three parts (`hr.recruitment.view`) cannot be a row yet: until the coordinator widens that rule, these tests hand
# such grants to their accounts where the roles are read (RoleManager.grants_of). Everything after that is the real path.
HR_GRANTS: dict[int, frozenset] = {}


@pytest.fixture(autouse=True)
def _fresh_throttle(monkeypatch):
    LOGIN_THROTTLE.hits.clear()
    HR_GRANTS.clear()
    real = type(Role.objects).grants_of

    def grants_of(manager, user_id):
        roles, grants = real(manager, user_id)
        return roles, frozenset(grants) | HR_GRANTS.get(user_id, frozenset())
    monkeypatch.setattr(type(Role.objects), "grants_of", grants_of)


def account(name: str, *permissions: str) -> WebUser:
    role = Role.objects.create(key=f"r_{name}", name=f"Role of {name}")
    # every role here has its HR scope: without a row, hr.access.hr_caller asks `can("*")`, which the platform refuses
    # as an unknown permission (KeyError → 500) — the coordinator's to fix, reported
    RoleScope.objects.create(role=role, scope="ALL")
    for permission in permissions:
        if permission.count(".") == 1:
            RolePermission.objects.create(role=role, permission=permission)
    user = WebUser.objects.create_user(name, GOOD, name.title(), f"{name}@example.uz", [role.key])
    HR_GRANTS[user.id] = frozenset(p for p in permissions if p.count(".") > 1)
    return user


def employee(legacy_id: str, first: str = "Test", last: str = "Xodim", user: WebUser | None = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, web_user=user)


def browser(login: str | None = None) -> Client:
    client = Client(HTTP_HOST="127.0.0.1")
    if login:
        r = client.post("/api/auth/login", data=json.dumps({"login": login, "password": GOOD}), content_type="application/json")
        assert r.status_code == 200, r.content
    return client


def post(client: Client, path: str, data: dict | None = None):
    return client.post(API + path, data=json.dumps(data or {}), content_type="application/json")


def get(client: Client, path: str, **query):
    return client.get(API + path, query)


@pytest.fixture
def editor() -> Client:
    account("hr_editor", "hr.recruitment.view", "hr.recruitment.edit")
    return browser("hr_editor")


@pytest.fixture
def viewer() -> Client:
    account("hr_viewer", "hr.recruitment.view")
    return browser("hr_viewer")


def new_job(client: Client, **fields) -> dict:
    r = post(client, "jobs/create", {"title": "3D dizayner", "department": "Dizayn", "office": "Chilonzor filiali",
                                     "employmentType": "Fulltime", "quantity": 2, "closingDate": "2027-01-31",
                                     "description": "<p>Vazifa</p>", "hiringTeamIds": [], "stageIds": [], **fields})
    assert r.status_code == 201, r.content
    return r.json()


def new_candidate(client: Client, job: dict, **fields) -> dict:
    r = post(client, "candidates/create", {"firstName": "Zulfiya", "lastName": "Maxfiyeva", "email": "zulfiya@example.uz",
                                           "phone": "+998900000001", "jobId": job["id"], "sourceId": None,
                                           "coverLetter": "", "cvName": "Rezyume.pdf", "photoName": None,
                                           "attachmentName": None, **fields})
    assert r.status_code == 201, r.content
    return r.json()


def stage_ids() -> dict:
    return {s.kind: s.id for s in RecruitmentStage.objects.exclude(kind="CUSTOM")}


# ------------------------------------------------------------------ the tables' rules

def test_the_tables_refuse_what_the_rules_forbid():
    applied, offered, hired, rejected = services.ensure_system_stages()
    assert [s.kind for s in (applied, offered, hired, rejected)] == ["APPLIED", "OFFERED", "HIRED", "REJECTED"]
    assert applied.locked and not RecruitmentStage.objects.create(name="Suhbat").locked
    job = Job.objects.create(title="Android dasturchi")
    cand = Candidate.objects.create(job=job, stage=applied, first_name="A", last_name="B", applied_at=services.today())
    CandidateFile.objects.create(candidate=cand, kind="CV", name="a.pdf")
    RecruitmentTag.objects.create(name="Senior", kind="TAG")
    Job.objects.create(title="Bir", legacy_id="job-bir")
    forbidden = [
        lambda: RecruitmentStage.objects.create(name="X", kind="WRONG"),
        lambda: RecruitmentStage.objects.create(name="Ikkinchi ariza", kind="APPLIED"),      # one of each system stage
        lambda: Job.objects.create(title="X", status="OPEN"),
        lambda: Job.objects.create(title="X", employment_type="INTERN"),
        lambda: Job.objects.create(title="X", quantity=0),
        lambda: Job.objects.create(title="Ikki", legacy_id="job-bir"),
        lambda: CandidateFile.objects.create(candidate=cand, kind="CV", name="b.pdf"),       # one file per kind
        lambda: CandidateFile.objects.create(candidate=cand, kind="VIDEO", name="b.mp4"),
        lambda: RecruitmentTag.objects.create(name="Senior", kind="TAG"),
        lambda: RecruitmentTag.objects.create(name="X", kind="LABEL"),
        lambda: CandidateEvaluation.objects.create(candidate=cand, rating="MAYBE", at=services.now()),
        lambda: CandidateActivity.objects.create(candidate=cand, job=job, kind="CALLED", at=services.now()),
        lambda: JobHiringTeamMember.objects.bulk_create([JobHiringTeamMember(job=job, employee=employee("emp-t1"))] * 2),
    ]
    for index, make in enumerate(forbidden):
        with pytest.raises(IntegrityError), transaction.atomic():
            make()
            pytest.fail(f"rule {index} let it through")
    with pytest.raises(Exception), transaction.atomic():       # a stage with candidates in it is protected
        applied.delete()


# ------------------------------------------------------------------ every address once

def test_jobs_are_made_read_changed_closed_and_removed(editor):
    member = employee("emp-001", "Nilufar", "Karimova")
    job = new_job(editor, hiringTeamIds=["emp-001"])
    assert job["status"] == "ACTIVE" and job["employmentType"] == "Fulltime" and job["quantity"] == 2
    assert job["hiringTeamIds"] == [member.id] and job["hiringTeamKeys"] == ["emp-001"]
    assert job["stageKeys"] == ["st-applied", "st-offered", "st-hired", "st-rejected"] and job["key"] == str(job["id"])
    new_candidate(editor, job)
    listed = get(editor, "jobs", search="dizayn").json()["items"]
    assert [j["id"] for j in listed] == [job["id"]] and listed[0]["candidateCount"] == 1
    assert listed[0]["preview"][0]["firstName"] == "Zulfiya"
    assert get(editor, "jobs", search="yo'q narsa").json()["items"] == []
    assert get(editor, f"jobs/{job['id']}").json()["title"] == "3D dizayner"
    board = get(editor, f"jobs/{job['id']}/board").json()
    assert [c["stage"]["kind"] for c in board["columns"]] == ["APPLIED", "OFFERED", "HIRED", "REJECTED"]
    assert board["candidateCount"] == 1 and len(board["columns"][0]["candidates"]) == 1
    changed = post(editor, f"jobs/{job['id']}/update", {"title": "Katta 3D dizayner", "quantity": 3, "hiringTeamIds": []})
    assert changed.status_code == 200 and changed.json()["title"] == "Katta 3D dizayner"
    assert changed.json()["quantity"] == 3 and changed.json()["hiringTeamIds"] == [] and changed.json()["office"] == "Chilonzor filiali"
    assert post(editor, f"jobs/{job['id']}/update", {"title": "x"}).status_code == 400
    assert post(editor, f"jobs/{job['id']}/update", {"quantity": 0}).json()["fields"] == {"quantity": "at least 1"}
    # ACTIVE ⇄ UNACTIVE, either → CLOSED, CLOSED → ACTIVE only
    for status, code in (("UNACTIVE", 200), ("ACTIVE", 200), ("CLOSED", 200), ("UNACTIVE", 409), ("ACTIVE", 200), ("OPEN", 400)):
        assert post(editor, f"jobs/{job['id']}/status", {"status": status}).status_code == code, status
    # a vacancy with people is never deleted (they would cascade): refused while its candidate is there (28.11)
    assert post(editor, f"jobs/{job['id']}/delete").status_code == 409 and Candidate.objects.count() == 1
    Candidate.objects.filter(job_id=job["id"]).delete()
    assert post(editor, f"jobs/{job['id']}/delete").json() == {"ok": True}
    assert get(editor, f"jobs/{job['id']}").status_code == 404 and not Candidate.objects.exists()
    assert post(editor, "jobs/999999/update", {"title": "Yo'q"}).status_code == 404


def test_stages_are_added_renamed_reordered_and_removed_but_system_stages_stay(editor):
    job = new_job(editor)
    made = post(editor, "stages/create", {"name": "Suhbat"})
    assert made.status_code == 201 and made.json()["kind"] == "CUSTOM" and not made.json()["locked"]
    second = post(editor, "stages/create", {"name": "Test topshiriq"}).json()
    names = [s["name"] for s in get(editor, "stages").json()["items"]]
    assert names == ["Ariza", "Suhbat", "Test topshiriq", "Taklif", "Ishga olingan", "Rad etilgan"]
    assert [s["order"] for s in get(editor, "stages").json()["items"]] == [0, 1, 2, 3, 4, 5]
    assert get(editor, f"jobs/{job['id']}").json()["stageIds"][1:3] == [made.json()["id"], second["id"]]   # every pipeline
    assert post(editor, f"stages/{made.json()['id']}/rename", {"name": "Birinchi suhbat"}).json()["name"] == "Birinchi suhbat"
    ids = stage_ids()
    assert post(editor, f"stages/{ids['HIRED']}/rename", {"name": "Boshqa"}).status_code == 409
    assert post(editor, "stages/st-applied/delete").status_code == 409                        # by its seed alias too
    order = [ids["APPLIED"], second["id"], made.json()["id"], ids["OFFERED"], ids["HIRED"], ids["REJECTED"]]
    swapped = post(editor, "stages/reorder", {"orderedIds": order})
    assert swapped.status_code == 200 and [s["id"] for s in swapped.json()["items"]] == order
    assert get(editor, f"jobs/{job['id']}").json()["stageIds"] == order
    assert post(editor, "stages/reorder", {"orderedIds": order[::-1]}).status_code == 409      # system stages keep their place
    assert post(editor, "stages/reorder", {"orderedIds": order[:-1]}).status_code == 400
    keys = ["st-applied", str(made.json()["id"]), str(second["id"]), "st-offered", "st-hired", "st-rejected"]   # as the UI sends
    assert [s["key"] for s in post(editor, "stages/reorder", {"orderedIds": keys}).json()["items"]] == keys
    assert post(editor, "stages/reorder", {"orderedIds": order}).status_code == 200
    long = post(editor, f"jobs/{job['id']}/update", {"description": "<p>" + "a" * 19000 + "</p>"})     # the editor's HTML
    assert long.status_code == 200 and len(long.json()["description"]) == 19007
    assert post(editor, f"jobs/{job['id']}/update", {"description": "a" * 20001}).status_code == 400
    cand = new_candidate(editor, job)
    assert post(editor, f"candidates/{cand['id']}/move", {"toStageId": second["id"]}).json()["stageId"] == second["id"]
    assert post(editor, f"stages/{second['id']}/delete").json() == {"ok": True}
    assert get(editor, f"candidates/{cand['id']}").json()["stageId"] == ids["APPLIED"]          # the stage before it (order above)
    assert second["id"] not in get(editor, f"jobs/{job['id']}").json()["stageIds"]
    assert post(editor, f"stages/{made.json()['id']}/explode").status_code == 404


def test_candidates_are_added_imported_changed_moved_judged_written_to_and_removed(editor):
    job, other = new_job(editor), new_job(editor, title="Android dasturchi", office="Bosh ofis")
    source = post(editor, "tags/create", {"kind": "SOURCE", "name": "Portal"}).json()
    tag = post(editor, "tags/create", {"kind": "TAG", "name": "Senior"}).json()
    cand = new_candidate(editor, job, sourceId=source["id"])
    ids = stage_ids()
    assert cand["stageId"] == ids["APPLIED"] and cand["stageKey"] == "st-applied" and cand["jobKey"] == str(job["id"])
    assert cand["cvName"] == "Rezyume.pdf" and cand["photoName"] is None and cand["sourceId"] == source["id"]
    assert cand["rating"] is None and cand["comments"] == [] and cand["emails"] == [] and cand["tagIds"] == []
    assert post(editor, "candidates/create", {"firstName": "", "jobId": job["id"]}).json()["fields"] == {"firstName": "required"}
    assert post(editor, "candidates/create", {"firstName": "A", "jobId": job["id"], "sourceId": tag["id"]}).status_code == 400
    new_candidate(editor, other, firstName="Bobur", lastName="Sinov", email="bobur@example.uz")

    imported = post(editor, "candidates/bulk", {"jobId": job["id"], "files": [{"name": "Jane_Doe.pdf"}, {"name": "bitta.docx"}]})
    assert imported.status_code == 201
    first, second = imported.json()["items"]
    assert (first["firstName"], first["lastName"], first["cvName"]) == ("Jane", "Doe", "Jane_Doe.pdf")
    assert second["firstName"] == "bitta" and first["email"] == "" and first["phone"] == ""      # nothing invented

    everyone = get(editor, "candidates").json()["items"]
    assert len(everyone) == 4 and everyone[0]["comments"] == []
    assert len(get(editor, "candidates", jobId=job["id"]).json()["items"]) == 3
    assert [c["firstName"] for c in get(editor, "candidates", office="Bosh ofis").json()["items"]] == ["Bobur"]
    assert [c["id"] for c in get(editor, "candidates", search="zulfiya@").json()["items"]] == [cand["id"]]
    assert len(get(editor, "candidates", stageId="st-applied").json()["items"]) == 4
    assert get(editor, "candidates", **{"from": "2999-01-01"}).json()["items"] == []

    changed = post(editor, f"candidates/{cand['id']}/update", {"phone": "+998900000002", "tagIds": [tag["id"]], "photoName": "a.png"})
    assert changed.status_code == 200 and changed.json()["phone"] == "+998900000002" and changed.json()["tagIds"] == [tag["id"]]
    assert changed.json()["photoName"] == "a.png" and changed.json()["firstName"] == "Zulfiya"

    moved = post(editor, f"candidates/{cand['id']}/move", {"toStageId": ids["REJECTED"], "reason": "Tajriba yetarli emas"})
    assert moved.json()["stageId"] == ids["REJECTED"] and moved.json()["rejectReason"] == "Tajriba yetarli emas"
    assert post(editor, f"candidates/{cand['id']}/move", {"toStageId": "st-offered"}).json()["rejectReason"] == ""
    assert post(editor, f"candidates/{cand['id']}/move", {"toStageId": 999999}).status_code == 404

    judged = post(editor, f"candidates/{cand['id']}/evaluate", {"rating": "YES", "note": "Yaxshi"})
    assert (judged.json()["rating"], judged.json()["evaluationNote"]) == ("YES", "Yaxshi")
    assert post(editor, f"candidates/{cand['id']}/evaluate", {"rating": "MAYBE"}).status_code == 400
    said = post(editor, f"candidates/{cand['id']}/comment", {"body": "Ertaga qo'ng'iroq qilamiz"})
    assert [m["body"] for m in said.json()["comments"]] == ["Ertaga qo'ng'iroq qilamiz"] and said.json()["commentsCount"] == 1
    assert post(editor, f"candidates/{cand['id']}/comment", {"body": " "}).status_code == 400
    template = post(editor, "templates/create", {"name": "Taklif", "stageId": ids["OFFERED"], "subject": "Taklif", "body": "<p>Salom</p>"}).json()
    mailed = post(editor, f"candidates/{cand['id']}/email", {"templateId": template["id"], "subject": "Taklifimiz", "body": "<p>Salom</p>"})
    assert mailed.json()["emails"][0]["subject"] == "Taklifimiz" and mailed.json()["emails"][0]["templateId"] == template["id"]

    timeline = get(editor, "activities", candidateId=cand["id"]).json()["items"]
    assert [a["kind"] for a in timeline] == ["EMAIL_SENT", "COMMENTED", "EVALUATED", "STAGE_MOVED", "STAGE_MOVED", "CREATED"]
    assert timeline[4]["toStageKey"] == "st-rejected" and timeline[4]["reason"] == "Tajriba yetarli emas"
    assert timeline[3]["fromStageKey"] == "st-rejected" and timeline[3]["toStageKey"] == "st-offered"
    assert len(get(editor, "activities", jobId=other["id"]).json()["items"]) == 1

    both = [first["id"], second["id"]]
    assert post(editor, "candidates/bulk-move", {"candidateIds": both + [cand["id"]], "toStageId": ids["OFFERED"]}).json() == {"moved": 2}
    assert post(editor, "candidates/bulk-move", {"candidateIds": both, "toStageId": ids["HIRED"]}).json() == {"moved": 2}
    stuck = post(editor, f"candidates/{first['id']}/move", {"toStageId": ids["APPLIED"]})          # hired is the end
    assert stuck.status_code == 409 and stuck.json()["code"] == "state"
    assert post(editor, "candidates/bulk-move", {"candidateIds": both + [cand["id"]], "toStageId": ids["REJECTED"]}).status_code == 409
    assert get(editor, f"candidates/{cand['id']}").json()["stageId"] == ids["OFFERED"]             # all or nothing

    assert post(editor, f"jobs/{other['id']}/status", {"status": "UNACTIVE"}).status_code == 200
    late = post(editor, "candidates/create", {"firstName": "Kech", "lastName": "Qolgan", "jobId": other["id"]})
    assert late.status_code == 409                                                                 # only ACTIVE jobs take people
    assert post(editor, f"candidates/{cand['id']}/delete").json() == {"ok": True}
    assert get(editor, f"candidates/{cand['id']}").status_code == 404
    assert post(editor, f"candidates/{first['id']}/explode").status_code == 404


def test_tags_sources_and_email_templates(editor):
    job = new_job(editor)
    tag = post(editor, "tags/create", {"kind": "TAG", "name": "Senior"})
    source = post(editor, "tags/create", {"kind": "SOURCE", "name": "LinkedIn"})
    assert tag.status_code == 201 and source.status_code == 201
    assert post(editor, "tags/create", {"kind": "TAG", "name": "senior"}).status_code == 409
    assert post(editor, "tags/create", {"kind": "LABEL", "name": "X"}).status_code == 400
    new_candidate(editor, job, sourceId=source.json()["id"])
    assert get(editor, "tags", kind="SOURCE").json()["items"] == [dict(source.json(), candidateCount=1)]
    assert get(editor, "tags").json()["items"] == [dict(tag.json(), candidateCount=0)]
    assert post(editor, f"tags/{tag.json()['id']}/rename", {"name": "Lead"}).json()["name"] == "Lead"
    assert post(editor, f"tags/{source.json()['id']}/delete").json() == {"ok": True}
    assert get(editor, "candidates").json()["items"][0]["sourceId"] is None
    assert post(editor, f"tags/{tag.json()['id']}/merge").status_code == 404

    ids = stage_ids()
    made = post(editor, "templates/create", {"name": "Rad javobi", "stageId": "st-rejected", "subject": "Javob", "body": "<p>{{candidate_name}}</p>"})
    assert made.status_code == 201 and made.json()["stageId"] == ids["REJECTED"] and made.json()["stageKey"] == "st-rejected"
    assert not made.json()["locked"] and made.json()["lastModified"] == services.today().isoformat()
    assert post(editor, "templates/create", {"name": "X", "stageId": ids["HIRED"], "subject": ""}).status_code == 400
    assert [t["name"] for t in get(editor, "templates", stageId=ids["REJECTED"], search="rad").json()["items"]] == ["Rad javobi"]
    assert get(editor, "templates", stageId=ids["HIRED"]).json()["items"] == []
    changed = post(editor, f"templates/{made.json()['id']}/update", {"subject": "Yangi mavzu"})
    assert changed.json()["subject"] == "Yangi mavzu" and changed.json()["name"] == "Rad javobi"
    assert post(editor, f"templates/{made.json()['id']}/delete").json() == {"ok": True}

    recruitment_seed.seed()
    system = next(t for t in get(editor, "templates").json()["items"] if t["locked"])
    kept = post(editor, f"templates/{system['key']}/update", {"name": "Boshqa nom", "subject": "Yangi"}).json()
    assert kept["name"] == system["name"] and kept["subject"] == "Yangi"                # a system one keeps name and stage
    assert post(editor, f"templates/{system['id']}/delete").status_code == 409


# ------------------------------------------------------------------ who may do what

READS = ["jobs", "jobs/1", "jobs/1/board", "stages", "candidates", "candidates/1", "activities", "tags", "templates"]
WRITES = ["jobs/create", "jobs/1/update", "jobs/1/status", "jobs/1/delete", "stages/create", "stages/reorder",
          "stages/1/rename", "stages/1/delete", "candidates/create", "candidates/bulk", "candidates/bulk-move",
          "candidates/1/update", "candidates/1/move", "candidates/1/evaluate", "candidates/1/comment", "candidates/1/email",
          "candidates/1/delete", "tags/create", "tags/1/rename", "tags/1/delete", "templates/create", "templates/1/update",
          "templates/1/delete"]


def test_nobody_signed_in_gets_nothing():
    stranger = browser()
    for path in READS:
        assert get(stranger, path).status_code == 401, path
    for path in WRITES:
        assert post(stranger, path, {"name": "x"}).status_code == 401, path
    assert not Job.objects.exists() and not RecruitmentStage.objects.exists()


def test_view_alone_reads_everything_and_changes_nothing(editor, viewer):
    job = new_job(editor)
    cand = new_candidate(editor, job)
    for path in READS:
        path = path.replace("jobs/1", f"jobs/{job['id']}").replace("candidates/1", f"candidates/{cand['id']}")
        assert get(viewer, path).status_code == 200, path
    before = (Job.objects.count(), Candidate.objects.count(), RecruitmentStage.objects.count(), CandidateActivity.objects.count())
    for path in WRITES:
        path = path.replace("jobs/1", f"jobs/{job['id']}").replace("candidates/1", f"candidates/{cand['id']}")
        refusal = post(viewer, path, {"name": "x", "title": "Yangi", "status": "CLOSED", "toStageId": "st-hired"})
        assert refusal.status_code == 403 and refusal.json()["permission"] == "hr.recruitment.edit", path
    assert before == (Job.objects.count(), Candidate.objects.count(), RecruitmentStage.objects.count(), CandidateActivity.objects.count())
    assert Job.objects.get().status == "ACTIVE" and Candidate.objects.get().stage.kind == "APPLIED"
    assert get(viewer, "jobs").json()["items"][0]["title"] == "3D dizayner"
    assert post(editor, "jobs").status_code == 404 and get(editor, "jobs/create").status_code == 404   # each address, its method


def test_a_hiring_team_member_sees_only_their_jobs_and_others_see_nothing(editor):
    member = employee("emp-007", "Jamshid", "Sinovchi", account("teammate", "hr.pages"))
    employee("emp-008", "Chet", "Odam", account("outsider", "hr.pages"))
    mine = new_job(editor, title="Mening vakansiyam", hiringTeamIds=[member.id])
    other = new_job(editor, title="Boshqa vakansiya")
    own, foreign = new_candidate(editor, mine), new_candidate(editor, other, firstName="Begona", email="begona@example.uz")

    teammate = browser("teammate")
    assert [j["id"] for j in get(teammate, "jobs").json()["items"]] == [mine["id"]]
    assert get(teammate, f"jobs/{mine['id']}").status_code == 200 and get(teammate, f"jobs/{mine['id']}/board").status_code == 200
    assert get(teammate, f"candidates/{own['id']}").json()["firstName"] == "Zulfiya"
    assert [c["id"] for c in get(teammate, "candidates").json()["items"]] == [own["id"]]
    assert {a["candidateId"] for a in get(teammate, "activities").json()["items"]} == {own["id"]}
    for path in (f"jobs/{other['id']}", f"jobs/{other['id']}/board", f"candidates/{foreign['id']}"):
        refusal = get(teammate, path)
        assert refusal.status_code == 404 and refusal.json()["code"] == "not_found", path       # 404, never 403
    assert get(teammate, "candidates", jobId=other["id"]).json()["items"] == []
    assert get(teammate, "activities", candidateId=foreign["id"]).json()["items"] == []
    assert post(teammate, f"candidates/{own['id']}/comment", {"body": "Menga yoqdi"}).status_code == 403   # reading only

    outsider = browser("outsider")                       # an employee on no hiring team, without the permission
    for path in READS:
        assert get(outsider, path).status_code == 403, path
    assert post(editor, f"jobs/{mine['id']}/update", {"hiringTeamIds": []}).status_code == 200
    assert get(teammate, "jobs").status_code == 403      # off the team: the door closes


def test_the_audit_names_what_changed_and_never_the_candidate(editor):
    job = new_job(editor)
    cand = new_candidate(editor, job)
    post(editor, f"candidates/{cand['id']}/update", {"phone": "+998900000009"})
    post(editor, f"candidates/{cand['id']}/comment", {"body": "Maxfiy izoh matni"})
    post(editor, f"candidates/{cand['id']}/email", {"templateId": None, "subject": "Maxfiy mavzu", "body": "Xat matni"})
    post(editor, f"candidates/{cand['id']}/evaluate", {"rating": "EXCELLENT", "note": "Maxfiy baho"})
    post(editor, f"candidates/{cand['id']}/move", {"toStageId": "st-rejected", "reason": "Maxfiy sabab"})
    post(editor, "candidates/bulk", {"jobId": job["id"], "files": [{"name": "Sirli_Nomzod.pdf"}]})
    post(editor, f"candidates/{cand['id']}/delete")
    rows = list(AuditEntry.objects.filter(kind__startswith="hr.recruitment.").order_by("id"))
    assert [r.kind.split(".")[-1] for r in rows] == ["job_created", "candidate_created", "candidate_update", "candidate_comment",
                                                     "candidate_email", "candidate_evaluate", "candidate_move",
                                                     "candidates_imported", "candidate_deleted"]
    written = " ".join(r.detail or "" for r in rows)
    for private in ("Zulfiya", "Maxfiyeva", "zulfiya@", "+99890", "Maxfiy", "Xat matni", "Sirli", "Nomzod"):
        assert private not in written, private
    assert all(json.loads(r.detail)["user"] == "hr_editor" for r in rows)
    assert json.loads(rows[1].detail)["id"] == cand["id"] and json.loads(rows[6].detail)["id"] == cand["id"]


# ------------------------------------------------------------------ the seed

def test_the_seed_can_run_twice():
    first = recruitment_seed.seed()
    counts = (Job.objects.count(), Candidate.objects.count(), RecruitmentStage.objects.count(), RecruitmentTag.objects.count(),
              CandidateActivity.objects.count(), JobHiringTeamMember.objects.count(), EmployeeProfile.objects.count())
    assert recruitment_seed.seed() == first and all(first.values())
    assert counts == (Job.objects.count(), Candidate.objects.count(), RecruitmentStage.objects.count(), RecruitmentTag.objects.count(),
                      CandidateActivity.objects.count(), JobHiringTeamMember.objects.count(), EmployeeProfile.objects.count())
    assert first["jobs"] == Job.objects.count() and first["candidates"] == Candidate.objects.count()
    assert set(RecruitmentStage.objects.exclude(kind="CUSTOM").values_list("legacy_id", flat=True)) == {
        "st-applied", "st-offered", "st-hired", "st-rejected"}
    job = Job.objects.get(legacy_id="job-3d-designer")
    assert job.candidates.exists() and job.stage_links.count() == RecruitmentStage.objects.count()
    assert all(c.job.stage_links.filter(stage_id=c.stage_id).exists() for c in Candidate.objects.select_related("job"))
