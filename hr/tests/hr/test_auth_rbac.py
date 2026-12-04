"""The HR module's RBAC bridge (hrapp/apps/hr/auth; docs/integration/SECURITY_PLAN.md §1–§2): the four HR roles as web
roles with exactly the blueprint's matrix, /api/hr/me for each role, and the /hr page gated by hr.pages."""

from __future__ import annotations

import json

import pytest
from django.test import Client

from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.accounts.permissions import PERMISSIONS
from hrapp.apps.hr.auth.roles import HR_ROLES, SECTIONS, ensure_hr_roles, grants_of, hr_role, matrix_of
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope
from hrapp.runtime.clock import company_date
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"


def browser(**extra):
    return Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1", **extra)


def post(client, path, data=None, csrf=None, **extra):
    if csrf:
        extra["HTTP_X_CSRF_TOKEN"] = csrf
    return client.post(path, data=json.dumps({} if data is None else data), content_type="application/json", **extra)


def sign_in(login, password=GOOD):
    client = browser()
    r = post(client, "/api/auth/login", {"login": login, "password": password})
    assert r.status_code == 200, r.content
    return client, r.json()["csrf"]


def employee(legacy_id: str, first: str = "Test", last: str = "Xodim", **fields) -> EmployeeProfile:
    profile = EmployeeProfile.objects.filter(legacy_id=legacy_id).first()
    if profile:
        return profile
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, **fields)


def account(username: str, *roles: str) -> WebUser:
    return WebUser.objects.create_user(username, GOOD, username.title(), f"{username}@example.uz", list(roles))


@pytest.fixture(autouse=True)
def fresh_login_throttle():
    """The sign-in throttle counts per address in process memory (10 a minute); this file signs in more often than that
    from one address, so each test starts with an empty counter. The throttle itself is covered by tests/test_auth.py."""
    from hrapp.apps.accounts.backends import LOGIN_THROTTLE
    LOGIN_THROTTLE.hits.clear()
    yield
    LOGIN_THROTTLE.hits.clear()


# COORDINATOR REQUEST (blocking in production): accounts.RolePermission's CHECK `web_role_permissions_permission_check`
# is `^[a-z][a-z_]*\.([a-z_]+|\*)$` — two segments — so no `hr.<section>.view` grant can be stored until an accounts
# migration relaxes it to `^[a-z][a-z_]*(\.[a-z_]+)*\.([a-z_]+|\*)$`. Until then these tests relax it inside their own
# transaction (ALTER TABLE is transactional in PostgreSQL: rolled back with the test, so test_django_schema is unaffected).
HR_PERMISSION_KEY = r"^[a-z][a-z_]*(\.[a-z_]+)*\.([a-z_]+|\*)$"


@pytest.fixture
def three_segment_keys(db):
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")
        cur.execute("ALTER TABLE web_role_permissions ADD CONSTRAINT web_role_permissions_permission_check "
                    "CHECK (permission = '*' OR permission ~ %s)", [HR_PERMISSION_KEY])


@pytest.fixture
def hr_roles(three_segment_keys):
    ensure_hr_roles()


# ------------------------------------------------------------------ the roles
def test_ensure_hr_roles_is_idempotent_and_grants_exactly_the_matrix(three_segment_keys):
    first = ensure_hr_roles()
    assert first == {"roles_created": 4, "roles_updated": 0}
    before = {r.key: (r.permissions(), r.hr_scope.scope) for r in Role.objects.filter(key__startswith="hr_")}
    second = ensure_hr_roles()
    assert second == {"roles_created": 0, "roles_updated": 4}
    after = {r.key: (r.permissions(), r.hr_scope.scope) for r in Role.objects.filter(key__startswith="hr_")}
    # + hr_finance (Moliya), made by migration 0017 (the payroll sheet), not by ensure_hr_roles
    assert before == after and Role.objects.filter(key__startswith="hr_").count() == 5
    assert RoleScope.objects.count() == 5
    finance = Role.objects.get(key="hr_finance")
    assert set(finance.permissions()) == {"hr.pages", "hr.payroll_finance.view", "hr.payroll_finance.edit"}

    admin = Role.objects.get(key="hr_admin")
    assert admin.builtin and set(admin.permissions()) == {"hr.*", "hr.pages"} and admin.hr_scope.scope == "ALL"

    # the Human Resource column (SECURITY_REQUIREMENTS.md §3.4): VE everywhere but bank_info/payroll/payroll_admin (V), billing (—)
    specialist = set(Role.objects.get(key="hr_specialist").permissions())
    expected = {"hr.pages"}
    for section in SECTIONS:
        if section == "billing":
            continue
        expected.add(f"hr.{section}.view")
        if section not in ("bank_info", "payroll", "payroll_admin"):
            expected.add(f"hr.{section}.edit")
    assert specialist == expected
    assert Role.objects.get(key="hr_specialist").hr_scope.scope == "ALL"

    # the Manager column: VE on job_information/work_schedule/messages and — the owner's decision, 2026-11-10 — on
    # time_off and attendance (a manager approves leave and attendance corrections of direct reports; whom they may
    # decide for is HrCaller.decides_for); nothing on bank/payroll/admin
    manager = set(Role.objects.get(key="hr_manager").permissions())
    assert {"hr.job_information.edit", "hr.work_schedule.edit", "hr.messages.edit", "hr.time_off.view", "hr.checklists.view",
            "hr.time_off.edit", "hr.attendance.edit", "hr.pages"} <= manager
    assert not manager & {"hr.bank_info.view", "hr.payroll.view", "hr.recruitment.view", "hr.settings.view",
                          "hr.reports.view", "hr.billing.view", "hr.time_off_admin.view", "hr.time_off_admin.edit",
                          "hr.attendance_admin.view", "hr.attendance_admin.edit"}
    assert Role.objects.get(key="hr_manager").hr_scope.scope == "TEAM"

    # the Employee column: VE on own picture/personal/address/emergency/documents/messages, V on the rest, no payroll
    emp = set(Role.objects.get(key="hr_employee").permissions())
    assert {"hr.profile_picture.edit", "hr.personal_info.edit", "hr.address.edit", "hr.emergency_contact.edit",
            "hr.documents.edit", "hr.messages.edit", "hr.bank_info.view", "hr.time_off.view", "hr.news.view"} <= emp
    assert not emp & {"hr.payroll.view", "hr.recruitment.view", "hr.checklists.view", "hr.settings.view", "hr.job_information.edit"}
    assert Role.objects.get(key="hr_employee").hr_scope.scope == "SELF"
    assert "hr.pages" not in emp                       # the cabinet is HR's (03.12): an employee lives in the Mini App

    # every grant is a permission the platform knows, and the matrix round-trips
    for spec in HR_ROLES:
        assert all(g == "hr.*" or g in PERMISSIONS for g in spec.grants())
        if not spec.wildcard:
            assert matrix_of(grants_of(spec.matrix)) == spec.matrix


def test_ensure_hr_roles_keeps_a_companys_edits_but_restores_the_admin_matrix(hr_roles):
    specialist = Role.objects.get(key="hr_specialist")
    RolePermission.objects.filter(role=specialist, permission="hr.news.edit").delete()
    RolePermission.objects.filter(role=specialist, permission="hr.pages").delete()
    admin = Role.objects.get(key="hr_admin")
    RolePermission.objects.filter(role=admin).delete()
    RoleScope.objects.filter(role=admin).update(scope="SELF")
    ensure_hr_roles()
    assert "hr.news.edit" not in specialist.permissions() and "hr.pages" in specialist.permissions()
    assert set(admin.permissions()) == {"hr.*", "hr.pages"} and RoleScope.objects.get(role=admin).scope == "ALL"


# ------------------------------------------------------------------ /api/hr/me
@pytest.mark.django_db
def test_me_answers_each_role_and_401_when_nobody_is_signed_in(hr_roles):
    assert browser().get("/api/hr/me").status_code == 401
    boss = employee("emp-001", "Nilufar", "Karimova")
    report = employee("emp-002", "Dilnoza", "Karimova", manager=boss)
    expectations = {"hr_admin": "ALL", "hr_specialist": "ALL", "hr_manager": "TEAM"}
    xodim = account("hr.employee", "hr_employee")        # the cabinet is HR's (03.12): the employee's role has no hr.pages
    client, _ = sign_in(xodim.username)
    assert client.get("/api/hr/me").status_code == 403
    for key, scope in expectations.items():
        user = account(key.replace("_", "."), key)
        client, _ = sign_in(user.username)
        body = client.get("/api/hr/me").json()
        assert body["user"]["username"] == user.username and body["user"]["roles"] == [key]
        assert body["scope"] == scope and body["employee"] is None
        assert body["today"] == company_date().isoformat()          # the company's day, for the pages' default periods
        assert "hr.pages" in body["user"]["permissions"]
        if key == "hr_admin":
            assert "hr.*" in body["user"]["permissions"]
        else:
            assert set(body["user"]["permissions"]) == set(hr_role(key).grants())

    manager = WebUser.objects.get(username="hr.manager")
    boss.web_user = manager
    boss.save()
    client, _ = sign_in("hr.manager")
    body = client.get("/api/hr/me").json()
    assert body["employee"] == {"id": boss.id, "legacyId": "emp-001", "firstName": "Nilufar", "lastName": "Karimova",
                                "departmentId": None, "managerId": None}
    assert body["scope"] == "TEAM" and report.manager_id == boss.id

    account("tomosha", "viewer")                            # no hr.pages → 403
    client, _ = sign_in("tomosha")
    assert client.get("/api/hr/me").status_code == 403


@pytest.mark.django_db
def test_me_for_the_owner_is_scope_all(hr_roles):
    account("egasi", "owner")                               # the owner's `*` sees everything: scope ALL
    client, _ = sign_in("egasi")
    r = client.get("/api/hr/me")
    assert r.status_code == 200
    body = r.json()
    assert body["scope"] == "ALL" and body["user"]["permissions"] == ["*"]


# ------------------------------------------------------------------ the /hr page
@pytest.mark.django_db
def test_hr_page_redirects_to_login_when_signed_out_and_opens_with_hr_pages(hr_roles, settings):
    r = browser().get("/hr/time-off")
    assert r.status_code == 302 and r["Location"] == "/login?next=/hr/time-off"
    account("hr.rahbar", "hr_manager")
    client, _ = sign_in("hr.rahbar")
    r = client.get("/hr")
    assert r.status_code in (200, 404)                       # 404 only when the frontend is not built in this checkout
    assert "login" not in r.get("Location", "")
    account("hr.xodim", "hr_employee")                       # the cabinet is HR's (03.12): an employee is turned away
    client, _ = sign_in("hr.xodim")
    r = client.get("/hr")
    assert r.status_code == 302 and r["Location"] == "/login?denied=/hr"
    account("tomosha", "viewer")
    client, _ = sign_in("tomosha")
    r = client.get("/hr")
    assert r.status_code == 302 and r["Location"] == "/login?denied=/hr"


# ------------------------------------------------------------------ roles endpoints
@pytest.mark.django_db
def test_roles_endpoints_serve_the_matrix_and_change_only_editable_roles(hr_roles):
    account("hr.admin", "hr_admin")
    account("hr.spec", "hr_specialist")
    account("hr.xodim", "hr_employee")
    account("tomosha", "viewer")

    client, csrf = sign_in("hr.admin")
    listing = client.get("/api/hr/roles").json()
    by_key = {r["key"]: r for r in listing["items"]}
    assert set(by_key) >= {"hr_admin", "hr_specialist", "hr_manager", "hr_employee"}
    assert "viewer" not in by_key                                # nothing in HR → not an HR role
    assert by_key["owner"]["immutable"] and not by_key["owner"]["isDefault"]   # `*` reaches HR too; never editable here
    assert by_key["hr_admin"]["immutable"] and by_key["hr_admin"]["isDefault"] and by_key["hr_admin"]["scope"] == "all"
    assert by_key["hr_admin"]["permissions"] == {s: "view_edit" for s in SECTIONS}
    assert by_key["hr_specialist"]["permissions"]["bank_info"] == "view" and by_key["hr_specialist"]["permissions"]["billing"] == "none"
    assert by_key["hr_manager"]["scope"] == "team" and by_key["hr_employee"]["memberCount"] == 1
    assert [s["key"] for s in listing["sections"]] == list(SECTIONS)

    employee_role = by_key["hr_employee"]["id"]
    one = client.get(f"/api/hr/roles/{employee_role}").json()
    assert one["memberIds"] == [WebUser.objects.get(username="hr.xodim").id]
    assert client.get("/api/hr/roles/999999").status_code == 404
    assert client.get(f"/api/hr/roles/{Role.objects.get(key='viewer').id}").status_code == 404

    # the admin matrix is immutable; an editable role changes one section at a time
    r = post(client, f"/api/hr/roles/{by_key['hr_admin']['id']}/permissions", {"section": "payroll", "level": "none"}, csrf)
    assert r.status_code == 403
    r = post(client, f"/api/hr/roles/{employee_role}/permissions", {"section": "payroll", "level": "view"}, csrf)
    assert r.status_code == 200 and r.json()["permissions"]["payroll"] == "view"
    assert "hr.payroll.view" in Role.objects.get(key="hr_employee").permissions()
    r = post(client, f"/api/hr/roles/{employee_role}/permissions", {"section": "address", "level": "none"}, csrf)
    assert r.json()["permissions"]["address"] == "none"
    assert not set(Role.objects.get(key="hr_employee").permissions()) & {"hr.address.view", "hr.address.edit"}
    assert post(client, f"/api/hr/roles/{employee_role}/permissions", {"section": "nope", "level": "view"}, csrf).status_code == 400
    assert post(client, f"/api/hr/roles/{employee_role}/permissions", {"section": "news", "level": "admin"}, csrf).status_code == 400
    assert post(client, f"/api/hr/roles/{employee_role}/permissions", {"section": "news", "level": "view"}).status_code == 403  # no CSRF

    users = client.get("/api/hr/users").json()["items"]
    assert {u["username"]: u["roles"] for u in users} == {"hr.admin": ["hr_admin"], "hr.spec": ["hr_specialist"],
                                                          "hr.xodim": ["hr_employee"]}

    # a specialist (hr.settings.edit) may change roles but cannot grant what they do not hold (payroll edit)
    spec_client, spec_csrf = sign_in("hr.spec")
    r = post(spec_client, f"/api/hr/roles/{employee_role}/permissions", {"section": "payroll", "level": "view_edit"}, spec_csrf)
    assert r.status_code == 403
    r = post(spec_client, f"/api/hr/roles/{employee_role}/permissions", {"section": "news", "level": "view_edit"}, spec_csrf)
    assert r.status_code == 200

    # view-only roles read but never write; strangers get nothing
    emp_client, emp_csrf = sign_in("hr.xodim")
    assert emp_client.get("/api/hr/roles").status_code == 403
    assert post(emp_client, f"/api/hr/roles/{employee_role}/permissions", {"section": "payroll", "level": "view_edit"}, emp_csrf).status_code == 403
    viewer_client, _ = sign_in("tomosha")
    assert viewer_client.get("/api/hr/roles").status_code == 403
    assert browser().get("/api/hr/roles").status_code == 401


# ------------------------------------------------------------------ what the HR shell's session reads
@pytest.mark.django_db
def test_me_carries_the_callers_own_email_and_roles_name_their_members(hr_roles):
    user = account("hr.admin", "hr_admin")
    worker = account("hr.xodim", "hr_employee")
    profile = employee("emp-007", "Aziz", "Rahimov")
    profile.web_user = worker
    profile.save()

    client, _ = sign_in("hr.admin")
    assert client.get("/api/hr/me").json()["user"]["email"] == user.email == "hr.admin@example.uz"

    by_key = {r["key"]: r for r in client.get("/api/hr/roles").json()["items"]}
    assert by_key["hr_employee"]["members"] == [{"userId": worker.id, "displayName": worker.display_name,
                                                 "employeeId": profile.id, "employeeLegacyId": "emp-007"}]
    assert by_key["hr_admin"]["members"] == [{"userId": user.id, "displayName": user.display_name,
                                              "employeeId": None, "employeeLegacyId": None}]
    assert by_key["hr_manager"]["members"] == [] and by_key["hr_manager"]["memberCount"] == 0
    one = client.get(f"/api/hr/roles/{by_key['hr_employee']['id']}").json()
    assert one["members"] == by_key["hr_employee"]["members"] and one["memberIds"] == [worker.id]


@pytest.mark.django_db
def test_role_scope_changes_only_for_editable_roles_within_the_actors_own_scope(hr_roles):
    account("hr.admin", "hr_admin")
    account("hr.spec", "hr_specialist")
    account("hr.xodim", "hr_employee")
    ids = {r.key: r.id for r in Role.objects.all()}
    client, csrf = sign_in("hr.admin")

    r = post(client, f"/api/hr/roles/{ids['hr_employee']}/scope", {"scope": "team"}, csrf)
    assert r.status_code == 200 and r.json()["scope"] == "team"
    assert RoleScope.objects.get(role_id=ids["hr_employee"]).scope == "TEAM"
    assert post(client, f"/api/hr/roles/{ids['hr_employee']}/scope", {"scope": "everyone"}, csrf).status_code == 400
    assert post(client, f"/api/hr/roles/{ids['hr_admin']}/scope", {"scope": "self"}, csrf).status_code == 403     # immutable
    assert post(client, f"/api/hr/roles/{ids['owner']}/scope", {"scope": "self"}, csrf).status_code == 403        # `*`
    assert post(client, f"/api/hr/roles/{ids['viewer']}/scope", {"scope": "self"}, csrf).status_code == 404       # not an HR role
    assert post(client, "/api/hr/roles/999999/scope", {"scope": "self"}, csrf).status_code == 404
    assert post(client, f"/api/hr/roles/{ids['hr_employee']}/scope", {"scope": "self"}).status_code == 403        # no CSRF
    assert RoleScope.objects.get(role_id=ids["hr_admin"]).scope == "ALL"

    # a role's own holder never changes its scope, even with hr.settings.edit
    spec, spec_csrf = sign_in("hr.spec")
    assert post(spec, f"/api/hr/roles/{ids['hr_specialist']}/scope", {"scope": "team"}, spec_csrf).status_code == 403
    assert post(spec, f"/api/hr/roles/{ids['hr_manager']}/scope", {"scope": "all"}, spec_csrf).status_code == 200

    # nobody gives a scope wider than their own: a TEAM-scoped account with hr.settings.edit cannot hand out ALL
    RolePermission.objects.create(role_id=ids["hr_manager"], permission="hr.settings.edit")
    RoleScope.objects.filter(role_id=ids["hr_manager"]).update(scope="TEAM")
    account("hr.manager", "hr_manager")
    boss, boss_csrf = sign_in("hr.manager")
    assert post(boss, f"/api/hr/roles/{ids['hr_employee']}/scope", {"scope": "all"}, boss_csrf).status_code == 403
    assert post(boss, f"/api/hr/roles/{ids['hr_employee']}/scope", {"scope": "self"}, boss_csrf).status_code == 200
    assert RoleScope.objects.get(role_id=ids["hr_employee"]).scope == "SELF"

    # without hr.settings.edit, or signed out: nothing
    worker, worker_csrf = sign_in("hr.xodim")
    assert post(worker, f"/api/hr/roles/{ids['hr_manager']}/scope", {"scope": "self"}, worker_csrf).status_code == 403
    assert post(browser(), f"/api/hr/roles/{ids['hr_manager']}/scope", {"scope": "self"}).status_code in (401, 403)
    assert RoleScope.objects.get(role_id=ids["hr_manager"]).scope == "TEAM"


@pytest.mark.django_db
def test_migration_0003_gives_an_existing_manager_role_the_two_decision_rights_and_removes_nothing():
    """A company whose hr_manager role exists keeps its edited grants (ensure_hr_roles never overwrites them); the
    owner's decision that managers approve leave and attendance reaches it through hr.0003, additively."""
    import importlib

    from django.apps import apps as django_apps
    from django.db import connection

    migration = importlib.import_module("hrapp.apps.hr.migrations.0003_manager_decides")
    editor = type("Editor", (), {"connection": connection})()
    migration.grant(django_apps, editor)                                     # no such role: nothing happens
    assert not Role.objects.filter(key="hr_manager").exists()

    role = Role.objects.create(key="hr_manager", name="Manager", builtin=True)
    for permission in ("hr.pages", "hr.time_off.view", "hr.news.view"):      # an edited role: one custom grant kept
        RolePermission.objects.create(role=role, permission=permission)
    migration.grant(django_apps, editor)
    migration.grant(django_apps, editor)                                     # twice: the same rows
    assert sorted(role.grants.values_list("permission", flat=True)) == [
        "hr.attendance.edit", "hr.news.view", "hr.pages", "hr.time_off.edit", "hr.time_off.view"]


@pytest.mark.django_db
def test_after_sign_in_everyone_lands_on_the_hr_pages_and_only_hr_rights_open_them(hr_roles):
    """One sign-in page, one home: `/` sends everyone to `/hr`; the HR pages open for an account holding hr.pages (the
    HR roles and the owner), and an account without it is refused there, not let in."""
    for name, role in (("hrdirektor", "hr_admin"), ("mutaxassis", "hr_specialist"), ("rahbar", "hr_manager")):
        account(name, role)
        client, _ = sign_in(name)
        r = client.get("/")
        assert (r.status_code, r["Location"]) == (302, "/hr"), name
        assert client.get("/hr").status_code == 200                           # and the HR pages open
    account("xodim", "hr_employee")                          # the cabinet is HR's (03.12): an employee is turned away
    client, _ = sign_in("xodim")
    assert client.get("/hr")["Location"] == "/login?denied=/hr"

    account("egasi", "owner")
    owner, _ = sign_in("egasi")
    assert owner.get("/hr").status_code == 200                               # the owner (`*`) may open them

    account("boshqaruvchi", "admin")
    admin, _ = sign_in("boshqaruvchi")
    r = admin.get("/hr")                                                     # the admin role holds no hr.* by itself
    assert (r.status_code, r["Location"]) == (302, "/login?denied=/hr")

    Role.objects.create(key="hech_narsa", name="Hech narsa")
    account("begona", "hech_narsa")
    stranger, _ = sign_in("begona")
    r = stranger.get("/hr/employees")
    assert (r.status_code, r["Location"]) == (302, "/login?denied=/hr/employees")
    assert browser().get("/hr")["Location"] == "/login?next=/hr"             # signed out: the sign-in page
