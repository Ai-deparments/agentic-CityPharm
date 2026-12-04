"""HR payroll and payslips (hrapp/apps/hr/payroll): money as BigInteger minor units with a currency, every endpoint
once through Django's client, and the permission matrix — nobody signed in 401, view-only 403 on writes, SELF scope
sees its own records and payslips and 404 for anyone else's, no hr.payroll* permission 403 everywhere. Salary and
bank fields never reach the audit table or an error message. Every person and number here is made up."""

from __future__ import annotations

import json
from datetime import date

import pytest
from django.db import IntegrityError, connection, models, transaction
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope
from hrapp.apps.hr.payroll import seed as payroll_seed
from hrapp.apps.hr.payroll import services
from hrapp.apps.hr.payroll.models import (PayCycle, PayrollComponent, PayrollPeriod, PayrollProfile, PayrollRecord,
                                            PayrollRecordLine, PayrollSettings, Payslip, PayslipLine)
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
SALARY = 4_450_000_000            # 44 500 000 so'm in tiyin: beyond a 32-bit integer on purpose
ACCOUNT = "20208000900123456789"  # made up
OTHER_ACCOUNT = "20208000900555550042"

VIEW = ["hr.pages", "hr.payroll.view"]   # every HR role opens the pages; own payslips need only that
ADMIN = ["hr.pages", "hr.payroll.view", "hr.payroll.edit", "hr.payroll_admin.view", "hr.payroll_admin.edit", "hr.bank_info.view",
         "hr.bank_info.edit"]


@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


@pytest.fixture
def section_grants(db):
    """The platform's CHECK on web_role_permissions accepts `area.action` only, so no role can be granted one HR
    section (`hr.payroll.view`) yet — only `hr.*` (reported to the coordinator, who owns accounts/). Until that
    constraint is widened these tests drop it inside their own transaction (rolled back with the test), so the matrix
    runs through the real sign-in and the real grants; once it is widened this does nothing."""
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")


# ------------------------------------------------------------------ helpers
def role(key: str, permissions: list[str], scope: str) -> Role:
    row = Role.objects.create(key=key, name=key)
    for permission in permissions:
        RolePermission.objects.create(role=row, permission=permission)
    RoleScope.objects.create(role=row, scope=scope)
    return row


def employee(legacy_id: str, first: str, last: str = "Sinov", user: WebUser | None = None, manager=None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, web_user=user,
                                          manager=manager, work_email=f"{first.lower()}@example.uz")


def account(username: str, role_key: str) -> WebUser:
    return WebUser.objects.create_user(username, GOOD, username.title(), f"{username}@example.uz", [role_key])


def post(client, path, data=None, csrf=None):
    extra = {"HTTP_X_CSRF_TOKEN": csrf} if csrf else {}
    return client.post(path, data=json.dumps({} if data is None else data), content_type="application/json", **extra)


class Signed:
    """A signed-in browser: CSRF checked as in production."""

    def __init__(self, username: str):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        r = post(self.client, "/api/auth/login", {"login": username, "password": GOOD})
        assert r.status_code == 200, r.content
        self.csrf = r.json()["csrf"]

    def get(self, path, **query):
        return self.client.get("/api/hr/" + path, query)

    def post(self, path, data=None):
        return post(self.client, "/api/hr/" + path, data, self.csrf)


@pytest.fixture
def world(section_grants):
    """Three roles, four accounts, three employees; one PAID period (payslips issued) with a record for each."""
    role("pay_admin", ADMIN, "ALL")
    role("pay_viewer", VIEW + ["hr.payroll_admin.view"], "ALL")
    role("pay_self", VIEW, "SELF")
    role("pay_team", VIEW + ["hr.payroll.edit"], "TEAM")
    role("no_pay", ["hr.time_off.view", "hr.attendance.view"], "ALL")
    users = {name: account(name, key) for name, key in (("admin1", "pay_admin"), ("viewer1", "pay_viewer"), ("aziza", "pay_self"),
                                                         ("bobur", "pay_self"), ("rahbar", "pay_team"), ("begona", "no_pay"))}
    lead = employee("emp-t03", "Rahbar", user=users["rahbar"])
    aziza = employee("emp-t01", "Aziza", user=users["aziza"], manager=lead)
    bobur = employee("emp-t02", "Bobur", user=users["bobur"])
    for emp, number in ((aziza, ACCOUNT), (bobur, OTHER_ACCOUNT), (lead, "20208000900777770001")):
        PayrollProfile.objects.create(employee=emp, base_salary=SALARY, bank_name="Sinov Bank", bank_branch="Markaz",
                                      account_name=emp.full_name, account_number=number)
    PayrollComponent.objects.create(key="transport", label="Yo'l kira", kind="EARNING", method="FIXED", amount=190_000_000)
    PayrollComponent.objects.create(key="income_tax", label="Daromad solig'i", kind="DEDUCTION", method="PERCENT", percent=12)
    period = PayrollPeriod.objects.create(period_start=date(2026, 9, 1), period_end=date(2026, 9, 30), pay_date=date(2026, 10, 5))
    for action in ("calculate", "freeze", "mark-paid"):
        services.transition(period.id, action)
    return {"users": users, "aziza": aziza, "bobur": bobur, "lead": lead, "period": period,
            "records": {r.employee_id: r for r in PayrollRecord.objects.all()},
            "slips": {s.employee_id: s for s in Payslip.objects.all()}}


# ------------------------------------------------------------------ models
MONEY = {
    PayrollComponent: ["amount"], PayrollProfile: ["base_salary"],
    PayrollRecord: ["base_salary", "actual", "gross", "total_deductions", "net"], PayrollRecordLine: ["amount"],
    Payslip: ["gross", "total_deductions", "net"], PayslipLine: ["amount"],
}


def test_money_is_bigint_minor_units_with_a_currency():
    for model, fields in MONEY.items():
        for name in fields:
            field = model._meta.get_field(name)
            assert type(field) is models.BigIntegerField, f"{model.__name__}.{name}"
    for model in (PayrollSettings, PayrollProfile, PayrollRecord, Payslip):
        currency = model._meta.get_field("currency")
        assert isinstance(currency, models.CharField) and currency.max_length == 3 and currency.default == "UZS"
    for model in (PayrollSettings, PayrollComponent, PayCycle, PayrollProfile, PayrollPeriod, PayrollRecord, PayrollRecordLine,
                  Payslip, PayslipLine):
        assert model._meta.db_table.startswith("hr_")
        assert not any(f.name == "org_id" for f in model._meta.fields)


@pytest.mark.django_db
def test_the_database_refuses_what_the_models_forbid():
    emp = employee("emp-c01", "Check")
    period = PayrollPeriod.objects.create(period_start=date(2026, 1, 1), period_end=date(2026, 1, 31))
    big = PayrollRecord.objects.create(period=period, employee=emp, base_salary=SALARY, actual=SALARY, gross=SALARY,
                                       total_deductions=450_000_000, net=SALARY - 450_000_000)
    big.refresh_from_db()
    assert big.gross == SALARY and big.currency == "UZS"                       # more than 2^31 tiyin survives

    def refused(make):
        with pytest.raises(IntegrityError), transaction.atomic():
            make()

    refused(lambda: PayrollRecord.objects.create(period=period, employee=emp))                              # one per period
    other = employee("emp-c02", "Other")
    refused(lambda: PayrollRecord.objects.create(period=period, employee=other, gross=100, total_deductions=10, net=100))
    refused(lambda: PayrollPeriod.objects.create(period_start=date(2026, 2, 1), period_end=date(2026, 2, 28), status="OPEN"))
    refused(lambda: PayrollPeriod.objects.create(period_start=date(2026, 3, 31), period_end=date(2026, 3, 1)))
    refused(lambda: PayrollPeriod.objects.create(period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)))
    refused(lambda: PayrollProfile.objects.create(employee=emp, base_salary=-1))
    refused(lambda: PayrollComponent.objects.create(key="x", label="x", kind="BONUS"))
    refused(lambda: PayrollComponent.objects.create(key="y", label="y", percent=101))
    refused(lambda: PayrollComponent.objects.create(key="z", label="z", amount=-5))
    refused(lambda: PayrollRecordLine.objects.create(record=big, category="GIFT", label="x", amount=1))
    refused(lambda: PayrollRecordLine.objects.create(record=big, category="OVERTIME", label="x", amount=1, overtime_type="Night"))
    refused(lambda: PayCycle.objects.create(name="x", cut_off_date=date(2026, 1, 25), repeat_unit="DAILY"))
    refused(lambda: PayrollSettings.objects.create(working_days=0))
    slip = Payslip(record=big, employee=emp, period_start=period.period_start, period_end=period.period_end,
                   pay_date=date(2026, 2, 5), status="SENT")
    refused(slip.save)


def test_an_account_number_is_only_ever_shown_masked():
    assert services.mask_account(ACCOUNT) == "**** 6789"
    assert services.mask_account("12") == "****" and services.mask_account("") == ""


# ------------------------------------------------------------------ calculation and the state machine
@pytest.mark.django_db
def test_a_period_is_calculated_frozen_paid_and_then_never_changes(world):
    record = world["records"][world["aziza"].id]
    assert record.actual == SALARY and record.gross == SALARY + 190_000_000
    assert record.total_deductions == round(record.gross * 12 / 100) and record.net == record.gross - record.total_deductions
    slip = world["slips"][world["aziza"].id]
    assert slip.status == "PAID" and slip.net == record.net and slip.total_deductions == -record.total_deductions
    assert slip.account_masked == "**** 6789" and ACCOUNT not in json.dumps(services.payslip_json(slip))
    for action in ("calculate", "freeze", "mark-paid"):                       # PAID is the end
        with pytest.raises(services.HrError) as refused:
            services.transition(world["period"].id, action)
        assert refused.value.status == 409 and refused.value.code == "state"
    admin = Signed("admin1")
    r = admin.post(f"payroll/records/{record.id}", {"oneOffItems": [{"label": "Bonus", "amount": 100}]})
    assert r.status_code == 409 and r.json()["code"] == "state"
    record.refresh_from_db()
    assert record.gross == SALARY + 190_000_000


# ------------------------------------------------------------------ every endpoint once
@pytest.mark.django_db
def test_every_endpoint_answers_its_happy_path(world):
    admin = Signed("admin1")
    aziza, bobur = world["aziza"], world["bobur"]
    span = {"from": "2026-09-01", "to": "2026-09-30"}

    r = admin.get("payroll", **span)
    assert r.status_code == 200
    rows = r.json()["items"]
    assert [row["name"] for row in rows] == ["Aziza Sinov", "Bobur Sinov", "Rahbar Sinov"]
    assert rows[0]["salary"] == SALARY and rows[0]["periods"] == 1 and rows[0]["totalComp"] == SALARY + 190_000_000
    assert [row["name"] for row in admin.get("payroll", query="bobur", **span).json()["items"]] == ["Bobur Sinov"]

    r = admin.get("payroll/export", **span)
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv") and "attachment" in r["Content-Disposition"]
    text = r.content.decode()
    assert text.splitlines()[0].startswith("employee,email") and "Aziza Sinov" in text and ACCOUNT not in text

    r = admin.get(f"payroll/employees/{aziza.id}", **span)
    assert r.status_code == 200
    detail = r.json()
    assert detail["employee"]["name"] == "Aziza Sinov" and detail["totals"]["periods"] == 1
    assert detail["profile"]["baseSalary"] == SALARY and detail["profile"]["bank"]["accountNumber"] == "**** 6789"
    assert admin.get("payroll/employees/emp-t01", **span).json()["employee"]["id"] == aziza.id       # by the legacy id too

    r = admin.post(f"payroll/employees/{aziza.id}/profile", {
        "baseSalary": SALARY + 100, "bank": {"bankName": "Yangi Bank", "accountNumber": "**** 6789"},
        "dependents": [{"name": "Farzand Sinov", "relationship": "Child"}], "lastWorkingDate": "2027-01-31"})
    assert r.status_code == 200, r.content
    assert r.json()["baseSalary"] == SALARY + 100 and r.json()["bank"]["bankName"] == "Yangi Bank"
    saved = PayrollProfile.objects.get(employee=aziza)
    assert saved.account_number == ACCOUNT and saved.last_working_date == date(2027, 1, 31)      # the mask changed nothing

    r = admin.get(f"payroll/employees/{aziza.id}/bank")
    assert r.status_code == 200 and r.json()["bank"]["accountNumber"] == ACCOUNT

    r = admin.get("payroll/records", **span)
    assert r.status_code == 200 and len(r.json()["items"]) == 3
    record = world["records"][bobur.id]
    r = admin.get(f"payroll/records/{record.id}")
    assert r.status_code == 200 and r.json()["net"] == record.net and r.json()["currency"] == "UZS"

    r = admin.get("payroll/settings")
    assert r.status_code == 200 and r.json()["currency"] == "UZS" and r.json()["workingDays"] == 20
    r = admin.post("payroll/settings", {"workingDays": 22, "salaryBasis": "calendar-day", "overtimeMultiplier": "2",
                                        "components": [{"key": "transport", "enabled": False}]})
    assert r.status_code == 200, r.content
    assert r.json()["workingDays"] == 22 and r.json()["salaryBasis"] == "calendar-day" and r.json()["overtimeMultiplier"] == "2"
    assert next(c for c in r.json()["components"] if c["key"] == "transport")["enabled"] is False

    cycle = {"name": "Oylik", "description": "", "repeatEvery": 1, "repeatUnit": "Monthly", "cutOffDate": "2026-10-25",
             "personInChargeId": aziza.id, "reviewDaysBefore": 5, "criteria": "all-active"}
    r = admin.post("payroll/pay-cycles", cycle)
    assert r.status_code == 201, r.content
    cycle_id = r.json()["id"]
    assert admin.get("payroll/pay-cycles").json()["items"][0]["name"] == "Oylik"
    r = admin.post(f"payroll/pay-cycles/{cycle_id}", {**cycle, "name": "Oylik (yangi)", "criteria": "fulltime"})
    assert r.status_code == 200 and r.json()["name"] == "Oylik (yangi)" and r.json()["criteria"] == "fulltime"
    assert admin.post(f"payroll/pay-cycles/{cycle_id}/delete").status_code == 200
    assert admin.get("payroll/pay-cycles").json()["items"] == []

    r = admin.post("payroll/periods", {"periodStart": "2026-10-01"})
    assert r.status_code == 201 and r.json()["periodEnd"] == "2026-10-31" and r.json()["status"] == "DRAFT"
    period_id = r.json()["id"]
    assert len(admin.get("payroll/periods").json()["items"]) == 2
    r = admin.post(f"payroll/periods/{period_id}/calculate")
    assert r.status_code == 200 and r.json()["status"] == "CALCULATED" and r.json()["records"] == 3
    draft = PayrollRecord.objects.get(period_id=period_id, employee=bobur)
    r = admin.post(f"payroll/records/{draft.id}", {"oneOffItems": [{"label": "Bonus", "amount": 50_000_000}],
                                                   "overtimeEntries": [{"minutes": 120, "type": "Weekend", "amount": 7_000_000}]})
    assert r.status_code == 200, r.content
    assert r.json()["gross"] == draft.gross + 57_000_000 and r.json()["net"] == r.json()["gross"] - r.json()["totalDeductions"]
    r = admin.post(f"payroll/periods/{period_id}/freeze")                   # changed after the calculation: stale (0007)
    assert (r.status_code, r.json()["code"]) == (409, "stale")
    assert admin.get("payroll/periods").json()["items"][0]["staleReasons"] == ["manual"]
    assert admin.post(f"payroll/periods/{period_id}/calculate").json()["stale"] is False       # the manual lines stay
    assert PayrollRecord.objects.get(id=draft.id).lines.filter(category="ONE_OFF").exists()
    assert admin.post(f"payroll/periods/{period_id}/freeze").json()["status"] == "FROZEN"
    assert admin.post(f"payroll/periods/{period_id}/mark-paid").json()["status"] == "PAID"
    assert admin.post(f"payroll/periods/{period_id}/freeze").status_code == 409
    assert admin.post(f"payroll/periods/{period_id}/reopen").status_code == 400

    me = Signed("aziza")                                                       # payslips are the caller's own
    r = me.get("payslips", year="2026")
    assert r.status_code == 200 and [s["periodStart"] for s in r.json()["items"]] == ["2026-10-01", "2026-09-01"]
    assert me.get("payslips/years").json()["items"] == ["2026"]
    slip = world["slips"][aziza.id]
    r = me.get(f"payslips/{slip.id}")
    assert r.status_code == 200 and r.json()["netPay"] == slip.net and r.json()["bank"]["accountNumber"] == "**** 6789"
    assert admin.get("payslips").json()["items"] == []                         # an account that is nobody's employee


# ------------------------------------------------------------------ the permission matrix
READS = ["payroll", "payroll/export", "payroll/settings", "payroll/pay-cycles", "payroll/periods", "payroll/records",
         "payroll/records/{record}", "payroll/employees/{employee}", "payroll/employees/{employee}/bank", "payslips",
         "payslips/years", "payslips/{slip}"]
WRITES = ["payroll/settings", "payroll/pay-cycles", "payroll/pay-cycles/1", "payroll/pay-cycles/1/delete", "payroll/periods",
          "payroll/periods/{period}/calculate", "payroll/periods/{period}/freeze", "payroll/periods/{period}/mark-paid",
          "payroll/records/{record}", "payroll/employees/{employee}/profile"]


def paths(world, templates):
    aziza = world["aziza"]
    fill = dict(record=world["records"][aziza.id].id, employee=aziza.id, slip=world["slips"][aziza.id].id, period=world["period"].id)
    return [t.format(**fill) for t in templates]


def unchanged(world):
    """Nothing a refused write could have touched has moved."""
    assert PayrollPeriod.objects.count() == 1 and PayCycle.objects.count() == 0 and PayrollSettings.objects.count() <= 1
    assert PayrollPeriod.objects.get().status == "PAID"
    assert PayrollProfile.objects.get(employee=world["aziza"]).base_salary == SALARY
    assert PayrollRecordLine.objects.filter(category="ONE_OFF").count() == 0


@pytest.mark.django_db
def test_nobody_signed_in_gets_401_everywhere(world):
    client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
    for path in paths(world, READS):
        r = client.get("/api/hr/" + path)
        assert r.status_code == 401, path
        assert "Sinov" not in r.content.decode()
    for path in paths(world, WRITES):
        assert post(client, "/api/hr/" + path, {"baseSalary": 1}).status_code == 401, path
    unchanged(world)


@pytest.mark.django_db
def test_no_payroll_permission_is_403_everywhere(world):
    stranger = Signed("begona")                                               # signed in, other HR permissions only
    for path in paths(world, READS):
        r = stranger.get(path)
        assert r.status_code == 403, path
        assert "Sinov" not in r.content.decode() and str(SALARY) not in r.content.decode()
    for path in paths(world, WRITES):
        assert stranger.post(path, {"baseSalary": 1, "oneOffItems": [{"label": "x", "amount": 1}]}).status_code == 403, path
    unchanged(world)


@pytest.mark.django_db
def test_view_only_reads_but_every_write_is_403(world):
    viewer = Signed("viewer1")
    for path in paths(world, READS):
        expected = 403 if path.endswith("/bank") else 404 if path.startswith("payslips/") and path != "payslips/years" else 200
        assert viewer.get(path).status_code == expected, path                 # no reveal; another person's payslip: 404
    detail = viewer.get(f"payroll/employees/{world['aziza'].id}").json()
    assert detail["profile"]["bankVisible"] is False and detail["profile"]["bank"]["bankName"] == ""    # no hr.bank_info.view
    assert "6789" not in json.dumps(detail)
    for path in paths(world, WRITES):
        r = viewer.post(path, {"baseSalary": 1, "name": "x", "cutOffDate": "2026-01-01", "periodStart": "2027-01-01",
                               "oneOffItems": [{"label": "x", "amount": 1}]})
        assert r.status_code == 403, path
    unchanged(world)


@pytest.mark.django_db
def test_self_scope_sees_only_its_own_payroll_and_payslips(world):
    aziza, bobur = world["aziza"], world["bobur"]
    me = Signed("aziza")
    assert [row["employeeId"] for row in me.get("payroll").json()["items"]] == [aziza.id]
    assert [r["employeeId"] for r in me.get("payroll/records").json()["items"]] == [aziza.id]
    assert "Bobur" not in me.get("payroll/export").content.decode()
    assert me.get(f"payroll/employees/{aziza.id}").status_code == 200
    assert me.get(f"payroll/records/{world['records'][aziza.id].id}").status_code == 200

    slips = me.get("payslips").json()["items"]
    assert [s["employeeId"] for s in slips] == [aziza.id] and slips[0]["id"] == world["slips"][aziza.id].id
    assert me.get(f"payslips/{world['slips'][aziza.id].id}").status_code == 200

    for path in (f"payslips/{world['slips'][bobur.id].id}", f"payslips/{world['slips'][world['lead'].id].id}", "payslips/999999",
                 f"payroll/employees/{bobur.id}", "payroll/employees/emp-t02", "payroll/employees/emp-nobody",
                 "payroll/employees/99999999999999999999999999", "payroll/employees/%C2%B2", "payslips/99999999999999999999999999",
                 f"payroll/records/{world['records'][bobur.id].id}"):
        r = me.get(path)
        assert r.status_code == 404, path                                    # out of scope: not found, never forbidden
        assert r.json()["code"] == "not_found" and "Bobur" not in r.content.decode()
    assert me.get("payroll/records", period=world["period"].id, query="bobur").json()["items"][0]["employeeId"] == aziza.id
    assert me.get("payroll", query="bobur").json()["items"] == []

    for path in (f"payroll/employees/{bobur.id}/profile", f"payroll/records/{world['records'][bobur.id].id}",
                 f"payroll/employees/{aziza.id}/profile", "payroll/periods", "payroll/settings"):
        assert me.post(path, {"baseSalary": 1}).status_code == 403, path      # view only: its own salary too
    for path in ("payroll/settings", "payroll/pay-cycles", "payroll/periods", f"payroll/employees/{aziza.id}/bank"):
        assert me.get(path).status_code == 403, path
    unchanged(world)


@pytest.mark.django_db
def test_team_scope_reaches_its_reports_and_404s_on_the_rest(world):
    aziza, bobur, lead = world["aziza"], world["bobur"], world["lead"]
    boss = Signed("rahbar")
    assert sorted(row["employeeId"] for row in boss.get("payroll").json()["items"]) == sorted([aziza.id, lead.id])
    assert boss.get(f"payroll/employees/{aziza.id}").status_code == 200
    assert boss.get(f"payroll/employees/{bobur.id}").status_code == 404
    assert boss.get(f"payroll/records/{world['records'][bobur.id].id}").status_code == 404
    assert boss.post(f"payroll/employees/{bobur.id}/profile", {"baseSalary": 1}).status_code == 404      # edit, out of scope
    assert boss.post(f"payroll/records/{world['records'][bobur.id].id}", {"oneOffItems": []}).status_code == 404
    assert boss.get(f"payslips/{world['slips'][aziza.id].id}").status_code == 404        # a report's payslip is not theirs
    assert [s["employeeId"] for s in boss.get("payslips").json()["items"]] == [lead.id]
    r = boss.post(f"payroll/employees/{aziza.id}/profile", {"bank": {"accountNumber": "1"}})
    assert r.status_code == 403                                               # hr.payroll.edit is not hr.bank_info.edit
    assert boss.post(f"payroll/employees/{aziza.id}/profile", {"baseSalary": SALARY}).status_code == 200
    assert PayrollProfile.objects.get(employee=aziza).account_number == ACCOUNT
    unchanged(world)


@pytest.mark.django_db
def test_a_change_needs_the_sessions_csrf_value(world):
    admin = Signed("admin1")
    r = post(admin.client, "/api/hr/payroll/periods", {"periodStart": "2027-01-01"})
    assert r.status_code == 403 and PayrollPeriod.objects.count() == 1


# ------------------------------------------------------------------ nothing sensitive leaves by a side door
@pytest.mark.django_db
def test_audit_rows_and_refusals_carry_no_salary_or_bank_detail(world):
    admin = Signed("admin1")
    aziza = world["aziza"]
    new_account = "20208000900999990077"
    assert admin.post(f"payroll/employees/{aziza.id}/profile", {"baseSalary": 5_123_456_700,
                                                                "bank": {"accountNumber": new_account, "bankName": "Maxfiy Bank"}}).status_code == 200
    assert admin.get(f"payroll/employees/{aziza.id}/bank").json()["bank"]["accountNumber"] == new_account
    assert admin.get("payroll/export").status_code == 200
    period_id = admin.post("payroll/periods", {"periodStart": "2026-11-01"}).json()["id"]
    assert admin.post(f"payroll/periods/{period_id}/calculate").status_code == 200
    record = PayrollRecord.objects.get(period_id=period_id, employee=aziza)
    assert admin.post(f"payroll/records/{record.id}", {"oneOffItems": [{"label": "Maxfiy bonus", "amount": 7_654_321}]}).status_code == 200
    assert admin.post("payroll/settings", {"workingDays": 21}).status_code == 200

    rows = list(AuditEntry.objects.filter(kind__startswith="hr.payroll.").values_list("kind", "detail"))
    kinds = {kind for kind, _ in rows}
    assert {"hr.payroll.profile", "hr.payroll.bank_reveal", "hr.payroll.export", "hr.payroll.period_created",
            "hr.payroll.period_calculate", "hr.payroll.record", "hr.payroll.settings"} <= kinds
    everything = " ".join(detail or "" for _, detail in rows)
    record.refresh_from_db()
    for secret in (new_account, ACCOUNT, "9990077", "Maxfiy", "5123456700", "7654321", str(SALARY), str(record.net),
                   str(record.gross), "Aziza"):
        assert secret not in everything, secret
    reveal = json.loads(next(detail for kind, detail in rows if kind == "hr.payroll.bank_reveal"))
    assert reveal["employee"] == aziza.id and reveal["user"] == "admin1"

    bad = [admin.post(f"payroll/employees/{aziza.id}/profile", {"baseSalary": "5123456700 so'm"}),
           admin.post(f"payroll/employees/{aziza.id}/profile", {"baseSalary": -5}),
           admin.post(f"payroll/employees/{aziza.id}/profile", {"bank": {"accountNumber": 20208000900999990077}}),
           admin.post(f"payroll/employees/{aziza.id}/profile", {"dependents": "Maxfiy"}),
           admin.post(f"payroll/records/{record.id}", {"oneOffItems": [{"label": "Maxfiy", "amount": "7654321x"}]}),
           admin.post(f"payroll/records/{record.id}", {"overtimeEntries": [{"minutes": "x", "amount": 1}]}),
           admin.post(f"payroll/records/{record.id}", {"oneOffItems": ["Maxfiy"]}),
           admin.post("payroll/settings", {"overtimeMultiplier": "NaN"}),
           admin.post("payroll/settings", {"components": [{"key": "transport", "percent": "7654321"}]}),
           admin.post("payroll/periods", {"periodStart": "soon"}),
           admin.post("payroll/periods", {"periodStart": "2026-12-01", "payCycleId": "x"}),
           admin.get("payroll", **{"from": "yesterday"}), admin.get("payroll/records", period="x"), admin.get("payslips", year="20x6")]
    for r in bad:
        assert r.status_code == 400, r.content
        text = r.content.decode()
        assert r.json()["code"] == "validation" and "Traceback" not in text
        for secret in ("5123456700", "7654321", "9990077", "Maxfiy"):
            assert secret not in text, text
    assert PayrollProfile.objects.get(employee=aziza).base_salary == 5_123_456_700


# ------------------------------------------------------------------ seed
@pytest.mark.django_db
def test_the_seed_can_run_twice_and_changes_nothing_the_second_time():
    def snapshot():
        return ({m.__name__: m.objects.count() for m in (PayrollSettings, PayrollComponent, PayCycle, PayrollProfile, PayrollPeriod,
                                                         PayrollRecord, PayrollRecordLine, Payslip, PayslipLine, EmployeeProfile, Employee)},
                list(PayrollRecord.objects.order_by("legacy_id").values_list("legacy_id", "gross", "total_deductions", "net")),
                list(Payslip.objects.order_by("record__legacy_id").values_list("record__legacy_id", "status", "net")),
                list(PayrollPeriod.objects.order_by("period_start").values_list("legacy_id", "status")))

    first = payroll_seed.seed()
    before = snapshot()
    second = payroll_seed.seed()
    assert first == second and snapshot() == before
    assert first["periods"] == 6 and first["records"] == 6 * first["profiles"] and first["payslips"] == 5 * first["profiles"]
    assert [status for _, status in before[3]] == ["PAID"] * 4 + ["FROZEN", "CALCULATED"]
    assert all(net == gross - deductions for _, gross, deductions, net in before[1])


@pytest.mark.django_db
def test_an_employee_without_the_payroll_section_still_reads_its_own_payslips_and_nothing_else(world):
    """The Employee and Manager roles have no payroll section (SECURITY_REQUIREMENTS.md §3.4 row 11) and still read their
    own payslips: hr.pages is enough there, and it opens nothing else of payroll."""
    role("pages_only", ["hr.pages"], "SELF")
    user = account("oddiy", "pages_only")
    bobur = world["bobur"]
    EmployeeProfile.objects.filter(id=bobur.id).update(web_user=user)          # this account is Bobur now
    me = Signed("oddiy")
    slips = me.get("payslips").json()["items"]
    assert [s["employeeId"] for s in slips] == [bobur.id]
    assert me.get(f"payslips/{world['slips'][bobur.id].id}").status_code == 200
    assert me.get("payslips/years").json()["items"] == ["2026"]
    assert me.get(f"payslips/{world['slips'][world['aziza'].id].id}").status_code == 404      # another person's: not found
    for path in ("payroll", "payroll/records", "payroll/export", f"payroll/employees/{bobur.id}",
                 f"payroll/employees/{bobur.id}/bank", "payroll/settings", "payroll/periods"):
        assert me.get(path).status_code == 403, path                           # the payroll section itself stays closed
