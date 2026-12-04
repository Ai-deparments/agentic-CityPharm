"""Payroll, second round of fixes (2026-11-18, docs/decisions/018-hr-agents-v2.md → "Payroll: second round 18.11",
migration 0010_payroll_fix2): the second critic's findings P1–P9, the residual of finding 7 (the freeze recalculates and
compares; a person no longer paid is dropped; a change names why), M1 (the way back is refused before its first step)
and the bounded wait for a period a calculation holds — each held by a test that failed before. Every person and number
here is made up."""

from __future__ import annotations

import json
import threading
import time
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pytest
from django.apps import apps as django_apps
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from hrapp.apps.hr.access import HrError
from hrapp.apps.hr.attendance import services as attendance
from hrapp.apps.hr.payroll import services, v2
from hrapp.apps.hr.payroll.models import (Advance, AdvanceRepayment, PayrollAdjustment, PayrollPeriod, PayrollProfile,
                                            PayrollRecord, Payslip, SalaryChange, SalesFigure)
from hrapp.apps.operations.models import AuditEntry
from test_payroll_fix import _other_connection, reasons
from test_payroll_v2 import (ALL, SO_M, VIEW, Signed, _fresh_throttle, account, month, person, retail_rules, role,  # noqa: F401
                             section_grants, world)


def exact(numerator: int, denominator: int) -> int:
    """Half-up to the tiyin, as calc.money: the expected base computed apart from the code."""
    return int((Decimal(numerator) / Decimal(denominator)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def base_of(emp) -> int:
    return PayrollProfile.objects.get(employee=emp).base_salary


# P1 ---------------------------------------------------------------- hire date, type, status: never one's own, a manager only direct
def test_nobody_moves_what_their_own_pay_reads_and_a_manager_decides_only_for_a_direct_report(world):
    retail_rules()                                       # seniority reads the hire date
    nov = month(date(2026, 11, 1))
    services.transition(nov.id, "calculate")
    admin = Signed("admin1")                             # admin1 is world.hr
    r = admin.post(f"employees/{world.hr.legacy_id}/update", {"joinDate": "2015-01-01"})
    assert (r.status_code, r.json()["fields"]) == (403, {"employee": "self"})
    assert admin.post(f"employees/{world.hr.legacy_id}/status", {"status": "ON_LEAVE"}).status_code == 403
    world.hr.refresh_from_db()
    assert world.hr.hired_at is None and world.hr.status == "ACTIVE"

    role("team_jobs", VIEW + ["hr.job_information.edit"], "TEAM")
    tim = person("emp-t10", "Tim", user=account("tl", "team_jobs"))
    kichik = person("emp-t11", "Kichik", manager=tim)
    chuqur = person("emp-t12", "Chuqur", manager=kichik)            # seen by Tim (his chain), decided by Kichik
    tl = Signed("tl")
    r = tl.post(f"employees/{chuqur.legacy_id}/update", {"employmentType": "CONTRACTOR"})
    assert (r.status_code, r.json()["fields"]) == (403, {"employee": "not_direct"})
    assert tl.post(f"employees/{kichik.legacy_id}/update", {"employmentType": "CONTRACTOR"}).status_code == 200
    assert tl.post(f"employees/{chuqur.legacy_id}/update", {"firstName": "Chuqur"}).status_code == 200   # unchanged: no check

    # HR moving someone else's hire date is a change of pay: the calculated month says so before it is frozen
    assert reasons(nov) == ["employee"]                  # Kichik's type, above
    services.transition(nov.id, "calculate")
    assert admin.post(f"employees/{world.bobur.legacy_id}/update", {"joinDate": "2015-01-01"}).status_code == 200
    assert reasons(nov) == ["employee"]
    assert admin.post(f"payroll/periods/{nov.id}/freeze").json()["code"] == "stale"


# P2 ---------------------------------------------------------------- the pay cycle's criteria decide who is paid
def test_a_pay_cycle_whose_criteria_change_makes_its_calculated_periods_stale(world):
    admin = Signed("admin1")
    cyc = admin.post("payroll/pay-cycles", {"name": "Oylik", "criteria": "all-active", "cutOffDate": "2026-10-25"}).json()
    oct_ = PayrollPeriod.objects.create(period_start=date(2026, 10, 1), period_end=date(2026, 10, 31), pay_cycle_id=cyc["id"])
    other = month(date(2026, 11, 1))                     # another cycle's (none): untouched
    for p in (oct_, other):
        assert admin.post(f"payroll/periods/{p.id}/calculate").status_code == 200
    assert admin.post(f"payroll/pay-cycles/{cyc['id']}", {"name": "Oylik", "criteria": "contractor"}).status_code == 200
    assert (reasons(oct_), reasons(other)) == (["cycle"], [])
    r = admin.post(f"payroll/periods/{oct_.id}/freeze")
    assert (r.status_code, r.json()["code"], r.json()["fields"]) == (409, "stale", {"staleReasons": "cycle"})
    assert admin.post(f"payroll/periods/{oct_.id}/calculate").status_code == 200
    assert PayrollRecord.objects.filter(period=oct_).count() == 0          # nobody here is a contractor
    assert admin.post(f"payroll/periods/{oct_.id}/freeze").status_code == 200


# 7, layer 1 -------------------------------------------------------- the freeze recalculates and compares
def test_the_freeze_recalculates_and_refuses_when_the_money_moved_by_a_way_that_marked_nothing(world):
    admin = Signed("admin1")
    oct_ = month(date(2026, 10, 1))
    assert admin.post(f"payroll/periods/{oct_.id}/calculate").status_code == 200
    world.bobur.status = "INACTIVE"                      # past every service: nothing marks the month
    world.bobur.save(update_fields=["status"])
    assert reasons(oct_) == []
    r = admin.post(f"payroll/periods/{oct_.id}/freeze")
    assert (r.status_code, r.json()["code"], r.json()["fields"]) == (409, "stale", {"staleReasons": "inputs", "changed": "1"})
    oct_.refresh_from_db()
    assert oct_.status == "CALCULATED" and reasons(oct_) == ["inputs"]     # kept, so the page says why
    assert not Payslip.objects.filter(record__period=oct_).exists()
    assert admin.post(f"payroll/periods/{oct_.id}/calculate").status_code == 200
    assert admin.post(f"payroll/periods/{oct_.id}/freeze").status_code == 200
    assert not Payslip.objects.filter(record__period=oct_, employee=world.bobur).exists()
    assert Payslip.objects.filter(record__period=oct_).count() == 4


# P3 ---------------------------------------------------------------- a recalculation drops whom it no longer pays
def test_a_recalculation_drops_someone_no_longer_paid_and_gives_their_instalment_back(world):
    oct_ = month(date(2026, 10, 1))
    services.transition(oct_.id, "calculate")
    adv = Advance.objects.get(id=world.advance["id"])
    assert AdvanceRepayment.objects.filter(advance=adv, period=oct_).exists()
    world.bobur.status = "INACTIVE"
    world.bobur.save(update_fields=["status"])
    v2.create_adjustment(ALL, {"employeeId": world.aziza.id, "periodId": oct_.id, "kind": "FINE", "amount": 1_000 * SO_M,
                               "reason": "x"})                               # someone else's fine: the month is recalculated
    services.transition(oct_.id, "calculate")
    assert not PayrollRecord.objects.filter(period=oct_, employee=world.bobur).exists()
    assert not AdvanceRepayment.objects.filter(advance=adv, period=oct_).exists()  # Oct took nothing from him
    adv.refresh_from_db()
    assert adv.status == "OPEN"
    assert PayrollRecord.objects.filter(period=oct_).count() == 4


# P4 ---------------------------------------------------------------- notice: paid up to the last working day
def test_someone_working_out_their_notice_is_paid_up_to_their_last_working_day(world):
    admin = Signed("admin1")
    nov, dec = month(date(2026, 11, 1)), month(date(2026, 12, 1))
    world.bobur.status = "OFFBOARDING"
    world.bobur.save(update_fields=["status"])
    r = admin.post(f"payroll/employees/{world.bobur.legacy_id}/profile", {"lastWorkingDate": "2026-11-20"})
    assert r.status_code == 200, r.content
    for p in (nov, dec):
        services.transition(p.id, "calculate")
    rec = PayrollRecord.objects.get(period=nov, employee=world.bobur)
    assert rec.actual == exact(base_of(world.bobur) * 20, 30)                 # 20 of November's 30 days
    assert "ishning oxirgi kuni 20.11" in rec.base_reason and "последний рабочий день 20.11" in rec.base_reason_ru
    assert not PayrollRecord.objects.filter(period=dec, employee=world.bobur).exists()
    r = admin.post("payroll/corrections", {"employeeId": world.bobur.id, "correctsPeriodId": world.sep.id,
                                           "amount": 500_000 * SO_M, "reason": "sentyabr kam toʻlangan"})
    assert r.status_code == 201, r.content                                    # what September owed him reaches him
    # the last day moved: the calculated month is stale
    assert admin.post(f"payroll/employees/{world.bobur.legacy_id}/profile", {"lastWorkingDate": "2026-11-25"}).status_code == 200
    assert "employee" in reasons(nov)


# P5 ---------------------------------------------------------------- a salary dated into a closed month
def test_a_salary_dated_into_a_closed_month_is_refused_with_what_to_do(world):
    admin = Signed("admin1")
    ref, old = world.bobur.legacy_id, base_of(world.bobur)
    r = admin.post(f"payroll/employees/{ref}/profile", {"baseSalary": old + 2_000_000 * SO_M, "salaryEffectiveFrom": "2026-09-01",
                                                        "salaryReason": "sentyabrdan"})
    assert (r.status_code, r.json()["code"]) == (409, "closed_month")
    assert r.json()["fields"] == {"salaryEffectiveFrom": "closed_month", "paidUntil": "2026-09-30"}
    assert not SalaryChange.objects.filter(employee=world.bobur).exists() and base_of(world.bobur) == old
    r = admin.post(f"payroll/employees/{ref}/profile", {"baseSalary": old + 2_000_000 * SO_M, "salaryEffectiveFrom": "2026-10-01",
                                                        "salaryReason": "oktyabrdan"})
    assert r.status_code == 200                          # from the first open day: September's difference is a correction
    assert SalaryChange.objects.get(employee=world.bobur).effective_from == date(2026, 10, 1)
    assert PayrollRecord.objects.get(period=world.sep, employee=world.bobur).base_salary == old


# P6 ---------------------------------------------------------------- the salary in force that day, not the profile's last number
def test_the_same_amount_brought_forward_is_a_change(world):
    admin = Signed("admin1")
    nov = month(date(2026, 11, 1))
    ref, old = world.bobur.legacy_id, base_of(world.bobur)
    assert admin.post(f"payroll/employees/{ref}/profile", {"baseSalary": 9_000_000 * SO_M, "salaryEffectiveFrom": "2027-01-01",
                                                           "salaryReason": "yanvardan"}).json()["salaryInForce"] == old
    r = admin.post(f"payroll/employees/{ref}/profile", {"baseSalary": 9_000_000 * SO_M, "salaryEffectiveFrom": "2026-11-01",
                                                        "salaryReason": "hozirdan"})
    assert r.status_code == 200 and r.json()["salaryInForce"] == 9_000_000 * SO_M
    assert SalaryChange.objects.filter(employee=world.bobur).count() == 2
    services.transition(nov.id, "calculate")
    rec = PayrollRecord.objects.get(period=nov, employee=world.bobur)
    assert (rec.base_salary, rec.actual) == (9_000_000 * SO_M, 9_000_000 * SO_M)
    # the same amount again on a day it is already in force records nothing
    assert admin.post(f"payroll/employees/{ref}/profile", {"baseSalary": 9_000_000 * SO_M, "salaryEffectiveFrom": "2026-12-01"}).status_code == 200
    assert SalaryChange.objects.filter(employee=world.bobur).count() == 2


# P7 ---------------------------------------------------------------- a unit word is shown, never read as a smaller number
@pytest.mark.parametrize("cell", ["15 mln", "150k", "1,5 mln", "15 млн", "15mln", "1e6", "1_500_000", "1 500 000-", "+998 90 123 45 67", "abc"])
def test_an_amount_with_a_word_other_than_the_currency_is_never_read(cell):
    with pytest.raises(v2.Unreadable):
        v2.sales_decimal(cell)


@pytest.mark.parametrize("cell,value", [("15 000 000 сум.", 15_000_000), ("15 000 000 so‘m.", 15_000_000), ("1.500.000 сўм", 1_500_000),
                                        ("UZS 1,250.50", Decimal("1250.50")), ("(1 500 so'm)", -1_500), ("—", None), ("", None)])
def test_the_currency_with_or_without_a_dot_is_read(cell, value):
    assert v2.sales_decimal(cell) == (None if value is None else Decimal(value))


def test_a_sales_file_with_a_unit_word_shows_the_row_and_is_not_saved(world):
    retail_rules()
    month(date(2026, 11, 1))
    admin = Signed("admin1")
    data = ("Sotuvchi,Summa,Sana\nBobur Sinov,15 mln,2026-11-10\nAziza Sinov,\"15 000 000 сум.\",2026-11-10\n").encode()
    check = admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="1").json()
    assert check["badRows"] == [{"row": 2, "seller": "Bobur Sinov", "value": "15 mln", "reason": "unreadable"}]
    assert [(m["employeeId"], m["amount"]) for m in check["matched"]] == [(world.aziza.id, 15_000_000 * SO_M)]
    r = admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="0")
    assert (r.status_code, r.json()["fields"]) == (400, {"file": "bad_rows"})
    assert not SalesFigure.objects.filter(month=date(2026, 11, 1)).exists()


# P8 ---------------------------------------------------------------- a mistyped open period is removed, journaled
def test_a_mistyped_open_period_is_deleted_with_what_it_made_and_journaled(world):
    admin = Signed("admin1")
    typo = admin.post("payroll/periods", {"periodStart": "2026-10-15"})       # meant 01.10; the end defaults to 31.10
    assert typo.status_code == 201
    pid = typo.json()["id"]
    assert admin.post(f"payroll/periods/{pid}/calculate").status_code == 200
    adv = Advance.objects.get(id=world.advance["id"])
    assert AdvanceRepayment.objects.filter(advance=adv, period_id=pid).exists()
    fine = admin.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": pid, "kind": "FINE",
                                              "amount": 1_000 * SO_M, "reason": "x"})
    r = admin.post(f"payroll/periods/{pid}/delete")
    assert (r.status_code, r.json()["code"]) == (409, "has_entries")         # typed money never vanishes with it
    assert admin.post(f"payroll/adjustments/{fine.json()['id']}/cancel").status_code == 200
    assert Signed("aziza").post(f"payroll/periods/{pid}/delete").status_code == 403
    r = admin.post(f"payroll/periods/{pid}/delete")
    assert r.status_code == 200, r.content
    assert not PayrollPeriod.objects.filter(id=pid).exists()
    assert not AdvanceRepayment.objects.filter(advance=adv, period_id=pid).exists()
    detail = json.loads(AuditEntry.objects.filter(kind="hr.payroll.period_deleted").get().detail)
    assert (detail["id"], detail["periodStart"], detail["status"], detail["records"]) == (pid, "2026-10-15", "CALCULATED", 5)
    assert admin.post("payroll/periods", {"periodStart": "2026-10-01"}).status_code == 201     # the real month now
    r = admin.post(f"payroll/periods/{world.sep.id}/delete")
    assert (r.status_code, r.json()["code"]) == (409, "state")                 # a closed month is never removed
    assert PayrollPeriod.objects.filter(id=world.sep.id).exists()


# P9 ---------------------------------------------------------------- a month split by the days each salary was in force
def test_a_raise_from_the_25th_pays_six_of_thirty_days_at_the_new_salary(world):
    admin = Signed("admin1")
    nov = month(date(2026, 11, 1))
    old, new = base_of(world.bobur), 6_000_001 * SO_M + 7
    r = admin.post(f"payroll/employees/{world.bobur.legacy_id}/profile", {"baseSalary": new, "salaryEffectiveFrom": "2026-11-25",
                                                                          "salaryReason": "lavozim"})
    assert r.status_code == 200
    services.transition(nov.id, "calculate")
    rec = PayrollRecord.objects.get(period=nov, employee=world.bobur)
    assert rec.actual == exact(old * 24 + new * 6, 30)                         # 01–24.11 old, 25–30.11 new
    assert rec.base_salary == new                                              # the salary of the last day
    other = PayrollRecord.objects.get(period=nov, employee=world.aziza)
    assert other.actual == base_of(world.aziza) and other.base_reason == ""    # one salary: the whole month, as before
    services.transition(nov.id, "freeze")
    line = Payslip.objects.get(record=rec).lines.get(category="BASE")
    assert line.amount == rec.actual
    assert "25.11–30.11" in line.reason and "oklad amal qilgan kunlar" in line.reason
    assert "× 24/30" in line.reason_ru and "оклад по дням" in line.reason_ru


# 7, layer 3 -------------------------------------------------------- attendance changes, while payroll reads attendance
def test_a_change_of_late_after_makes_the_calculated_months_stale_only_while_payroll_reads_lateness(world):
    services.settings_row()
    nov = month(date(2026, 11, 1))
    v2.save_rules({"lateness": {"enabled": True, "unit": "DAY", "amount": 10_000 * SO_M}})
    services.transition(nov.id, "calculate")
    attendance.update_settings({"lateAfter": "09:30"})
    assert reasons(nov) == ["attendance"]
    v2.save_rules({"lateness": {"enabled": False}})
    services.transition(nov.id, "calculate")
    attendance.update_settings({"lateAfter": "09:45"})
    assert reasons(nov) == []                              # the fine is off: attendance changes no one's pay


# M1 ---------------------------------------------------------------- the way back is refused before its first step
@pytest.mark.django_db(transaction=True)
def test_going_back_over_the_hr_lines_with_their_data_is_refused_before_anything_is_undone():
    emp = person("emp-m1", "Qaytish")
    SalaryChange.objects.create(employee=emp, old_amount=0, new_amount=1, effective_from=date(2000, 1, 1), reason="", changed_by="")
    django_apps.get_model("hr", "AgentMaterial").objects.create(agent="all", kind="company_info", title="Kompaniya", file_name="s.txt", ext="txt")
    before = {n for (a, n) in MigrationExecutor(connection).loader.applied_migrations if a == "hr"}
    err = None
    try:
        MigrationExecutor(connection).migrate([("hr", "0004_workspace")])
    except Exception as exc:  # noqa: BLE001
        err = exc
    finally:
        ex = MigrationExecutor(connection)
        after = {n for (a, n) in ex.loader.applied_migrations if a == "hr"}
        ex.migrate(ex.loader.graph.leaf_nodes())            # forward again whatever happened: never a broken database
    assert type(err).__name__ == "IrreversibleError"
    text = str(err)
    assert "ничего не изменено" in text and "hech narsa oʻzgarmadi" in text
    assert "[0005_payroll_v2]" in text and "1 salary changes" in text and "hrapp backup restore" in text
    assert "[0005_materiallar]" in text and "1 materials" in text
    assert after == before and "0005_materiallar" in after and "0010_payroll_fix2" in after
    # a way back that reaches no 0005 is never refused here
    ex = MigrationExecutor(connection)
    ex.migrate([("hr", "0009_merge_0007_payroll_fix_0008_yollash_fix")])
    ex = MigrationExecutor(connection)
    ex.migrate(ex.loader.graph.leaf_nodes())


# lock_timeout ------------------------------------------------------ a write waits a bounded time for a period being calculated
@pytest.mark.django_db(transaction=True)
def test_a_write_waits_a_bounded_time_for_a_period_a_calculation_holds_then_says_busy(monkeypatch):
    emp = person("emp-b1", "Band")
    PayrollProfile.objects.create(employee=emp, base_salary=1_000_000 * SO_M)
    services.settings_row()
    oct_ = month(date(2026, 10, 1))
    monkeypatch.setattr(services, "LOCK_WAIT_MS", 300, raising=False)
    holder = _other_connection()
    holder.execute("SELECT id FROM hr_payroll_period WHERE id = %s FOR UPDATE", (oct_.id,))   # a long calculation
    release = threading.Timer(4.0, holder.rollback)       # before the fix the write waited for it: never a hung suite
    release.start()
    started = time.monotonic()
    try:
        with pytest.raises(HrError) as refused:
            v2.create_adjustment(ALL, {"employeeId": emp.id, "periodId": oct_.id, "kind": "FINE", "amount": 1, "reason": "x"})
        waited = time.monotonic() - started
    finally:
        release.cancel()
        holder.rollback()
        holder.close()
    assert (refused.value.status, refused.value.code) == (409, "busy")
    assert waited < 3.0
    assert not PayrollAdjustment.objects.filter(period=oct_).exists()
    # once the period is free, the same write goes through
    assert v2.create_adjustment(ALL, {"employeeId": emp.id, "periodId": oct_.id, "kind": "FINE", "amount": 1, "reason": "x"})["id"]
