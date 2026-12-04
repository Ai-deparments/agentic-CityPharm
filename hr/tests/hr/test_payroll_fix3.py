"""Payroll, third round (2026-11-18, docs/decisions/018-hr-agents-v2.md → "Payroll: second round 18.11", the residual
it named): someone hired inside a period is paid the base from the hire date, someone made INACTIVE with a last working
day inside it up to that day — the calendar days over the period's calendar days, one half-up rounding to the tiyin, as
P4 and P9; only the base is divided (the allowances, KPI and fines as for someone working out their notice). The
payslip says for how many days. The freeze and the stale marks see both. Every person and number here is made up."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from hrapp.apps.accounts.models import Role, RolePermission
from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.hr.payroll import agent, services, v2
from hrapp.apps.hr.payroll.models import (PayrollAdjustment, PayrollComponent, PayrollProfile, PayrollRecord, Payslip,
                                            SalaryChange)
from test_payroll_fix import reasons
from test_payroll_v2 import (ALL, SO_M, Signed, _fresh_throttle, account, lines_of, month, person, section_grants,  # noqa: F401
                             world)


def exact(numerator: int, denominator: int) -> int:
    """Half-up to the tiyin, as calc.money: the expected base computed apart from the code."""
    return int((Decimal(numerator) / Decimal(denominator)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def base_of(emp) -> int:
    return PayrollProfile.objects.get(employee=emp).base_salary


# 1 ---------------------------------------------------------------- a hire inside the month: from the hire date
def test_a_hire_on_the_21st_is_paid_ten_of_thirty_days(world):
    oct_, nov = month(date(2026, 10, 1)), month(date(2026, 11, 1))
    yangi = person("emp-t20", "Yangi", "Xodim", hired=date(2026, 11, 21))
    PayrollProfile.objects.create(employee=yangi, base_salary=6_000_000 * SO_M)
    PayrollComponent.objects.create(key="yol", label="Yoʻl puli", label_ru="Проезд", amount=300_000 * SO_M)
    for p in (oct_, nov):
        services.transition(p.id, "calculate")

    assert not PayrollRecord.objects.filter(period=oct_, employee=yangi).exists()       # hired after October: not paid there
    rec = PayrollRecord.objects.get(period=nov, employee=yangi)
    assert rec.actual == 200_000_000                                                   # 6 000 000 × 10 / 30 = 2 000 000,00
    assert rec.base_salary == 6_000_000 * SO_M
    assert lines_of(rec)["RECURRING"] == 300_000 * SO_M                                # only the base is divided (as P4)
    assert rec.gross == 2_300_000 * SO_M
    assert "21.11–30.11: 6 000 000 × 10/30" in rec.base_reason
    assert "ishga kirgan kuni 21.11" in rec.base_reason and "30 kundan 10 kun" in rec.base_reason
    assert "дата приёма 21.11" in rec.base_reason_ru and "начислено за 10 дн. из 30" in rec.base_reason_ru
    other = PayrollRecord.objects.get(period=nov, employee=world.aziza)                # no hire date: the whole month
    assert other.actual == base_of(world.aziza) and other.base_reason == ""

    services.transition(nov.id, "freeze")
    line = Payslip.objects.get(record=rec).lines.get(category="BASE")                  # the payslip says for how many days
    assert line.amount == 200_000_000
    assert "30 kundan 10 kun" in line.reason and "начислено за 10 дн. из 30" in line.reason_ru
    assert "30 kundan 10 kun" in agent.payslip_text(rec, "uz") and "10 дн. из 30" in agent.payslip_text(rec, "ru")


def test_a_hire_and_a_raise_in_one_month_pay_each_salary_for_its_own_days(world):
    nov = month(date(2026, 11, 1))
    ikki = person("emp-t22", "Ikki", "Oklad", hired=date(2026, 11, 11))
    old, new = 4_000_001 * SO_M, 5_000_000 * SO_M
    PayrollProfile.objects.create(employee=ikki, base_salary=new)
    SalaryChange.objects.create(employee=ikki, old_amount=old, new_amount=new, effective_from=date(2026, 11, 21), reason="x")
    services.transition(nov.id, "calculate")
    rec = PayrollRecord.objects.get(period=nov, employee=ikki)
    assert rec.actual == exact(old * 10 + new * 10, 30) == 300_000_033                 # 11–20.11 old, 21–30.11 new; half-up
    assert "11.11–20.11" in rec.base_reason and "21.11–30.11" in rec.base_reason and "30 kundan 20 kun" in rec.base_reason


# 2 ---------------------------------------------------------------- INACTIVE with a last day inside the month: up to it
def test_someone_made_inactive_with_a_last_day_inside_the_month_is_paid_up_to_it(world):
    admin = Signed("admin1")
    oct_, nov, dec = month(date(2026, 10, 1)), month(date(2026, 11, 1)), month(date(2026, 12, 1))
    assert admin.post(f"payroll/employees/{world.bobur.legacy_id}/profile", {"lastWorkingDate": "2026-11-20"}).status_code == 200
    assert admin.post(f"payroll/employees/{world.lead.legacy_id}/profile", {"lastWorkingDate": "2026-10-31"}).status_code == 200
    for emp in (world.bobur, world.lead, world.odd):                                   # odd: no last day at all
        EmployeeProfile.objects.filter(id=emp.id).update(status="INACTIVE")
    fine = admin.post("payroll/adjustments", {"employeeId": world.bobur.id, "periodId": nov.id, "kind": "FINE",
                                              "amount": 50_000 * SO_M, "reason": "kechikdi"})
    assert fine.status_code == 201, fine.content                                       # his days are paid: so is his fine
    r = admin.post("payroll/adjustments", {"employeeId": world.odd.id, "periodId": nov.id, "kind": "FINE", "amount": 100, "reason": "x"})
    assert (r.status_code, r.json()["code"]) == (409, "not_paid")                     # no last day: never paid, as before
    pickable = {p["id"] for p in v2.list_people(ALL)}                                  # the page offers whom the API takes
    assert world.bobur.id in pickable and world.lead.id in pickable and world.odd.id not in pickable
    for p in (oct_, nov, dec):
        services.transition(p.id, "calculate")

    rec = PayrollRecord.objects.get(period=nov, employee=world.bobur)
    assert rec.actual == exact(base_of(world.bobur) * 20, 30)                          # 20 of November's 30 days
    assert lines_of(rec)["FINE"] == -50_000 * SO_M
    assert "ishning oxirgi kuni 20.11" in rec.base_reason and "30 kundan 20 kun" in rec.base_reason
    assert "последний рабочий день 20.11" in rec.base_reason_ru and "начислено за 20 дн. из 30" in rec.base_reason_ru
    assert PayrollRecord.objects.get(period=oct_, employee=world.bobur).actual == base_of(world.bobur)   # all of October
    assert PayrollRecord.objects.get(period=oct_, employee=world.lead).actual == base_of(world.lead)
    assert not PayrollRecord.objects.filter(period=nov, employee=world.lead).exists()  # last day before November
    assert not PayrollRecord.objects.filter(period=dec, employee=world.bobur).exists()
    assert not PayrollRecord.objects.filter(employee=world.odd, period__in=(oct_, nov, dec)).exists()
    # what September owed him reaches him in the next open month he is paid in
    r = admin.post("payroll/corrections", {"employeeId": world.bobur.id, "correctsPeriodId": world.sep.id,
                                           "amount": 500_000 * SO_M, "reason": "sentyabr kam toʻlangan"})
    assert r.status_code == 201, r.content


# 4 ---------------------------------------------------------------- the stale marks and the freeze see the new rules
def test_a_hire_date_or_a_last_day_moved_after_the_calculation_stops_the_freeze(world):
    admin = Signed("admin1")
    nov = month(date(2026, 11, 1))
    services.transition(nov.id, "calculate")
    bobur, aziza = world.bobur, world.aziza
    assert admin.post(f"employees/{bobur.legacy_id}/update", {"joinDate": "2026-11-21"}).status_code == 200
    assert reasons(nov) == ["employee"]                                                # through the page: named
    r = admin.post(f"payroll/periods/{nov.id}/freeze")
    assert (r.status_code, r.json()["code"]) == (409, "stale")
    assert admin.post(f"payroll/periods/{nov.id}/calculate").status_code == 200
    assert PayrollRecord.objects.get(period=nov, employee=bobur).actual == exact(base_of(bobur) * 10, 30)

    EmployeeProfile.objects.filter(id=bobur.id).update(hired_at=date(2026, 11, 11))    # past every service
    PayrollProfile.objects.filter(employee=aziza).update(last_working_date=date(2026, 11, 15))
    EmployeeProfile.objects.filter(id=aziza.id).update(status="INACTIVE")
    assert reasons(nov) == []
    r = admin.post(f"payroll/periods/{nov.id}/freeze")                                 # the freeze's recalculation finds both
    assert (r.status_code, r.json()["code"], r.json()["fields"]) == (409, "stale", {"staleReasons": "inputs", "changed": "2"})
    assert admin.post(f"payroll/periods/{nov.id}/calculate").status_code == 200
    assert admin.post(f"payroll/periods/{nov.id}/freeze").status_code == 200
    slips = {s.employee_id: s.lines.get(category="BASE").amount for s in Payslip.objects.filter(record__period=nov)}
    assert slips[bobur.id] == exact(base_of(bobur) * 20, 30) and slips[aziza.id] == exact(base_of(aziza) * 15, 30)


def test_a_person_added_with_a_hire_date_inside_a_calculated_month_makes_it_stale(world):
    admin = Signed("admin1")
    oct_, nov = month(date(2026, 10, 1)), month(date(2026, 11, 1))
    for p in (oct_, nov):
        services.transition(p.id, "calculate")
    r = admin.post("employees", {"firstName": "Yangi", "lastName": "Kelgan", "joinDate": "2026-11-21", "status": "ONBOARDING"})
    assert r.status_code in (200, 201), r.content
    assert (reasons(oct_), reasons(nov)) == ([], ["employee"])                         # October ended before the hire


# 5 ---------------------------------------------------------------- decision 018 holds for the new rules
def test_nobody_moves_their_own_first_or_last_day_and_a_closed_month_stays_as_paid(world):
    RolePermission.objects.create(role=Role.objects.get(key="pay_admin"), permission="hr.offboarding.edit")
    admin = Signed("admin1")                                                           # admin1 is world.hr
    nov = month(date(2026, 11, 1))
    services.transition(nov.id, "calculate")
    paid = services._money_of(world.sep)
    slips = sorted(Payslip.objects.filter(record__period=world.sep).values_list("employee_id", "gross", "net", "worked_days"))

    me = world.hr.legacy_id
    assert admin.post(f"payroll/employees/{me}/profile", {"lastWorkingDate": "2026-11-20"}).status_code == 403
    assert admin.post(f"employees/{me}/status", {"status": "INACTIVE"}).status_code == 403
    assert admin.post(f"employees/{me}/update", {"joinDate": "2026-11-21"}).status_code == 403
    world.hr.refresh_from_db()
    assert (world.hr.status, world.hr.hired_at, PayrollProfile.objects.get(employee=world.hr).last_working_date) == ("ACTIVE", None, None)

    chuqur = person("emp-t21", "Chuqur", manager=world.aziza)                          # under Rahbar's report, not his
    PayrollProfile.objects.create(employee=chuqur, base_salary=3_000_000 * SO_M)
    tl = Signed("rahbar")
    r = tl.post(f"payroll/employees/{chuqur.legacy_id}/profile", {"lastWorkingDate": "2026-11-20"})
    assert r.status_code == 403
    assert PayrollProfile.objects.get(employee=chuqur).last_working_date is None

    # his first and last days moved into the paid September: September stays as it was paid, November drops him
    ref = world.bobur.legacy_id
    assert admin.post(f"employees/{ref}/update", {"joinDate": "2026-09-21"}).status_code == 200
    assert admin.post(f"payroll/employees/{ref}/profile", {"lastWorkingDate": "2026-09-25"}).status_code == 200
    assert admin.post(f"employees/{ref}/status", {"status": "INACTIVE"}).status_code == 200
    assert "employee" in reasons(nov)
    services.transition(nov.id, "calculate")
    assert not PayrollRecord.objects.filter(period=nov, employee=world.bobur).exists()
    assert services._money_of(world.sep) == paid
    assert sorted(Payslip.objects.filter(record__period=world.sep).values_list("employee_id", "gross", "net", "worked_days")) == slips
    assert not PayrollAdjustment.objects.filter(period=world.sep).exclude(created_by="attendance").exists()
