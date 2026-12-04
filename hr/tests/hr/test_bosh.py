"""/api/hr/bosh (hrapp/apps/hr/bosh.py): the Home page as an HR lead's desk. Without hr.pages — 403; without a payroll
right there is no money in the answer at all; the month's money is the payroll sheet's own total; «today» lists only
what needs a person and only with its section's right; an empty company gets «Boshlash» steps, no fake percents.
"""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))                  # tests/hr for test_core's helpers
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))           # tests/ for the shared fixtures
from test_auth import GOOD, Browser, site  # noqa: E402,F401 (a fixture)
from test_core import _employee, _owner_sees_all, _signed_in  # noqa: E402

from hrapp.apps.accounts.services import Auth  # noqa: E402
from hrapp.apps.hr import bosh as bosh_module  # noqa: E402
from hrapp.apps.hr import core_views  # noqa: E402
from hrapp.apps.hr.core import seed as core_seed  # noqa: E402
from hrapp.apps.hr.core.models import Department, EmployeeStatus, RoleScope, Scope  # noqa: E402

MONEY_WORDS = ("qolga", "karta", "naqd", "oklad", "advances", "fines")


def _role(key: str, permissions, scope=Scope.ALL):
    from hrapp.apps.accounts.models import Role, RolePermission
    role, _ = Role.objects.get_or_create(key=key, defaults={"name": key})
    for p in permissions:
        RolePermission.objects.get_or_create(role=role, permission=p)
    RoleScope.objects.get_or_create(role=role, defaults={"scope": scope})
    return role


def _accounts(engine):
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    with engine.store.using():
        _role("hr_xodim", ["hr.pages"], Scope.SELF)
        _role("hr_davomat", ["hr.pages", "hr.attendance.view", "hr.attendance.edit", "hr.time_off.view",
                             "hr.recruitment.view", "hr.settings.view"])
        _role("begona", ["hr.news.view"], Scope.SELF)
    auth.accounts.create("xodim", GOOD, roles=["hr_xodim"])
    auth.accounts.create("davomatchi", GOOD, roles=["hr_davomat"])
    auth.accounts.create("begona", GOOD, roles=["begona"])
    _owner_sees_all(engine.store)


def _company(engine):
    """A small company: three on the staff (one late today, one on probation ending, one with a birthday tomorrow),
    one who left, a pending leave request, a new candidate."""
    from hrapp.apps.hr.attendance.models import AttendanceRecord, RecordKind
    from hrapp.apps.hr.employees.models import PersonalInfo
    from hrapp.apps.hr.recruitment.models import Candidate, Job, RecruitmentStage, StageKind
    from hrapp.apps.hr.time_off.models import LeaveRequest, LeaveType
    from hrapp.apps.hr.payroll.models import PayrollProfile

    with engine.store.using():
        core_seed.seed()
        today = core_views._today()
        design = Department.objects.get(legacy_id="dep-design")
        aziza = _employee("emp-b1", "Aziza", "Karimova", department=design, hired_at=today - timedelta(days=800))
        bobur = _employee("emp-b2", "Bobur", "Aliyev", department=design, status=EmployeeStatus.PROBATION,
                          hired_at=bosh_module._add_months(today, -3) + timedelta(days=5))
        dilshod = _employee("emp-b3", "Dilshod", "Nazarov", hired_at=today.replace(day=1))
        _employee("emp-b4", "Eldor", "Rahimov", status=EmployeeStatus.INACTIVE, hired_at=today - timedelta(days=900))
        for p, salary in ((aziza, 6_000_000), (bobur, 4_000_000), (dilshod, 5_000_000)):
            PayrollProfile.objects.update_or_create(employee=p, defaults={"base_salary": salary * 100})
        AttendanceRecord.objects.create(employee=aziza, work_date=today, kind=RecordKind.LATE)
        tomorrow = today + timedelta(days=1)
        PersonalInfo.objects.update_or_create(profile=dilshod, defaults={"birth_date": tomorrow.replace(year=1995)})
        kind = LeaveType.objects.create(name="Yillik", unit="DAYS")
        LeaveRequest.objects.create(employee=bobur, leave_type=kind, date_from=today + timedelta(days=3),
                                    date_to=today + timedelta(days=4), total_days=2)
        applied = RecruitmentStage.objects.filter(kind=StageKind.APPLIED).first() or \
            RecruitmentStage.objects.create(name="Ariza", kind=StageKind.APPLIED)
        job = Job.objects.create(title="Sotuvchi")
        Candidate.objects.create(job=job, stage=applied, first_name="Gulnora", last_name="Saidova", applied_at=today)
    return today


def test_rights_403_without_pages_and_no_money_without_payroll(site):
    server, engine, _ = site
    _accounts(engine)
    _company(engine)
    assert Browser(server).call("GET", "/api/hr/bosh")[0] == 401
    assert _signed_in(server, "begona").call("GET", "/api/hr/bosh")[0] == 403              # no hr.pages
    assert _signed_in(server, "egasi").call("POST", "/api/hr/bosh", {})[0] in (403, 404, 405)  # read only

    status, body, _ = _signed_in(server, "davomatchi").call("GET", "/api/hr/bosh")
    assert status == 200
    assert body["money"] is None and not body["can"]["payroll"] and not body["can"]["payrollExcel"]
    text = str(body)
    assert all(f"'{w}'" not in text for w in MONEY_WORDS)                                 # not a so'm of payroll
    keys = {row["key"] for row in body["today"]}
    assert {"late", "timeOff", "candidates", "probation"} <= keys
    assert "birthdays" not in keys                                                       # personal: hr.personal_info.view
    assert body["setup"] is None                                                         # cannot do the steps
    assert body["can"]["attendance"] and not body["can"]["addEmployee"] and not body["can"]["addDepartment"]

    status, mine, _ = _signed_in(server, "xodim").call("GET", "/api/hr/bosh")           # SELF, hr.pages only
    assert status == 200 and mine["money"] is None and mine["today"] == []
    assert not any(mine["can"].values())
    assert mine["people"]["total"] == 0                                                  # not linked to a record


def test_owner_sees_the_desk_and_money_is_the_sheets_total(site):
    server, engine, _ = site
    _accounts(engine)
    today = _company(engine)
    owner = _signed_in(server, "egasi")
    status, body, _ = owner.call("GET", "/api/hr/bosh")
    assert status == 200
    assert all(body["can"][k] for k in ("addEmployee", "addDepartment", "openJob", "attendance", "payroll", "payrollExcel"))

    money = body["money"]
    sheet = owner.call("GET", f"/api/hr/payroll/sheet?month={today.strftime('%Y-%m')}")[1]
    assert money["qolga"] == int(sheet["totals"]["qolga"]) and money["count"] == sheet["countAll"] == 3
    assert money["naqd"] == money["qolga"] - money["karta"]
    assert money["status"] == "OPEN" and money["month"] == today.strftime("%Y-%m")
    chart = owner.call("GET", "/api/hr/grafik/ishhaqi")[1]
    assert chart["months"][-1]["total"] == money["qolga"]                                # the same number as the chart
    if money["prev"] is None or money["prev"]["qolga"] == 0:
        assert money["deltaPercent"] is None                                             # nothing to compare with

    rows = {row["key"]: row for row in body["today"]}
    assert [p["name"] for p in rows["late"]["people"]] == ["Aziza Karimova"]
    assert rows["late"]["href"] == "/attendance/employee"
    assert rows["timeOff"]["count"] == 1 and rows["timeOff"]["people"][0]["name"] == "Bobur Aliyev"
    assert rows["probation"]["people"][0]["note"] == bosh_module._add_months(
        bosh_module._add_months(today, -3) + timedelta(days=5), 3).isoformat()
    assert rows["birthdays"]["people"][0]["note"] == (today + timedelta(days=1)).isoformat()
    assert "1995" not in str(rows["birthdays"])                                          # the day, never the year
    assert rows["candidates"]["people"][0] == {"id": None, "name": "Gulnora Saidova", "note": "Sotuvchi"}

    people = body["people"]
    assert people["total"] == 3 and people["onProbation"] == 1
    assert people["joined"] == 1                                                          # Dilshod, this month
    assert sum(d["count"] for d in people["byDepartment"]) == 3 and len(people["months"]) == 6

    steps = {s["key"]: s for s in body["setup"]["steps"]}
    assert steps["employees"]["done"] and steps["departments"]["done"] and steps["payroll"]["done"]


def test_an_empty_company_gets_the_first_steps_and_no_made_up_percent(site, monkeypatch):
    server, engine, _ = site
    for k in ("ODOO_URL", "ODOO_DB", "ODOO_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    _accounts(engine)
    status, body, _ = _signed_in(server, "egasi").call("GET", "/api/hr/bosh")
    assert status == 200
    assert body["today"] == []
    assert body["people"]["total"] == 0 and body["people"]["deltaPercent"] is None
    assert body["money"]["qolga"] == 0 and body["money"]["deltaPercent"] is None and body["money"]["prev"] is None
    setup = body["setup"]
    assert not setup["complete"] and setup["done"] == 0
    assert [s["key"] for s in setup["steps"]] == ["employees", "departments", "offices", "payroll"]
    assert setup["steps"][0]["odoo"] is False             # no Odoo key: the step says «Odoo ulanmagan», not a dead button
    for k, v in (("ODOO_URL", "https://odoo.example"), ("ODOO_DB", "db"), ("ODOO_API_KEY", "k")):
        monkeypatch.setenv(k, v)
    _, again, _ = _signed_in(server, "egasi").call("GET", "/api/hr/bosh")
    assert again["setup"]["steps"][0]["odoo"] is True
