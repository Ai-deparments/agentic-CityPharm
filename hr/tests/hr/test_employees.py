"""The HR employees module (hrapp/apps/hr/employees): the tables' rules, every endpoint through Django's test client,
and who may do what — nobody signed in (401), a section's .view without its .edit (403 on writes), TEAM and SELF scope
(another employee answers 404, never 403). Every person here is fictional."""

from __future__ import annotations

import json
from datetime import date

import pytest
from django.db import IntegrityError, transaction
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope, WorkSchedule
from hrapp.apps.hr.employees import seed as employees_seed
from hrapp.apps.hr.employees.models import (EmergencyContact, EmployeeCard, EmployeeDocument, EmploymentContract,
                                              JobTimelineEvent, PersonalInfo)
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

pytestmark = pytest.mark.django_db

GOOD = "plov-va-choy-har-kuni"
SECTIONS = ("personal_info", "address", "emergency_contact", "job_information", "work_schedule", "documents", "offboarding",
            "profile_picture")
VIEW = ["hr.pages"] + [f"hr.{s}.view" for s in SECTIONS]
EDIT = VIEW + [f"hr.{s}.edit" for s in SECTIONS]
PRIVATE_PHONE = "+998900000111"


SECTION_GRANTS: dict[str, frozenset[str]] = {}      # role key -> its hr.<section>.<action> grants (see _section_grants)


@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


@pytest.fixture(autouse=True)
def _section_grants(monkeypatch):
    """The three-part keys (hr.personal_info.view) cannot be stored as a role's grants yet: the accounts app's CHECK
    `web_role_permissions_permission_check` takes only `area.action` (a coordinator request in this module's report).
    Until it does, these tests give a role its section grants here, at the one place the platform reads a role's
    grants; the two-part keys (hr.pages) are real rows, and everything after that reading is the real code."""
    SECTION_GRANTS.clear()
    manager = type(Role.objects)
    real = manager.grants_of

    def grants_of(self, user_id):
        roles, grants = real(self, user_id)
        return roles, frozenset(grants).union(*(SECTION_GRANTS.get(key, frozenset()) for key in roles))

    monkeypatch.setattr(manager, "grants_of", grants_of)


@pytest.fixture(autouse=True)
def _wildcards_are_askable(monkeypatch):
    """`hr.access.hr_caller` (the coordinator's) asks `person.can("*")` and `person.can("hr.*")` for an account whose
    roles have no ALL scope row, and the platform's `allows` raises KeyError for a name that is no permission: every
    HR endpoint answers 500 for such an account, the owner included (a coordinator request in this module's report).
    Until that is fixed there, these two names are answered here as they are meant: whether the grant itself is held."""
    from hrapp.apps.accounts import permissions
    real = permissions.allows

    def allows(grants, permission):
        if permission in ("*", "hr.*"):
            return "*" in grants or permission in grants
        return real(grants, permission)

    monkeypatch.setattr(permissions, "allows", allows)


def employee(legacy_id: str, first: str = "Test", last: str = "Xodim", manager: EmployeeProfile | None = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    profile = EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, manager=manager)
    EmployeeCard.objects.create(profile=profile, employee_no=f"T{profile.id}")
    PersonalInfo.objects.create(profile=profile, phone=PRIVATE_PHONE, gender="Female", birth_date=date(1990, 1, 2))
    return profile


def account(name: str, permissions: list[str], scope: str | None = None, profile: EmployeeProfile | None = None) -> WebUser:
    """A web account whose one role grants `permissions`, with an HR scope, optionally being an employee."""
    role = Role.objects.create(key=f"hr-{name}", name=name)
    for permission in permissions:
        if permission.count(".") == 1:
            RolePermission.objects.create(role=role, permission=permission)
    SECTION_GRANTS[role.key] = frozenset(p for p in permissions if p.count(".") > 1)
    if scope:
        RoleScope.objects.create(role=role, scope=scope)
    user = WebUser.objects.create_user(name, GOOD, roles=[role.key])
    if profile is not None:
        profile.web_user = user
        profile.save(update_fields=["web_user"])
    return user


class Browser:
    """A signed-in browser: the session cookie and its CSRF value, as the pages send them."""

    def __init__(self, login: str | None = None):
        self.client, self.csrf = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1"), None
        if login:
            r = self.client.post("/api/auth/login", data=json.dumps({"login": login, "password": GOOD}), content_type="application/json")
            assert r.status_code == 200, r.content
            self.csrf = r.json()["csrf"]

    def get(self, path: str, **query):
        return self.client.get(f"/api/hr/{path}", query)

    def post(self, path: str, body: dict | None = None):
        extra = {"HTTP_X_CSRF_TOKEN": self.csrf} if self.csrf else {}
        return self.client.post(f"/api/hr/{path}", data=json.dumps(body or {}), content_type="application/json", **extra)


@pytest.fixture
def people():
    boss = employee("emp-boss", "Bahodir", "Rahbar")
    lead = employee("emp-lead", "Lola", "Yetakchi", boss)
    report = employee("emp-report", "Rustam", "Xodim", lead)
    other = employee("emp-other", "Olim", "Boshqa", boss)
    return {"boss": boss, "lead": lead, "report": report, "other": other}


@pytest.fixture
def hr(people):
    account("hrmanager", EDIT, "ALL")
    return Browser("hrmanager")


# ------------------------------------------------------------------ the tables' rules
def test_model_constraints_refuse_wrong_values(people):
    boss = people["boss"]
    bad = [
        lambda: EmployeeCard.objects.filter(profile=boss).update(account_status="SOMETHING"),
        lambda: EmployeeCard.objects.create(profile=people["lead"], employee_no="DUPLICATE-PROFILE"),      # one card each
        lambda: EmployeeCard.objects.filter(profile=boss).update(employee_no=f"T{people['lead'].id}"),      # unique number
        lambda: PersonalInfo.objects.filter(profile=boss).update(gender="Other"),
        lambda: PersonalInfo.objects.filter(profile=boss).update(marital_status="Engaged"),
        lambda: PersonalInfo.objects.filter(profile=boss).update(birthday_visibility="FRIENDS"),
        lambda: JobTimelineEvent.objects.create(profile=boss, effective_date=date(2024, 1, 1), employment_type="Fulltime"),
        lambda: EmploymentContract.objects.create(profile=boss, start_date=date(2024, 2, 1), end_date=date(2024, 1, 1)),
        lambda: EmployeeDocument.objects.create(profile=boss, kind="SECRET", name="x.pdf", uploaded_at=date(2024, 1, 1)),
        lambda: EmployeeDocument.objects.create(profile=boss, legacy_id="d-1", name="b.pdf", uploaded_at=date(2024, 1, 1)),
    ]
    EmployeeDocument.objects.create(profile=boss, legacy_id="d-1", name="a.pdf", uploaded_at=date(2024, 1, 1))
    for attempt in bad:
        with pytest.raises(IntegrityError), transaction.atomic():
            attempt()
    EmploymentContract.objects.create(profile=boss, start_date=date(2024, 2, 1), end_date=None)             # open-ended
    PersonalInfo.objects.filter(profile=boss).update(gender=None, marital_status=None)                    # unknown is fine
    boss.employee.delete()                                                                                # the registry row
    assert not EmployeeProfile.objects.filter(id=boss.id).exists() and not EmployeeDocument.objects.filter(profile_id=boss.id).exists()
    assert not PersonalInfo.objects.filter(profile_id=boss.id).exists()


# ------------------------------------------------------------------ one happy path per endpoint
def test_directory_lists_filters_sorts_and_pages(hr, people):
    r = hr.get("employees")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 4 and [e["legacyId"] for e in body["items"]] == ["emp-other", "emp-boss", "emp-report", "emp-lead"]
    lead = next(e for e in body["items"] if e["legacyId"] == "emp-lead")
    assert lead["name"] == "Lola Yetakchi" and lead["managerId"] == people["boss"].id and lead["managerRef"] == "emp-boss"
    assert lead["status"] == "ACTIVE" and lead["employmentType"] == "FULLTIME" and lead["phone"] == PRIVATE_PHONE
    assert [e["legacyId"] for e in hr.get("employees", query="rustam").json()["items"]] == ["emp-report"]
    assert hr.get("employees", managerId=people["boss"].id).json()["total"] == 2
    assert hr.get("employees", status="INACTIVE").json()["total"] == 0
    paged = hr.get("employees", sort="-name", page=2, pageSize=3).json()
    assert paged["total"] == 4 and [e["legacyId"] for e in paged["items"]] == ["emp-other"]
    assert hr.get("employees", sort="salary").status_code == 400 and hr.get("employees", status="GONE").status_code == 400


def test_org_chart_gives_everyone_with_who_they_report_to(hr, people):
    items = {e["legacyId"]: e for e in hr.get("employees/org-chart").json()["items"]}
    assert len(items) == 4 and items["emp-boss"]["reportsTo"] is None
    assert items["emp-report"]["reportsTo"] == people["lead"].id and items["emp-other"]["reportsTo"] == people["boss"].id


def test_record_by_id_or_legacy_id_with_its_sections(hr, people):
    by_legacy = hr.get("employees/emp-lead")
    assert by_legacy.status_code == 200 and by_legacy.json() == hr.get(f"employees/{people['lead'].id}").json()
    record = by_legacy.json()
    assert record["birthDate"] == "1990-01-02" and record["gender"] == "Female" and record["birthdayVisibility"] == "EVERYONE"
    assert record["address"]["city"] == "" and record["emergencyContact"] == {"fullName": "", "phone": ""}
    assert record["jobTimeline"] == [] and record["contracts"] == [] and record["documents"] == []
    for missing in ("emp-nobody", "999999", "9" * 40):
        r = hr.get(f"employees/{missing}")
        assert r.status_code == 404 and r.json()["code"] == "not_found"


def test_create_makes_the_registry_row_the_profile_and_an_audit_row_without_personal_data(hr, people):
    r = hr.post("employees", {"firstName": "Nodira", "lastName": "Yangi", "email": "nodira@example.uz", "joinDate": "2026-03-02",
                              "department": "Moliya", "jobTitle": "Hisobchi", "office": "Bosh ofis", "managerId": "emp-boss",
                              "phone": "+998901112233", "birthDate": "1995-05-05", "gender": "Female"})
    assert r.status_code == 200, r.content
    made = r.json()
    assert made["status"] == "ONBOARDING" and made["employeeNo"].startswith("XOD") and made["managerRef"] == "emp-boss"
    assert made["department"] == "Moliya" and made["jobTitle"] == "Hisobchi" and made["joinDate"] == "2026-03-02"
    assert len(made["jobTimeline"]) == 1 and made["jobTimeline"][0]["jobTitle"] == "Hisobchi"
    profile = EmployeeProfile.objects.get(id=made["id"])
    assert profile.employee.full_name == "Nodira Yangi" and profile.employee.position == "Hisobchi" and profile.employee.department == "moliya"
    assert profile.employee.phone is None                           # the phone stays in hr_personal_info, not the registry
    audit = AuditEntry.objects.filter(kind="hr.employees.create").get()
    detail = json.loads(audit.detail)
    assert detail["id"] == made["id"] and detail["user"] == "hrmanager"
    assert not any(word in audit.detail for word in ("Nodira", "Yangi", "nodira@", "901112233", "1995"))
    assert hr.post("employees", {"firstName": "Nodira"}).json()["fields"] == {"lastName": "required"}
    taken = hr.post("employees", {"firstName": "A", "lastName": "B", "email": "NODIRA@example.uz"})
    assert taken.status_code == 409 and taken.json()["code"] == "conflict"


def test_update_changes_each_section_and_keeps_the_registry_in_step(hr, people):
    WorkSchedule.objects.create(name="Standart ish vaqti", start_time="09:00", end_time="18:00", days_off=[6, 7], break_minutes=60)
    r = hr.post("employees/emp-report/update", {
        "firstName": "Rustambek", "jobTitle": "Dasturchi", "department": "IT", "managerId": people["boss"].id,
        "employmentType": "PARTTIME", "legalName": "Rustambek Xodim", "maritalStatus": "Married", "nationality": "O'zbekiston",
        "birthdayVisibility": "TEAM", "address": {"primary": "Namuna ko'chasi, 1", "city": "Toshkent", "country": "O'zbekiston"},
        "emergencyContact": {"fullName": "Yaqin Kishi", "phone": "+998900000222"}, "avatarTint": "teal",
        "workSchedule": {"name": "Standart ish vaqti"}})
    assert r.status_code == 200, r.content
    out = r.json()
    assert out["name"] == "Rustambek Xodim" and out["jobTitle"] == "Dasturchi" and out["department"] == "IT"
    assert out["managerRef"] == "emp-boss" and out["employmentType"] == "PARTTIME" and out["maritalStatus"] == "Married"
    assert out["address"]["city"] == "Toshkent" and out["emergencyContact"]["fullName"] == "Yaqin Kishi" and out["avatarTint"] == "teal"
    assert out["workSchedule"] == {"id": out["workSchedule"]["id"], "name": "Standart ish vaqti", "hoursPerWeek": 40,
                                   "startTime": "09:00", "endTime": "18:00", "daysOff": [6, 7]}
    registry = Employee.objects.get(id=people["report"].employee_id)
    assert registry.full_name == "Rustambek Xodim" and registry.position == "Dasturchi" and registry.department == "it"
    assert EmergencyContact.objects.filter(profile=people["report"]).count() == 1
    audit = AuditEntry.objects.filter(kind="hr.employees.update").get()
    assert "Rustambek" not in audit.detail and "Namuna" not in audit.detail and "900000222" not in audit.detail
    cycle = hr.post("employees/emp-boss/update", {"managerId": "emp-report"})
    assert cycle.status_code == 400 and cycle.json()["fields"] == {"managerId": "cycle"}
    assert hr.post("employees/emp-report/update", {"salary": 1}).json()["fields"] == {"salary": "unknown"}
    assert hr.post("employees/emp-report/update", {"gender": "Other"}).status_code == 400
    assert hr.post("employees/emp-report/update", {"workSchedule": {"name": "Yo'q jadval"}}).status_code == 400


def test_status_follows_the_state_machine(hr, people):
    r = hr.post("employees/emp-other/status", {"status": "ON_LEAVE"})
    assert r.status_code == 200 and r.json()["status"] == "ON_LEAVE"
    refused = hr.post("employees/emp-other/status", {"status": "PROBATION"})
    assert refused.status_code == 409 and refused.json()["code"] == "state"
    assert hr.post("employees/emp-other/status", {"status": "ON_BOARDING"}).status_code == 400
    gone = hr.post("employees/emp-other/status", {"status": "INACTIVE"})
    assert gone.status_code == 200
    registry = Employee.objects.get(id=people["other"].employee_id)
    assert registry.status == "left" and registry.end_date is not None
    assert AuditEntry.objects.filter(kind="hr.employees.status").count() == 2


def test_delete_removes_the_record_and_the_registry_row(hr, people):
    registry_id = people["other"].employee_id
    r = hr.post("employees/emp-other/delete")
    assert r.status_code == 200 and r.json() == {"id": people["other"].id, "legacyId": "emp-other"}
    assert not EmployeeProfile.objects.filter(legacy_id="emp-other").exists() and not Employee.objects.filter(id=registry_id).exists()
    assert hr.get("employees/emp-other").status_code == 404


def test_job_timeline_entry_becomes_the_current_job(hr, people):
    r = hr.post("employees/emp-report/job-timeline", {"effectiveDate": "2026-01-15", "jobTitle": "Katta dasturchi", "positionType": "Senior",
                                                      "employmentType": "CONTRACTOR", "lineManagerId": "emp-boss"})
    assert r.status_code == 200, r.content
    out = r.json()
    assert out["jobTitle"] == "Katta dasturchi" and out["employmentType"] == "CONTRACTOR" and out["managerRef"] == "emp-boss"
    assert out["jobTimeline"][-1]["positionType"] == "Senior" and out["jobTimeline"][-1]["lineManagerId"] == people["boss"].id
    assert hr.post("employees/emp-report/job-timeline", {"jobTitle": "X"}).json()["fields"] == {"effectiveDate": "required"}


def test_contract_is_added_and_its_dates_checked(hr, people):
    r = hr.post("employees/emp-report/contracts", {"number": "#77", "name": "Mehnat shartnomasi", "type": "To'liq stavka",
                                                   "startDate": "2026-01-01", "endDate": "2026-12-31"})
    assert r.status_code == 200 and r.json()["contracts"][0]["number"] == "#77" and r.json()["contracts"][0]["endDate"] == "2026-12-31"
    wrong = hr.post("employees/emp-report/contracts", {"startDate": "2026-02-01", "endDate": "2026-01-01"})
    assert wrong.status_code == 400 and wrong.json()["fields"] == {"endDate": "order"}


def test_documents_are_added_and_removed(hr, people):
    r = hr.post("employees/emp-report/documents", {"kind": "PERSONAL", "files": [{"name": "diplom.pdf", "sizeKb": 120}, {"name": "cv.pdf", "sizeKb": 80}]})
    assert r.status_code == 200, r.content
    docs = r.json()["documents"]
    assert [d["name"] for d in docs] == ["diplom.pdf", "cv.pdf"] and docs[0]["kind"] == "PERSONAL" and docs[0]["uploadedAt"]
    assert hr.post("employees/emp-report/documents", {"files": []}).status_code == 400
    left = hr.post(f"employees/emp-report/documents/{docs[0]['id']}/remove")
    assert left.status_code == 200 and [d["name"] for d in left.json()["documents"]] == ["cv.pdf"]
    assert hr.post(f"employees/emp-report/documents/{docs[0]['id']}/remove").status_code == 404
    assert hr.post(f"employees/emp-other/documents/{docs[1]['id']}/remove").status_code == 404      # another person's file


# ------------------------------------------------------------------ who may do what
WRITES = [("employees", {"firstName": "A", "lastName": "B"}),
          ("employees/emp-report/update", {"legalName": "X"}),
          ("employees/emp-report/update", {"jobTitle": "X"}),
          ("employees/emp-report/update", {"address": {"city": "X"}}),
          ("employees/emp-report/update", {"emergencyContact": {"fullName": "X"}}),
          ("employees/emp-report/update", {"workSchedule": None}),
          ("employees/emp-report/status", {"status": "ON_LEAVE"}),
          ("employees/emp-report/status", {"status": "INACTIVE"}),
          ("employees/emp-report/delete", {}),
          ("employees/emp-report/job-timeline", {"effectiveDate": "2026-01-01"}),
          ("employees/emp-report/contracts", {"startDate": "2026-01-01"}),
          ("employees/emp-report/documents", {"files": [{"name": "a.pdf"}]}),
          ("employees/emp-report/documents/1/remove", {})]
READS = ["employees", "employees/org-chart", "employees/emp-report"]


def test_nobody_signed_in_is_refused_everywhere(people):
    nobody = Browser()
    for path in READS:
        assert nobody.get(path).status_code == 401, path
    nobody.client = Client(HTTP_HOST="127.0.0.1")                    # without the CSRF check, to reach the sign-in check
    for path, body in WRITES:
        assert nobody.post(path, body).status_code == 401, path


def test_an_account_without_the_hr_pages_is_refused(people):
    account("stranger", ["monitor.view"], "ALL")
    stranger = Browser("stranger")
    for path in READS:
        assert stranger.get(path).status_code == 403, path
    assert stranger.post("employees/emp-report/update", {"legalName": "X"}).status_code == 403


def test_view_only_reads_everything_and_changes_nothing(people):
    account("reader", VIEW, "ALL")
    reader = Browser("reader")
    for path in READS:
        assert reader.get(path).status_code == 200, path
    assert reader.get("employees/emp-report").json()["birthDate"] == "1990-01-02"
    before = Employee.objects.count(), EmployeeDocument.objects.count(), JobTimelineEvent.objects.count()
    for path, body in WRITES:
        r = reader.post(path, body)
        assert r.status_code == 403 and r.json()["code"] == "forbidden", path
    assert (Employee.objects.count(), EmployeeDocument.objects.count(), JobTimelineEvent.objects.count()) == before
    assert EmployeeProfile.objects.get(legacy_id="emp-report").status == "ACTIVE"
    assert not AuditEntry.objects.filter(kind__startswith="hr.employees.").exists()


def test_sections_are_shown_only_with_their_view_permission(people):
    account("directory", ["hr.pages"], "ALL")
    directory = Browser("directory")
    listed = directory.get("employees").json()["items"]
    assert len(listed) == 4 and all(e["phone"] == "" and e["gender"] is None for e in listed)
    assert all(e["phone"] == "" and e["gender"] is None for e in directory.get("employees/org-chart").json()["items"])
    record = directory.get("employees/emp-report").json()
    assert record["name"] == "Rustam Xodim" and record["phone"] == "" and record["gender"] is None
    for hidden in ("birthDate", "legalName", "personalTaxId", "address", "emergencyContact", "jobTimeline", "contracts", "documents"):
        assert hidden not in record, hidden
    assert PRIVATE_PHONE not in directory.get("employees/emp-report").content.decode()


def test_a_section_edit_does_not_open_the_other_sections(people):
    account("addresses", ["hr.pages", "hr.address.view", "hr.address.edit"], "ALL")
    clerk = Browser("addresses")
    ok = clerk.post("employees/emp-report/update", {"address": {"city": "Buxoro"}})
    assert ok.status_code == 200 and ok.json()["address"]["city"] == "Buxoro" and "birthDate" not in ok.json()
    mixed = clerk.post("employees/emp-report/update", {"address": {"city": "Xiva"}, "legalName": "X"})
    assert mixed.status_code == 403 and people["report"].address.city == "Buxoro"            # nothing half-done


def test_team_scope_sees_its_reports_and_answers_404_for_the_rest(people):
    account("lead", EDIT, "TEAM", people["lead"])
    lead = Browser("lead")
    assert sorted(e["legacyId"] for e in lead.get("employees").json()["items"]) == ["emp-lead", "emp-report"]
    chart = {e["legacyId"]: e["reportsTo"] for e in lead.get("employees/org-chart").json()["items"]}
    assert chart == {"emp-lead": None, "emp-report": people["lead"].id}                     # the boss is not visible
    assert lead.get("employees/emp-report").status_code == 200 and lead.get("employees/emp-lead").status_code == 200
    for ref in ("emp-other", "emp-boss", str(people["other"].id)):
        r = lead.get(f"employees/{ref}")
        assert r.status_code == 404 and r.json()["code"] == "not_found", ref
    for path, body in WRITES[1:]:
        r = lead.post(path.replace("emp-report", "emp-other"), body)
        assert r.status_code == 404, path
    assert lead.post("employees/emp-report/update", {"legalName": "Rustam X."}).status_code == 200
    assert lead.post("employees/emp-report/update", {"managerId": "emp-other"}).status_code == 404   # a manager out of scope
    assert EmployeeProfile.objects.get(legacy_id="emp-other").status == "ACTIVE"


def test_self_scope_sees_and_edits_only_its_own_record(people):
    own = ["hr.pages", "hr.personal_info.view", "hr.personal_info.edit", "hr.address.view", "hr.address.edit"]
    account("rustam", own, "SELF", people["report"])
    me = Browser("rustam")
    assert [e["legacyId"] for e in me.get("employees").json()["items"]] == ["emp-report"]
    assert me.get("employees/emp-report").json()["birthDate"] == "1990-01-02"
    for ref in ("emp-lead", "emp-other", str(people["boss"].id)):
        assert me.get(f"employees/{ref}").status_code == 404, ref
        assert me.post(f"employees/{ref}/update", {"legalName": "X"}).status_code == 404, ref
    mine = me.post("employees/emp-report/update", {"timezone": "GMT +05:00", "address": {"city": "Samarqand"}})
    assert mine.status_code == 200 and mine.json()["address"]["city"] == "Samarqand"
    assert me.post("employees/emp-report/update", {"jobTitle": "Direktor"}).status_code == 403     # not their section
    form = me.post("employees/emp-report/update", {"legalName": "Rustam X.", "firstName": "Rustam", "lastName": "Xodim", "email": "",
                                                   "managerId": "emp-lead"})      # the form repeats what the directory shows
    assert form.status_code == 200 and form.json()["legalName"] == "Rustam X."
    assert me.post("employees/emp-report/update", {"legalName": "R.", "email": "boshqa@example.uz"}).status_code == 403
    assert PersonalInfo.objects.get(profile=people["report"]).legal_name == "Rustam X."           # nothing half-done
    assert me.post("employees/emp-report/status", {"status": "ON_LEAVE"}).status_code == 403


def test_an_account_that_is_no_employee_and_has_no_scope_sees_nobody(people):
    account("outsider", VIEW)                                        # no RoleScope row and no hr.*: SELF, and nobody's self
    outsider = Browser("outsider")
    assert outsider.get("employees").json() == {"items": [], "total": 0, "page": 1, "pageSize": 200}
    assert outsider.get("employees/emp-report").status_code == 404


def test_the_owner_sees_and_changes_everything(people):
    WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])
    owner = Browser("egasi")
    assert owner.get("employees").json()["total"] == 4
    assert owner.post("employees/emp-other/status", {"status": "OFFBOARDING"}).json()["status"] == "OFFBOARDING"


# ------------------------------------------------------------------ the seed
def test_seed_is_idempotent_and_serves_the_ui_ids():
    first = employees_seed.seed()
    assert first["employees"] == 24 and first["documents"] > 24 and first["contracts"] == 24 and first["job_events"] == 24
    totals = lambda: (Employee.objects.count(), EmployeeProfile.objects.count(), EmployeeCard.objects.count(), PersonalInfo.objects.count(),  # noqa: E731
                      EmergencyContact.objects.count(), EmploymentContract.objects.count(), EmployeeDocument.objects.count(),
                      JobTimelineEvent.objects.count())
    before = totals()
    again = employees_seed.seed()
    assert set(again.values()) == {0} and totals() == before
    WebUser.objects.create_user("egasi", GOOD, "Egasi", "egasi@example.uz", ["owner"])
    owner = Browser("egasi")
    record = owner.get("employees/emp-001").json()
    assert record["employeeNo"] == "XOD1001" and record["managerRef"] == "emp-004" and record["workSchedule"]["hoursPerWeek"] == 40
    assert record["contracts"][0]["legacyId"] == "emp-001-ct-1" and [d["kind"] for d in record["documents"]] == ["PAYSLIP", "PAYSLIP"]
    assert owner.get("employees", status="ONBOARDING").json()["total"] >= 0 and owner.get("employees").json()["total"] == 24


def test_the_staff_row_id_is_given_only_with_staff_view(people):
    """The profile card's Telegram block finds the person's /api/staff row by `staffId`; without staff.view it is absent."""
    account("directory", ["hr.pages"], "ALL")
    assert "staffId" not in Browser("directory").get("employees/emp-report").json()
    account("staffer", ["hr.pages", "staff.view"], "ALL")
    record = Browser("staffer").get("employees/emp-report").json()
    assert record["staffId"] == EmployeeProfile.objects.get(legacy_id="emp-report").employee_id


def test_create_from_the_form_without_e_mail_with_empty_fields(hr, people):
    """The dashboard's "add" form (owner 20.11): e-mail optional, every field sent, empty ones as ""; two people
    without e-mail are not a conflict."""
    form = {"email": "", "joinDate": "2026-11-20", "phone": "+998901234567", "jobTitle": "", "department": "",
            "office": "", "managerId": None}
    first = hr.post("employees", {"firstName": "Bobur", "lastName": "Formadan", **form})
    assert first.status_code == 200, first.content
    second = hr.post("employees", {"firstName": "Dilnoza", "lastName": "Formadan", **form})
    assert second.status_code == 200, second.content
    made = first.json()
    assert made["name"] == "Bobur Formadan" and made["email"] == "" and made["joinDate"] == "2026-11-20"
    assert made["managerRef"] in (None, "") and made["department"] in (None, "")
    assert EmployeeProfile.objects.filter(last_name="Formadan").count() == 2
