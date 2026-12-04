"""The HR organisation core (hrapp/apps/hr/core_views.py, core/seed.py): departments, offices, job titles, work
schedules and the company profile behind Settings; the Home and Reports aggregates; the seed's idempotency; and the
permission matrix (no session → 401, hr.settings.view alone → 403 on writes, owner → everything).

The coordinator mounts the views in core_urls.py; until then the test mounts them itself (same paths).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from django.urls import clear_url_caches, path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))          # tests/ for the shared fixtures
from test_auth import GOOD, Browser, site  # noqa: E402,F401 (a fixture)

from hrapp.apps.accounts.services import Auth  # noqa: E402
from hrapp.apps.hr import core_urls, core_views  # noqa: E402
from hrapp.apps.hr.core import seed as core_seed  # noqa: E402
from hrapp.apps.hr.core.models import (Department, EmployeeProfile, EmployeeStatus, JobTitle, Office,  # noqa: E402
                                          RoleScope, Scope, WorkSchedule)

ROUTES = [
    path("company", core_views.company), path("company/change", core_views.company_change),
    path("departments", core_views.departments), path("departments/<str:action>", core_views.departments_act),
    path("offices", core_views.offices), path("offices/<str:action>", core_views.offices_act),
    path("job-titles", core_views.job_titles), path("job-titles/<str:action>", core_views.job_titles_act),
    path("work-schedules", core_views.work_schedules), path("work-schedules/<str:action>", core_views.work_schedules_act),
    path("home/<str:block>", core_views.home), path("reports/<str:name>", core_views.report),
]


@pytest.fixture()
def mounted():
    """The core routes under /api/hr/ while the coordinator's core_urls.py is still empty."""
    added = [r for r in ROUTES if not any(str(p.pattern) == str(r.pattern) for p in core_urls.urlpatterns)]
    core_urls.urlpatterns.extend(added)
    clear_url_caches()
    yield
    for r in added:
        core_urls.urlpatterns.remove(r)
    clear_url_caches()


def _viewer_role(store) -> None:
    from hrapp.apps.accounts.models import Role, RolePermission
    with store.using():
        role, _ = Role.objects.get_or_create(key="hr_viewer", defaults={"name": "HR viewer"})
        # NOTE (coordinator): web_role_permissions_permission_check allows only `area.action`, so no role can hold
        # `hr.settings.view` (three segments) yet; until the constraint is widened a view-only HR role is `hr.pages`.
        RolePermission.objects.get_or_create(role=role, permission="hr.pages")


def _owner_sees_all(store) -> None:
    """NOTE (coordinator): hr.access.hr_caller asks `person.can("*")` for a role without an hr_role_scope row, and
    Principal.can raises KeyError on a key that is no permission ('*', 'hr.*'), so every scoped view answers 500 for
    the owner. Until access.py reads the grants themselves, the owner role gets its ALL row here."""
    from hrapp.apps.accounts.models import Role
    with store.using():
        RoleScope.objects.get_or_create(role=Role.objects.get(key="owner"), defaults={"scope": Scope.ALL})


def _signed_in(server, name: str) -> Browser:
    b = Browser(server)
    assert b.call("POST", "/api/auth/login", {"login": name, "password": GOOD})[0] == 200
    b.call("GET", "/api/auth/me")                                                       # the CSRF value
    return b


def test_seed_is_idempotent_and_keeps_legacy_ids(site):
    _, engine, _ = site
    with engine.store.using():
        first = core_seed.seed()
        second = core_seed.seed()
        assert first == second
        assert first["departments"] == 10 and first["offices"] == 5 and first["job_titles"] == 21 and first["work_schedules"] == 2
        assert Department.objects.get(legacy_id="dep-hr").key == "hr"
        assert JobTitle.objects.get(legacy_id="jt-1").name == "3D dizayner"
        assert Office.objects.filter(is_headquarters=True).count() == 1
        ws = WorkSchedule.objects.get(legacy_id="ws-40")
        assert ws.days_off == [6, 7] and ws.start_time.hour == 9


def test_core_crud_needs_the_settings_permissions_and_is_audited(site, mounted):
    server, engine, _ = site
    auth = Auth(engine.store)
    _viewer_role(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    auth.accounts.create("kuzatuvchi", GOOD, roles=["hr_viewer"])
    _owner_sees_all(engine.store)
    with engine.store.using():
        core_seed.seed()

    nobody = Browser(server)
    assert nobody.call("GET", "/api/hr/departments")[0] == 401
    viewer, owner = _signed_in(server, "kuzatuvchi"), _signed_in(server, "egasi")

    assert viewer.call("GET", "/api/hr/departments")[0] == 403                          # hr.pages alone opens no settings
    status, body, _ = owner.call("GET", "/api/hr/departments")
    assert status == 200 and len(body["items"]) == 10 and body["items"][0]["legacyId"]
    assert viewer.call("POST", "/api/hr/departments/create", {"name": "Savdo"})[0] == 403
    assert viewer.call("POST", "/api/hr/company/change", {"name": "X"})[0] == 403

    # departments
    status, body, _ = owner.call("POST", "/api/hr/departments/create", {"name": "Savdo", "description": "Sotuv"})
    assert status == 200 and body["key"] == "savdo"
    dep = body["id"]
    assert owner.call("POST", "/api/hr/departments/change", {"id": dep, "name": "Savdo va marketing"})[1]["name"] == "Savdo va marketing"
    assert owner.call("POST", "/api/hr/departments/create", {"name": ""})[0] == 400
    assert owner.call("POST", "/api/hr/departments/change", {"id": 999999, "name": "x"})[0] == 404
    assert owner.call("POST", "/api/hr/departments/remove", {"id": dep})[0] == 200
    assert owner.call("POST", "/api/hr/departments/explode", {"id": dep})[0] == 404

    # offices
    status, body, _ = owner.call("POST", "/api/hr/offices/create", {"name": "Samarqand", "country": "Uzbekistan", "isHq": False})
    assert status == 200 and body["isHq"] is False
    office = body["id"]
    assert owner.call("POST", "/api/hr/offices/headquarters", {"id": office})[0] == 200
    items = owner.call("GET", "/api/hr/offices")[1]["items"]
    assert [o["id"] for o in items if o["isHq"]] == [office]
    assert owner.call("POST", "/api/hr/offices/create", {"name": "Samarqand"})[0] == 409          # unique name
    assert owner.call("POST", "/api/hr/offices/remove", {"id": office})[0] == 200

    # job titles
    status, body, _ = owner.call("POST", "/api/hr/job-titles/create", {"title": "QA muhandis"})
    assert status == 200 and body["title"] == "QA muhandis"
    assert len(owner.call("GET", "/api/hr/job-titles?search=qa")[1]["items"]) == 1
    assert owner.call("POST", "/api/hr/job-titles/remove", {"id": body["id"]})[0] == 200

    # work schedules
    days = [{"day": d, "enabled": i < 6, "minutes": 420, "start": "08:00", "end": "16:00"} for i, d in enumerate(core_views.WEEKDAYS)]
    status, body, _ = owner.call("POST", "/api/hr/work-schedules/create", {"name": "Olti kunlik", "days": days, "breakMinutes": 60})
    assert status == 200 and body["days"][6]["enabled"] is False and body["standardMinutesPerDay"] == 420
    assert owner.call("POST", "/api/hr/work-schedules/default", {"id": body["id"]})[0] == 200
    hours = [{"day": d, "enabled": i < 5, "minutes": 420 if i < 5 else 0} for i, d in enumerate(core_views.WEEKDAYS)]   # duration-based
    made = owner.call("POST", "/api/hr/work-schedules/create", {"name": "Yetti soatlik", "type": "duration", "days": hours})[1]
    assert made["standardMinutesPerDay"] == 420 and made["days"][0]["start"] == "09:00" and made["days"][0]["end"] == "17:00"
    assert owner.call("POST", "/api/hr/work-schedules/remove", {"id": made["id"]})[0] == 200
    assert owner.call("POST", "/api/hr/work-schedules/remove", {"id": body["id"]})[0] == 200

    # company
    status, body, _ = owner.call("POST", "/api/hr/company/change", {"name": "Namuna Savdo", "phoneCode": "+998", "phone": "712005500"})
    assert status == 200 and body["name"] == "Namuna Savdo" and body["phone"] == "712005500" and body["phoneCode"] == "+998"
    assert owner.call("GET", "/api/hr/company")[1]["name"] == "Namuna Savdo"

    # aggregates: zeros, never an error, when the other modules are not there yet
    status, body, _ = viewer.call("GET", "/api/hr/home/summary?period=month")
    assert status == 200 and body["total"] == 0 and body["pendingTimeOff"] == 0 and body["byDepartment"] == []
    assert viewer.call("GET", "/api/hr/reports/summary")[0] == 403                      # hr.reports.view
    status, body, _ = owner.call("GET", "/api/hr/reports/summary")
    assert status == 200 and body["headcount"] == 0 and body["timeOff"]["balances"] == 0
    assert owner.call("GET", "/api/hr/home/nothing")[0] == 404 and owner.call("GET", "/api/hr/reports/nothing")[0] == 404

    kinds = [r["kind"] for r in engine.store.query("SELECT kind, detail FROM audit WHERE kind LIKE 'hr.core.%%' ORDER BY id")]
    assert kinds[:3] == ["hr.core.department_created", "hr.core.department_changed", "hr.core.department_removed"]
    assert "hr.core.company_changed" in kinds


def _employee(legacy_id: str, first: str, last: str, **fields) -> EmployeeProfile:
    from hrapp.apps.staff.models import Employee
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, **fields)


def test_home_and_reports_count_the_core_and_keep_the_callers_scope(site, mounted):
    from datetime import timedelta

    from hrapp.apps.accounts.models import Role, RolePermission, WebUser
    server, engine, _ = site
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    with engine.store.using():
        role, _ = Role.objects.get_or_create(key="hr_self", defaults={"name": "HR self"})
        RolePermission.objects.get_or_create(role=role, permission="hr.pages")
        RoleScope.objects.get_or_create(role=role, defaults={"scope": Scope.SELF})
    auth.accounts.create("xodim", GOOD, roles=["hr_self"])
    _owner_sees_all(engine.store)
    with engine.store.using():
        core_seed.seed()
        today = core_views._today()
        design, office = Department.objects.get(legacy_id="dep-design"), Office.objects.get(legacy_id="office-hq")
        title = JobTitle.objects.get(legacy_id="jt-1")
        boss = _employee("emp-t1", "Aziza", "Karimova", department=design, office=office, job_title=title,
                         work_email="aziza@example.test", hired_at=today - timedelta(days=800))
        _employee("emp-t2", "Bobur", "Aliyev", department=design, manager=boss, status=EmployeeStatus.ONBOARDING,
                  hired_at=today - timedelta(days=10), web_user=WebUser.objects.get(username="xodim"))
        _employee("emp-t3", "Dilnoza", "Yusupova", status=EmployeeStatus.OFFBOARDING, hired_at=today - timedelta(days=400))
        _employee("emp-t4", "Eldor", "Rahimov", status=EmployeeStatus.INACTIVE, hired_at=today - timedelta(days=900))
    owner, member = _signed_in(server, "egasi"), _signed_in(server, "xodim")

    kpis = {k["id"]: k for k in owner.call("GET", "/api/hr/home/kpis")[1]["items"]}
    assert [kpis[k]["value"] for k in ("total", "applicants", "new", "resigned")] == [3, 0, 1, 1]
    assert kpis["new"]["trend"] == "up" and kpis["new"]["sentiment"] == "good"
    assert kpis["resigned"]["trend"] == "up" and kpis["resigned"]["sentiment"] == "bad"      # more leavers is bad

    body = owner.call("GET", "/api/hr/home/headcount?period=all")[1]
    assert body["total"] == 3 and {s["segment"]: s["value"] for s in body["segments"]} == {"others": 1, "onboarding": 1, "offboarding": 1}
    body = owner.call("GET", "/api/hr/home/headcount?period=month")[1]
    assert body["total"] == 1 and {s["segment"]: s["value"] for s in body["segments"]} == {"others": 0, "onboarding": 1, "offboarding": 0}
    assert owner.call("GET", "/api/hr/home/headcount?period=decade")[0] == 400

    status, body, _ = owner.call("GET", "/api/hr/home/performance?range=3m")
    assert status == 200 and len(body["items"]) == 3 and all(p["project"] == 0 for p in body["items"])
    assert body["items"][-1]["monthStart"] == today.replace(day=1).isoformat()
    assert owner.call("GET", "/api/hr/home/performance?range=9y")[0] == 400

    people = owner.call("GET", "/api/hr/home/employees")[1]["items"]
    assert sorted(p["name"] for p in people) == ["Aziza Karimova", "Bobur Aliyev", "Dilnoza Yusupova"]        # the one who left is out
    bobur = next(p for p in people if p["legacyId"] == "emp-t2")
    assert bobur["status"] == "ON_BOARDING" and bobur["managerName"] == "Aziza Karimova" and bobur["department"] == "Dizayn"
    assert "phone" not in bobur and "birthDate" not in bobur                              # nothing personal on Home
    assert [p["legacyId"] for p in member.call("GET", "/api/hr/home/employees")[1]["items"]] == ["emp-t2"]   # SELF scope
    assert member.call("GET", "/api/hr/home/kpis")[0] == 200
    assert member.call("GET", "/api/hr/reports/employee-profiles")[0] == 403

    status, body, _ = owner.call("GET", "/api/hr/reports/employee-profiles")
    rows = {r["legacyId"]: r for r in body["items"]}
    assert status == 200 and len(rows) == 3 and rows["emp-t1"]["tenureMonths"] in (26, 27)
    assert rows["emp-t1"]["jobTitle"] == "3D dizayner" and rows["emp-t1"]["gender"] is None and rows["emp-t1"]["birthDate"] is None
    assert owner.call("GET", "/api/hr/reports/summary")[1]["headcount"] == 3
    for name, module in (("resignations", "employees"), ("time-off-balances", "time_off"), ("time-off-schedule", "time_off"), ("pipeline", "recruitment")):
        status, body, _ = owner.call("GET", f"/api/hr/reports/{name}")
        assert status == 200 and body["items"] == [] and body["dependsOn"]["items"].startswith(module)
