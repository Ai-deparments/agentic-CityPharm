"""Payroll v2 (docs/decisions/018-hr-agents-v2.md, Payroll): the calculation to the last tiyin (a retail seller: 3 % of
own sales, the KPI tier reached, seniority, a bonus, a fine, an advance and a debt), lateness from the attendance module
as an automatic fine, closed months refused in the API, the services, the models and the database, corrections in the
next open month, the archive's Excel, sales imported from a file, the finance MCP (its token, its periods, its audit),
and the payroll agent's tools (never a person's name or money to the model or a group). Every person and number here is
made up."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from zoneinfo import ZoneInfo

import pytest
import yaml
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import Client

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.attendance.models import AttendanceRecord, AttendanceSession
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope, Scope
from hrapp.apps.hr.payroll import agent, calc, finance_mcp, services, v2
from hrapp.apps.hr.payroll.models import (Advance, AdjustmentStatus, PayrollAdjustment, PayrollPeriod, PayrollProfile, PayrollRecord,
                                            PayrollRecordLine, Payslip, PayslipLine, PeriodClosed, SalesFigure)
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

ROOT = Path(__file__).resolve().parents[2]
GOOD = "plov-va-choy-har-kuni"
TOKEN = "fin-" + "k7Qw9xZ2" * 5                      # made up, 44 characters
ALL = HrCaller(None, None, Scope.ALL, True)
TASHKENT = ZoneInfo("Asia/Tashkent")
VIEW = ["hr.pages", "hr.payroll.view"]
ADMIN = VIEW + ["hr.payroll.edit", "hr.payroll_admin.view", "hr.payroll_admin.edit", "hr.job_information.edit"]
SO_M = 100                                           # minor units in one so'm

# the 017 guard (tests/hr/test_hr_agents.py), held for the payroll agent's tools too
FORBIDDEN = ("salary", "base_pay", "bank", "iban", "swift", "account", "card", "passport", "pinfl", "address", "phone",
             "email", "birth", "reason", "note", "comment", "medical", "diagnos", "telegram", "attachment", "payslip")
FORBIDDEN_EXACT = {"employee", "name", "full_name", "first_name", "last_name", "employee_id", "legacy_id", "id", "person",
                   "people_names", "names", "handle", "manager", "assignee"}


def keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from keys(v)


def leaks(value: Any) -> list[str]:
    return sorted({k for k in keys(value) if k.lower() in FORBIDDEN_EXACT or any(f in k.lower() for f in FORBIDDEN)})


@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


@pytest.fixture
def section_grants(db):
    """As in test_payroll.py: the CHECK on web_role_permissions takes `area.action` only, so it is dropped inside the
    test's own transaction to grant one HR section."""
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE web_role_permissions DROP CONSTRAINT IF EXISTS web_role_permissions_permission_check")


# ------------------------------------------------------------------ helpers
def role(key: str, permissions: list[str], scope: str) -> Role:
    row = Role.objects.create(key=key, name=key)
    for permission in permissions:
        RolePermission.objects.create(role=row, permission=permission)
    RoleScope.objects.create(role=row, scope=scope)
    return row


def person(legacy_id: str, first: str, last: str = "Sinov", user: WebUser | None = None, manager=None, hired=None,
           telegram_id: int | None = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active", telegram_id=telegram_id)
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, web_user=user,
                                          manager=manager, work_email=f"{legacy_id}@example.uz", hired_at=hired)


def account(username: str, role_key: str) -> WebUser:
    return WebUser.objects.create_user(username, GOOD, username.title(), f"{username}@example.uz", [role_key])


def month(start: date, status: str = "DRAFT") -> PayrollPeriod:
    return PayrollPeriod.objects.create(period_start=start, period_end=calc.month_end(start), status=status)


def lines_of(record: PayrollRecord) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in record.lines.all():
        out[line.category] = out.get(line.category, 0) + line.amount
    return out


class Signed:
    """A signed-in browser, CSRF checked as in production."""

    def __init__(self, username: str):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        r = self.client.post("/api/auth/login", data=json.dumps({"login": username, "password": GOOD}), content_type="application/json")
        assert r.status_code == 200, r.content
        self.csrf = r.json()["csrf"]

    def get(self, path, **query):
        return self.client.get("/api/hr/" + path, query)

    def post(self, path, data=None):
        return self.client.post("/api/hr/" + path, data=json.dumps({} if data is None else data), content_type="application/json",
                                HTTP_X_CSRF_TOKEN=self.csrf)

    def upload(self, path, content: bytes, name: str, **fields):
        return self.client.post("/api/hr/" + path, data={"file": SimpleUploadedFile(name, content, "text/csv"), **fields},
                                HTTP_X_CSRF_TOKEN=self.csrf)


def retail_rules() -> None:
    """Retail example: 3 % of own sales; ≥ 100M → 4 %, ≥ 200M → 5 %, ≥ 300M → 6 %; 6 months → 500 000, a year → 1 000 000."""
    services.settings_row()
    v2.save_rules({
        "sales": {"enabled": True, "percent": "3", "labelUz": "Sotuvdan foiz", "labelRu": "Процент с продаж"},
        "kpiTiers": [{"minSales": 100_000_000 * SO_M, "percent": "4"}, {"minSales": 200_000_000 * SO_M, "percent": "5"},
                     {"minSales": 300_000_000 * SO_M, "percent": "6"}],
        "seniority": [{"months": 6, "amount": 500_000 * SO_M, "repeat": "MONTHLY", "label": "Staj 6 oy"},
                      {"months": 12, "amount": 1_000_000 * SO_M, "repeat": "MONTHLY", "label": "Staj 1 yil"}]})


# ------------------------------------------------------------------ the calculation, exact
def test_retail_seller_net_is_exact_to_the_tiyin_and_balances_carry_to_the_next_month(db):
    retail_rules()
    malika = person("emp-e01", "Malika", "Savdo", hired=date(2025, 10, 15))          # 13 months by 30.11.2026
    nov = month(date(2026, 11, 1))
    SalesFigure.objects.create(employee=malika, month=date(2026, 11, 1), amount=21_533_333_333)   # 215 333 333,33 so'm
    fine = v2.save_type({"kind": "FINE", "labelUz": "Kassa kamomadi", "labelRu": "Недостача в кассе", "method": "PERCENT", "percent": "1.5"})
    bonus = v2.save_type({"kind": "BONUS", "labelUz": "Oyning sotuvchisi", "labelRu": "Продавец месяца", "method": "FIXED",
                          "amount": 300_000 * SO_M})
    v2.create_adjustment(ALL, {"employeeId": malika.id, "periodId": nov.id, "typeId": fine["id"], "reason": "Kassa 12.11"})
    v2.create_adjustment(ALL, {"employeeId": malika.id, "periodId": nov.id, "typeId": bonus["id"]})
    adv = v2.create_advance(ALL, {"employeeId": malika.id, "kind": "ADVANCE", "principal": 1_000_000 * SO_M, "installment": 400_000 * SO_M,
                                  "startMonth": "2026-11", "issuedOn": "2026-10-20"})
    debt = v2.create_advance(ALL, {"employeeId": malika.id, "kind": "DEBT", "label": "Telefon uchun qarz", "principal": 300_000 * SO_M,
                                   "installment": 500_000 * SO_M, "startMonth": "2026-11", "issuedOn": "2026-09-01"})
    assert debt["installment"] == 300_000 * SO_M                      # an instalment never above what is owed

    services.transition(nov.id, "calculate")
    record = PayrollRecord.objects.get(period=nov, employee=malika)
    # 3 % × 21 533 333 333 = 645 999 999,99 → 646 000 000; 5 % = 1 076 666 666,65 → 1 076 666 667; uplift = the difference
    assert lines_of(record) == {"COMMISSION": 646_000_000, "KPI": 430_666_667, "SENIORITY": 100_000_000, "BONUS": 30_000_000,
                                "FINE": -18_100_000, "DEBT": -30_000_000, "ADVANCE": -40_000_000}
    assert (record.actual, record.gross, record.total_deductions, record.net) == (0, 1_206_666_667, 88_100_000, 1_118_566_667)
    by = {l.category: l for l in record.lines.all()}
    assert "3% × 215 333 333,33 сум" in by["COMMISSION"].reason_ru and "5%" in by["KPI"].reason
    assert "1,5% × 12 066 666,67" in by["FINE"].reason and by["FINE"].label_ru == "Недостача в кассе"
    assert "13 oy" in by["SENIORITY"].reason and by["SENIORITY"].label == "Staj 1 yil"
    assert all(isinstance(l.amount, int) for l in record.lines.all())
    assert Advance.objects.get(id=debt["id"]).status == "CLOSED" and Advance.objects.get(id=adv["id"]).status == "OPEN"
    assert {a.effective_amount for a in PayrollAdjustment.objects.filter(period=nov)} == {-18_100_000, 30_000_000}

    services.transition(nov.id, "freeze")                       # the payslip says the same, line by line
    slip = Payslip.objects.get(record=record)
    assert (slip.gross, slip.total_deductions, slip.net) == (record.gross, -record.total_deductions, record.net)   # a payslip shows it negative
    slip_lines = {l.category: l.amount for l in PayslipLine.objects.filter(payslip=slip)}
    assert slip_lines["KPI"] == 430_666_667 and slip_lines["ADVANCE"] == -40_000_000 and "BASE" not in slip_lines

    # December: no sales, a typed fine of 700 000; the advance takes only what is left (300 000), the rest carries on
    dec = month(date(2026, 12, 1))
    v2.create_adjustment(ALL, {"employeeId": malika.id, "periodId": dec.id, "kind": "FINE", "amount": 700_000 * SO_M, "reason": "Yoʻqolgan tovar"})
    services.transition(dec.id, "calculate")
    record = PayrollRecord.objects.get(period=dec, employee=malika)
    assert lines_of(record) == {"SENIORITY": 100_000_000, "FINE": -70_000_000, "ADVANCE": -30_000_000}
    assert record.net == 0
    left = v2.advance_json(Advance.objects.get(id=adv["id"]))
    assert (left["repaid"], left["balance"]) == (70_000_000, 30_000_000)
    assert {"code": "open_advances_capped", "count": 1} in v2.period_summary(ALL, dec.id)["warnings"]


def test_rounding_is_half_up_on_decimals_and_a_float_percent_is_refused(db):
    assert calc.percent_of(1, "50") == 1 and calc.percent_of(-1, "50") == -1 and calc.percent_of(3, "33.3333") == 1
    assert calc.money("0.5") == 1 and calc.som(-101) == "-1,01" and services.whole_som(-101) == -1 and services.whole_som(150) == 2
    with pytest.raises(HrError):
        v2.save_type({"kind": "FINE", "labelUz": "x", "method": "PERCENT", "percent": 1.5})       # a float: never
    with pytest.raises(HrError):
        v2.save_type({"kind": "FINE", "labelUz": "x", "method": "PERCENT", "percent": "1.00001"})


# ------------------------------------------------------------------ lateness from the attendance module
def late(emp: EmployeeProfile, day: date, at: str | None) -> None:
    record = AttendanceRecord.objects.create(employee=emp, work_date=day, kind="LATE", timezone="Asia/Tashkent")
    if at:
        h, m = map(int, at.split(":"))
        start = datetime(day.year, day.month, day.day, h, m, tzinfo=TASHKENT)
        AttendanceSession.objects.create(employee=emp, record=record, work_date=day, clock_in_at=start,
                                         clock_out_at=start.replace(hour=18, minute=0))


def test_lateness_becomes_an_automatic_fine_by_the_rule_and_a_cancelled_one_stays_cancelled(db):
    services.settings_row()
    v2.save_rules({"lateness": {"enabled": True, "unit": "HOUR", "amount": 20_000 * SO_M, "graceMinutes": 5}})
    sardor = person("emp-l01", "Sardor")
    PayrollProfile.objects.create(employee=sardor, base_salary=5_000_000 * SO_M)
    late(sardor, date(2026, 11, 3), "08:47")           # 47 min → 1 hour
    late(sardor, date(2026, 11, 4), "08:03")           # within the 5 minutes of grace
    late(sardor, date(2026, 11, 5), None)              # marked late by hand: an unknown number of minutes → 1 hour
    late(sardor, date(2026, 11, 6), "10:30")           # 150 min → 3 hours
    AttendanceRecord.objects.create(employee=sardor, work_date=date(2026, 11, 9), kind="ON_TIME")
    nov = month(date(2026, 11, 1))

    services.transition(nov.id, "calculate")
    record = PayrollRecord.objects.get(period=nov, employee=sardor)
    fine = record.lines.get(category="FINE")
    assert fine.amount == -100_000 * SO_M and fine.label == "Kechikish jarimasi" and fine.label_ru == "Штраф за опоздание"
    assert "3 kun kechikkan (jami 197 daqiqa): 5 soat × 20 000 soʻm" in fine.reason
    assert record.net == 5_000_000 * SO_M - 100_000 * SO_M
    event = PayrollAdjustment.objects.get(period=nov, employee=sardor)
    assert (event.source, event.kind, event.effective_amount) == ("ATTENDANCE", "FINE", -100_000 * SO_M)

    v2.save_rules({"lateness": {"unit": "DAY", "amount": 30_000 * SO_M, "monthlyCap": 50_000 * SO_M}})
    services.transition(nov.id, "calculate")                     # recalculated: still one event, per day, capped
    assert PayrollAdjustment.objects.filter(period=nov, employee=sardor).count() == 1
    fine = PayrollRecord.objects.get(period=nov, employee=sardor).lines.get(category="FINE")
    assert fine.amount == -50_000 * SO_M and "oylik chegara 50 000" in fine.reason

    v2.cancel_adjustment(ALL, event.id)                          # HR forgave it: a recalculation does not bring it back
    services.transition(nov.id, "calculate")
    assert not PayrollRecord.objects.get(period=nov, employee=sardor).lines.filter(category="FINE").exists()
    assert PayrollAdjustment.objects.get(id=event.id).status == AdjustmentStatus.CANCELLED


# ------------------------------------------------------------------ a company with a closed month
@pytest.fixture
def world(section_grants):
    role("pay_admin", ADMIN, "ALL")
    role("pay_self", VIEW, "SELF")
    role("pay_team", VIEW + ["hr.payroll.edit"], "TEAM")
    role("no_pay", ["hr.pages", "hr.time_off.view", "hr.attendance.view"], "ALL")
    users = {n: account(n, k) for n, k in (("admin1", "pay_admin"), ("aziza", "pay_self"), ("rahbar", "pay_team"), ("begona", "no_pay"))}
    lead = person("emp-t03", "Rahbar", user=users["rahbar"])
    aziza = person("emp-t01", "Aziza", user=users["aziza"], manager=lead, telegram_id=7001)
    bobur = person("emp-t02", "Bobur")
    odd = person("emp-t04", '=HYPERLINK("http://x")', "Formula")
    hr = person("emp-hr1", "Hamida", "Kadrlar", user=users["admin1"], telegram_id=7002)
    for i, emp in enumerate((lead, aziza, bobur, odd, hr)):
        PayrollProfile.objects.create(employee=emp, base_salary=(4_000_000 + i * 111_111) * SO_M, account_number=f"2020800090000000000{i}")
    services.settings_row()
    sep = month(date(2026, 9, 1))
    sep.pay_date = date(2026, 10, 5)
    sep.save()
    SalesFigure.objects.create(employee=aziza, month=date(2026, 9, 1), amount=1_000 * SO_M)
    adv = v2.create_advance(ALL, {"employeeId": bobur.id, "principal": 900_000 * SO_M, "installment": 300_000 * SO_M, "startMonth": "2026-09"})
    for action in ("calculate", "freeze", "mark-paid"):
        services.transition(sep.id, action)
    sep.refresh_from_db()
    return SimpleNamespace(users=users, lead=lead, aziza=aziza, bobur=bobur, odd=odd, hr=hr, sep=sep, advance=adv,
                           records={r.employee_id: r for r in PayrollRecord.objects.filter(period=sep)})


def test_a_closed_month_is_refused_by_the_api(world):
    admin = Signed("admin1")
    rec = world.records[world.bobur.id]
    r = admin.post("payroll/adjustments", {"employeeId": world.bobur.id, "periodId": world.sep.id, "kind": "FINE", "amount": 100, "reason": "x"})
    assert (r.status_code, r.json()["code"]) == (409, "state")
    assert admin.post(f"payroll/periods/{world.sep.id}/calculate").status_code == 409
    assert admin.post(f"payroll/records/{rec.id}", {"oneOffItems": [{"label": "x", "amount": 100}]}).status_code == 409
    assert admin.post(f"payroll/advances/{world.advance['id']}", {"startMonth": "2026-10"}).status_code == 409
    assert admin.post(f"employees/{world.bobur.legacy_id}/delete").status_code == 409
    assert admin.post("payroll/periods", {"periodStart": "2026-09-15", "periodEnd": "2026-10-14"}).status_code == 409   # paid days twice
    rec.refresh_from_db()
    assert not rec.lines.filter(category="ONE_OFF").exists() and EmployeeProfile.objects.filter(id=world.bobur.id).exists()


def test_a_closed_month_is_refused_by_the_services_the_models_and_the_database(world):
    rec = world.records[world.aziza.id]
    net = rec.net
    with pytest.raises(HrError) as e:
        v2.create_adjustment(ALL, {"employeeId": world.aziza.id, "periodId": world.sep.id, "kind": "BONUS", "amount": 100, "reason": "x"})
    assert e.value.status == 409
    with pytest.raises(HrError):
        calc.calculate_record(world.sep, world.aziza, calc.Rules.load(services.settings_row()))
    with pytest.raises(HrError):
        services.update_record(ALL, rec.id, {"oneOffItems": []})
    with pytest.raises(HrError):
        services.calculate_period(world.sep)
    stale = PayrollPeriod(id=world.sep.id, period_start=world.sep.period_start, period_end=world.sep.period_end, status="DRAFT")
    with pytest.raises(PeriodClosed):                             # an object that still thinks it is open: the model refuses
        calc.calculate_record(stale, world.aziza, calc.Rules.load(services.settings_row()))

    rec.net += 1                                                  # the models: save and delete refused
    with pytest.raises(PeriodClosed):
        rec.save()
    with pytest.raises(PeriodClosed):
        rec.delete()
    with pytest.raises(PeriodClosed):
        PayrollRecordLine(record=rec, category="ONE_OFF", label="x", amount=1).save()
    with pytest.raises(PeriodClosed):
        PayrollAdjustment(employee=world.aziza, period=world.sep, kind="BONUS", amount=1, reason="x").save()

    slip = Payslip.objects.get(record=rec)                        # the database: whatever path skips the models
    for statement in (lambda: PayrollRecord.objects.filter(id=rec.id).update(net=0),
                      lambda: PayrollRecordLine.objects.filter(record__period=world.sep).delete(),      # Bobur's advance line
                      lambda: PayrollRecordLine.objects.bulk_create([PayrollRecordLine(record=rec, category="ONE_OFF", label="x", amount=1)]),
                      lambda: PayslipLine.objects.filter(payslip=slip).update(amount=0),
                      lambda: Payslip.objects.filter(id=slip.id).update(net=0),
                      lambda: Payslip.objects.filter(id=slip.id).delete(),
                      lambda: PayrollPeriod.objects.filter(id=world.sep.id).update(status="DRAFT"),
                      lambda: PayrollPeriod.objects.filter(id=world.sep.id).update(period_end=date(2026, 9, 29)),
                      lambda: PayrollPeriod.objects.filter(id=world.sep.id).delete(),
                      lambda: SalesFigure.objects.filter(employee=world.aziza, month=date(2026, 9, 1)).update(amount=0),
                      lambda: SalesFigure.objects.create(employee=world.bobur, month=date(2026, 9, 1), amount=5)):
        with pytest.raises(IntegrityError), transaction.atomic():
            statement()
    with transaction.atomic():                                    # what a paid payslip may still change: its status
        Payslip.objects.filter(id=slip.id).update(status="PAID")
    assert PayrollRecord.objects.get(id=rec.id).net == net


def test_a_correction_of_a_closed_month_goes_into_the_next_open_one(world):
    admin = Signed("admin1")
    body = {"employeeId": world.aziza.id, "correctsPeriodId": world.sep.id, "amount": -150_000 * SO_M, "reason": "Sentyabr ortiqcha toʻlangan"}
    r = admin.post("payroll/corrections", body)
    assert (r.status_code, r.json()["code"]) == (409, "state")                 # no open month after it yet
    oct_ = month(date(2026, 10, 1))
    r = admin.post("payroll/corrections", body)
    assert r.status_code == 201 and r.json()["periodId"] == oct_.id
    assert admin.post("payroll/corrections", {**body, "correctsPeriodId": oct_.id}).status_code == 409   # an open month is recalculated
    services.transition(oct_.id, "calculate")
    rec = PayrollRecord.objects.get(period=oct_, employee=world.aziza)
    line = rec.lines.get(category="CORRECTION")
    assert line.amount == -150_000 * SO_M and line.label == "Tuzatish: 2026-09"
    assert rec.total_deductions == 150_000 * SO_M and rec.net == rec.gross - 150_000 * SO_M


def test_the_archive_lists_closed_months_and_exports_one_as_safe_excel(world):
    from hrapp.files import read_tables
    admin = Signed("admin1")
    oct_ = month(date(2026, 10, 1))
    items = admin.get("payroll/archive").json()["items"]
    assert [i["id"] for i in items] == [world.sep.id] and items[0]["employees"] == 5
    assert admin.get(f"payroll/archive/{oct_.id}").status_code == 404           # an open month is not in the archive
    r = admin.get(f"payroll/archive/{world.sep.id}/export")
    assert r.status_code == 200 and r["Content-Type"].startswith("application/vnd.openxmlformats")
    assert "payroll-2026-09.xlsx" in r["Content-Disposition"]
    tables = {t.name: t.rows for t in read_tables(r.content, "payroll-2026-09.xlsx")}
    people = tables["Hisob-kitob · Расчёт"]
    names = [row[0] for row in people[1:]]
    assert "'=HYPERLINK(\"http://x\") Formula" in names and not any(str(n).startswith("=") for n in names)
    assert people[-1][0] == "Jami / Итого"
    assert any(row[1] == "ADVANCE" for row in tables["Qatorlar · Строки"])
    assert AuditEntry.objects.filter(kind="hr.payroll.archive_export").count() == 1
    csv_text = admin.get("payroll/export", **{"from": "2026-09-01", "to": "2026-09-30"}).content.decode()
    assert "'=HYPERLINK" in csv_text and "\n=HYPERLINK" not in csv_text and "20208000900" not in csv_text
    mine = Signed("aziza").get(f"payroll/archive/{world.sep.id}").json()
    assert [r["employeeId"] for r in mine["records"]] == [world.aziza.id]       # SELF: their own line only


def test_who_may_see_and_change_payroll(world):
    nov = month(date(2026, 11, 1))
    stranger = Signed("begona")                                   # an HR role without payroll: nothing of it
    for path in ("payroll/adjustments", "payroll/advances", "payroll/sales", "payroll/archive", f"payroll/periods/{nov.id}/summary",
                 "payroll/rules", "payroll/finance-mcp", "payroll/adjustment-types", f"payroll/archive/{world.sep.id}/export",
                 "payroll/people"):
        assert stranger.get(path).status_code == 403, path
    assert stranger.post("payroll/adjustments", {}).status_code == 403

    admin = Signed("admin1")
    admin.post("payroll/adjustments", {"employeeId": world.bobur.id, "periodId": nov.id, "kind": "FINE", "amount": 5_000, "reason": "kech"})
    admin.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": nov.id, "kind": "BONUS", "amount": 7_000, "reason": "yaxshi"})
    person("emp-t09", "Yangi", "Xodim")                           # hired today, never calculated: still pickable
    assert len(admin.get("payroll/people").json()["items"]) == 6
    me = Signed("aziza")                                          # SELF: only their own, never a change, never the rules
    assert [p["id"] for p in me.get("payroll/people").json()["items"]] == [world.aziza.id]
    assert [a["employeeId"] for a in me.get("payroll/adjustments").json()["items"]] == [world.aziza.id]
    assert me.get("payroll/rules").status_code == 403 and me.get("payroll/finance-mcp").status_code == 403
    assert me.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": nov.id, "kind": "BONUS", "amount": 1, "reason": "x"}).status_code == 403
    assert {a["employeeId"] for a in me.get("payroll/advances").json()["items"]} <= {world.aziza.id}

    lead = Signed("rahbar")                                       # TEAM with edit: their report, never themselves or others
    team_bonus = v2.save_type({"kind": "BONUS", "labelUz": "Jamoa bonusi", "method": "FIXED", "amount": 1_000})   # open to anyone
    ok = {"periodId": nov.id, "typeId": team_bonus["id"]}
    assert lead.post("payroll/adjustments", {**ok, "employeeId": world.aziza.id}).status_code == 201
    typed = {"periodId": nov.id, "kind": "BONUS", "amount": 1_000, "reason": "jamoa", "employeeId": world.aziza.id}
    assert lead.post("payroll/adjustments", typed).status_code == 403          # typed, not from the catalog: payroll admins only
    assert lead.post("payroll/adjustments", {**ok, "employeeId": world.lead.id}).status_code == 403
    assert lead.post("payroll/adjustments", {**ok, "employeeId": world.bobur.id}).status_code == 404
    only_admins = v2.save_type({"kind": "FINE", "labelUz": "Intizom", "method": "FIXED", "amount": 10_000, "allowedRoles": ["pay_admin"]})
    r = lead.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": nov.id, "typeId": only_admins["id"]})
    assert r.status_code == 403                                   # the catalog names which roles may apply it
    assert admin.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": nov.id, "typeId": only_admins["id"]}).status_code == 201
    assert admin.post("payroll/adjustments", {"employeeId": world.hr.id, "periodId": nov.id, "kind": "BONUS", "amount": 1, "reason": "o'zim"}).status_code == 403


def test_sales_are_imported_from_a_file_by_seller_and_month_never_into_a_closed_month(world):
    admin = Signed("admin1")
    data = ("Hisobot,,\nSotuvchi,Summa,Sana\nAziza Sinov,\"200 000 000,00\",05.11.2026\nAziza Sinov,\"15 333 333,33\",2026-11-20\n"
            "emp-t02,\"1 000\",2026-11-21\n\"=HYPERLINK(\"\"x\"\")\",\"5 000\",2026-11-22\nAziza Sinov,\"9 999\",2026-09-30\n").encode()
    r = admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="1")
    body = r.json()
    assert r.status_code == 200 and body["saved"] is False and body["headerRow"] == 2
    assert body["mapping"] == {"seller": "Sotuvchi", "amount": "Summa", "date": "Sana"}
    assert body["months"] == ["2026-09", "2026-11"] and body["closedMonths"] == ["2026-09"]
    got = {(m["employeeId"], m["month"]): m["amount"] for m in body["matched"]}
    assert got[(world.aziza.id, "2026-11")] == 21_533_333_333 and got[(world.bobur.id, "2026-11")] == 100_000
    assert body["unmatched"] == [{"seller": "'=HYPERLINK(\"x\")", "amount": 500_000, "rows": 1}]
    assert not SalesFigure.objects.filter(month=date(2026, 11, 1)).exists()

    body = admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="0").json()
    assert body["saved"] is True
    assert SalesFigure.objects.get(employee=world.aziza, month=date(2026, 11, 1)).amount == 21_533_333_333
    assert SalesFigure.objects.get(employee=world.aziza, month=date(2026, 9, 1)).amount == 1_000 * SO_M      # closed: untouched
    assert AuditEntry.objects.filter(kind="hr.payroll.sales_imported").count() == 1
    assert Signed("begona").upload("payroll/sales/import", data, "savdo.csv", dryRun="1").status_code == 403


# ------------------------------------------------------------------ the finance MCP
def mcp(token: str | None, message: Any, client: Client | None = None):
    client = client or Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
    extra = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
    return client.post(finance_mcp.PATH, data=json.dumps(message), content_type="application/json", **extra)


def finance_audit() -> list[str]:
    return list(AuditEntry.objects.filter(kind__startswith="hr.finance_mcp.").order_by("id").values_list("kind", flat=True))


def test_the_finance_mcp_refuses_without_its_token_and_audits_the_refusal(world, monkeypatch):
    from hrapp.apps.hr.payroll import views_v2
    views_v2._refusals.clear()                                    # this minute's count of refusals from 127.0.0.1
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    monkeypatch.delenv(finance_mcp.ENV_VAR, raising=False)
    r = mcp(TOKEN, call)                                          # no token configured: nobody gets in
    assert r.status_code == 401 and "Bearer" in r["WWW-Authenticate"]
    monkeypatch.setenv(finance_mcp.ENV_VAR, TOKEN)
    assert mcp(None, call).status_code == 401
    assert mcp("x" + TOKEN[1:], call).status_code == 401
    assert Client(HTTP_HOST="127.0.0.1").get(finance_mcp.PATH).status_code == 405
    monkeypatch.setenv(finance_mcp.ENV_VAR, "short-token")
    assert mcp("short-token", call).status_code == 401             # a weak token configured is no token
    assert finance_audit() == ["hr.finance_mcp.refused"] * 4       # under views_v2.REFUSALS_PER_MINUTE: each written
    details = [json.loads(d) for d in AuditEntry.objects.filter(kind="hr.finance_mcp.refused").values_list("detail", flat=True)]
    assert [d.get("reason") for d in details] == ["token", "no_token", "token", "token"]
    assert not any(TOKEN in json.dumps(d) or "short-token" in json.dumps(d) for d in details)


def test_the_finance_mcp_reads_only_calculated_and_closed_months_and_audits_every_call(world, monkeypatch):
    monkeypatch.setenv(finance_mcp.ENV_VAR, TOKEN)
    draft = month(date(2026, 11, 1))
    calculated = month(date(2026, 10, 1))
    services.transition(calculated.id, "calculate")
    r = mcp(TOKEN, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "hrapp-hr-finance"
    tools = mcp(TOKEN, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]
    assert sorted(t["name"] for t in tools) == ["list_periods", "payroll_lines", "period_totals", "sheet_changes", "sheet_decide",
                                                "sheet_edit_requests", "sheet_month", "sheet_months", "sheet_totals"]

    def tool(name, **args):
        r = mcp(TOKEN, {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": name, "arguments": args}})
        assert r.status_code == 200
        return r.json()["result"]

    periods = tool("list_periods")["structuredContent"]["periods"]
    assert [(p["id"], p["status"], p["final"]) for p in periods] == [(calculated.id, "CALCULATED", False), (world.sep.id, "PAID", True)]
    assert tool("payroll_lines", period=draft.id)["isError"] is True               # a DRAFT is not finance's yet
    lines = tool("payroll_lines", period=world.sep.id)["structuredContent"]
    assert len(lines["lines"]) == 5 and lines["netTotal"] == sum(r.net for r in world.records.values())
    assert set(lines["lines"][0]) == {"employee", "employeeNo", "department", "gross", "deductions", "net"}
    assert "2020800090" not in json.dumps(lines)                                  # never a bank account
    totals = tool("period_totals", period=world.sep.id)["structuredContent"]
    assert totals["employees"] == 5 and totals["byCategory"]["ADVANCE"] == -30_000_000
    assert tool("period_totals", period="1; drop table")["isError"] is True
    assert mcp(TOKEN, [{"jsonrpc": "2.0", "id": 1, "method": "ping"}]).json()["error"]["code"] == -32600   # no batches
    assert finance_audit() == ["hr.finance_mcp.initialize", "hr.finance_mcp.tools_list", "hr.finance_mcp.list_periods",
                               "hr.finance_mcp.payroll_lines", "hr.finance_mcp.payroll_lines", "hr.finance_mcp.period_totals",
                               "hr.finance_mcp.period_totals", "hr.finance_mcp.invalid"]
    detail = json.loads(AuditEntry.objects.filter(kind="hr.finance_mcp.payroll_lines").order_by("-id").values_list("detail", flat=True)[0])
    assert detail["rows"] == 5 and detail["period"] == world.sep.id and detail["user"] == "finance-mcp"
    assert detail["fingerprint"] == finance_mcp.fingerprint(TOKEN) and "net" not in detail


def test_the_finance_token_is_set_on_the_page_kept_in_the_env_file_and_never_shown_back(world, settings, tmp_path, monkeypatch):
    monkeypatch.setenv(finance_mcp.ENV_VAR, TOKEN)                 # with a company folder only its .env counts
    settings.COMPANY_DIR = tmp_path
    admin = Signed("admin1")
    state = admin.get("payroll/finance-mcp").json()
    assert state["tokenSet"] is False and state["envVar"] == "HR_FINANCE_MCP_TOKEN" and state["url"].endswith("/api/hr/finance/mcp")
    assert mcp(TOKEN, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    r = admin.post("payroll/finance-mcp/token", {"generate": True})
    token = r.json()["token"]
    assert len(token) >= 32 and r.json()["fingerprint"] == finance_mcp.fingerprint(token)
    assert f"HR_FINANCE_MCP_TOKEN={token}" in (tmp_path / ".env").read_text()
    assert token not in json.dumps(admin.get("payroll/finance-mcp").json())     # shown once, then only its fingerprint
    assert mcp(token, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 200
    assert admin.post("payroll/finance-mcp/token", {"token": "too short"}).status_code == 400
    assert Signed("aziza").post("payroll/finance-mcp/token", {"generate": True}).status_code == 403
    assert admin.post("payroll/finance-mcp/token", {"clear": True}).json()["tokenSet"] is False
    assert mcp(token, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401   # cleared: stops at once
    done = [json.loads(d) for d in AuditEntry.objects.filter(kind__startswith="hr.payroll.finance_token_").values_list("detail", flat=True)]
    assert len(done) == 2 and not any(token in json.dumps(d) for d in done)


# ------------------------------------------------------------------ the payroll agent's tools
def test_the_agents_reads_are_counts_and_totals_over_three_people_never_a_person(world):
    nov = month(date(2026, 11, 1))
    v2.create_adjustment(ALL, {"employeeId": world.bobur.id, "periodId": nov.id, "kind": "FINE", "amount": 12_345_67, "reason": "Bobur kech qoldi"})
    services.transition(nov.id, "calculate")
    names = ["Aziza", "Bobur", "Rahbar", "Hamida", "Formula", "Sinov", "HYPERLINK"]
    per_person = {str(r.net) for r in PayrollRecord.objects.all()} | {str(r.gross) for r in PayrollRecord.objects.all()}
    for answer in (agent.payroll_status(), agent.payroll_status("2026-09"), agent.payroll_status("2026-11"), agent.payroll_adjustments(),
                   agent.payroll_adjustments("2026-11")):
        text = json.dumps(answer, ensure_ascii=False)
        assert leaks(answer) == [], answer
        assert not any(n in text for n in names), text
        assert not any(f": {v}," in text or f": {v}}}" in text for v in per_person), text
    nov_status = agent.payroll_status("2026-11")
    assert nov_status["people"] == 5 and nov_status["net_total"] == sum(r.net for r in PayrollRecord.objects.filter(period=nov))
    fines = next(k for k in agent.payroll_adjustments("2026-11")["period"]["events"] if k["kind"] == "FINE")
    assert (fines["events"], fines["people"], fines["effect_total"]) == (1, 1, None)    # one person's fine: withheld
    advances = agent.payroll_adjustments()["open_advances_and_debts"]
    assert (advances["people"], advances["balance_total"]) == (1, None)

    for emp in (world.lead, world.odd, world.hr):                  # two people paid in a month: no total at all
        EmployeeProfile.objects.filter(id=emp.id).update(status="INACTIVE")
    dec = month(date(2026, 12, 1))
    services.transition(dec.id, "calculate")
    small = agent.payroll_status("2026-12")
    assert small["people"] == 2 and small["gross_total"] is None and small["net_total"] is None and small["withheld"]


def test_the_agent_calculates_only_on_approval_and_never_a_closed_month(world):
    nov = month(date(2026, 11, 1))
    preview = agent.payroll_calculate("2026-11", dry_run=True)
    assert "DRAFT → CALCULATED" in preview["preview"] and preview["pinned"] == {"period": str(nov.id)}
    assert "error" in agent.payroll_calculate("2026-11")                        # no approval: nothing changes
    assert PayrollPeriod.objects.get(id=nov.id).status == "DRAFT" and not PayrollRecord.objects.filter(period=nov).exists()
    done = agent.payroll_calculate("2026-11", approved=lambda: True)
    assert done["status"] == "CALCULATED" and done["calculated"] is True and leaks(done) == []
    closed = agent.payroll_calculate("2026-09", approved=lambda: True)
    assert "closed months are read-only" in closed["error"]
    assert PayrollPeriod.objects.get(id=world.sep.id).status == "PAID"


def test_a_payslip_is_explained_only_privately_to_someone_allowed_to_see_it(world):
    told: list[tuple[Any, str]] = []

    def tell(telegram_id, text):
        told.append((telegram_id, text))
        return True

    hr_asker, aziza_asker = {"telegram_id": 7002}, {"telegram_id": 7001}
    out = agent.payroll_explain_payslip("emp-t02", "2026-09", hr_asker, tell, lang="ru")
    assert out["sent"] is True and out["privately"] is True and leaks(out) == []
    bobur = world.records[world.bobur.id]
    assert told == [(7002, told[0][1])]                                          # to the asker, privately
    assert "Bobur Sinov" in told[0][1] and calc.som(bobur.net) in told[0][1] and "Аванс" in told[0][1]
    assert calc.som(bobur.net) not in json.dumps(out, ensure_ascii=False) and "Bobur" not in json.dumps(out)

    told.clear()
    assert "error" in agent.payroll_explain_payslip("Bobur Sinov", "2026-09", aziza_asker, tell)   # SELF: not someone else's
    assert "error" in agent.payroll_explain_payslip("emp-t02", "2026-09", {"telegram_id": 9999}, tell)   # no HR account
    assert "error" in agent.payroll_explain_payslip("emp-t02", "2026-09", None, tell)                    # nobody asked
    assert told == []
    assert agent.payroll_explain_payslip("Aziza Sinov", "", aziza_asker, tell)["sent"] is True          # their own
    assert told[0][0] == 7001 and "Hisob-varaq: Aziza Sinov" in told[0][1]
    person("emp-t05", "Begona", user=world.users["begona"], telegram_id=7003)      # an HR account without payroll: not even their own
    assert "error" in agent.payroll_explain_payslip("emp-t05", "", {"telegram_id": 7003}, tell)
    assert len(told) == 1
    WebUser.objects.filter(username="admin1").update(status="disabled")
    assert "error" in agent.payroll_explain_payslip("emp-t02", "2026-09", hr_asker, tell)               # a switched-off account


def test_the_package_wires_the_tools_to_the_engine_and_sends_a_payslip_only_through_tell(world):
    package = yaml.safe_load((ROOT / "marketplace/packages/hr-payroll-desk/package.yaml").read_text())
    spec = importlib.util.spec_from_file_location("hr_payroll_desk_provider", ROOT / "marketplace/packages/hr-payroll-desk/provider.py")
    provider = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provider)

    class App:
        def __init__(self, asker):
            self.tools, self.told, self.posted = {}, [], []
            self.engine = SimpleNamespace(asker=lambda: asker, lang="uz")
            self.store = SimpleNamespace(using=contextlib.nullcontext)

        def tool(self, name):
            def register(fn):
                self.tools[name] = fn
                return fn
            return register

        def tell(self, telegram_id, text, **kw):
            self.told.append((telegram_id, text))
            return True

        def post(self, *a, **kw):                                  # a group: never used for a payslip
            self.posted.append(a)

    app = App({"telegram_id": 7002, "language": "ru"})
    provider.register(app)
    assert sorted(app.tools) == sorted(t["name"] for t in package["tools"])
    names = [t["name"] for t in package["tools"]]          # 01.12: H.B.B (hr.head) does what its team does
    assert package["grants"] == {"hr.payroll": names, "hr.head": names}
    write = {t["name"] for t in package["tools"] if t.get("write")}
    assert write == {"payroll_calculate"} and all(t.get("preview") for t in package["tools"] if t.get("write"))
    out = app.tools["payroll_explain_payslip"]("emp-t02", "2026-09")
    assert out["sent"] is True and app.told and app.told[0][0] == 7002 and "Расчётный лист" in app.told[0][1] and app.posted == []
    assert "error" in app.tools["payroll_calculate"]("2026-10")                  # no such period yet
    month(date(2026, 10, 1))
    assert "error" in app.tools["payroll_calculate"]("2026-10")                  # not on an agent's word: approval first
    assert app.tools["payroll_calculate"]("2026-10", dry_run=True)["preview"]
