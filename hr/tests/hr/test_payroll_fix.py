"""Payroll fixes of 2026-11-18 (docs/decisions/018-hr-agents-v2.md → "Payroll: what changed on 18.11", migration
0007_payroll_fix): the critic's findings 1, 2, 3, 7, 8, 12, 19, 21 and the small ones, each held by a test that failed
before. A change after the calculation makes the period stale and the freeze waits for a recalculation; periods never
overlap; nobody sets their own pay (sales, salary, manual lines) and a manager only their direct reports'; every write
to a period's money waits for a freeze in flight and is refused after it; a salary is paid from the day it is dated;
cancelling takes the rights of making it; "150.000" is 150 000. Every person and number here is made up."""

from __future__ import annotations

import json
import threading
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection

from hrapp.apps.hr.access import HrError
from hrapp.apps.hr.payroll import agent, finance_mcp, services, v2, views_v2
from hrapp.apps.hr.payroll.models import (Advance, AdvanceRepayment, PayrollAdjustment, PayrollComponent, PayrollPeriod,
                                            PayrollProfile, PayrollRecord, SalaryChange, SalesFigure)
from hrapp.apps.operations.models import AuditEntry
from test_payroll_v2 import (ALL, SO_M, TOKEN, Signed, _fresh_throttle, finance_audit, lines_of, mcp, month,  # noqa: F401
                             person, retail_rules, section_grants, world)

ROOT = Path(__file__).resolve().parents[2]


def period_row(admin: Signed, period_id: int) -> dict:
    return next(p for p in admin.get("payroll/periods").json()["items"] if p["id"] == period_id)


def reasons(period: PayrollPeriod) -> list[str]:
    period.refresh_from_db()
    return list(period.stale_reasons) if period.stale_since else []


# 1 ---------------------------------------------------------------- a change after the calculation: stale, never frozen as it is
def test_a_fine_and_a_correction_after_the_calculation_make_it_stale_and_the_freeze_waits_for_a_recalculation(world):
    oct_ = month(date(2026, 10, 1))
    services.transition(oct_.id, "calculate")
    admin = Signed("admin1")
    assert admin.post("payroll/adjustments", {"employeeId": world.bobur.id, "periodId": oct_.id, "kind": "FINE",
                                              "amount": 500_000 * SO_M, "reason": "kamomad"}).status_code == 201
    r = admin.post("payroll/corrections", {"employeeId": world.aziza.id, "correctsPeriodId": world.sep.id,
                                           "amount": 700_000 * SO_M, "reason": "sentyabr kam toʻlangan"})
    assert r.status_code == 201 and r.json()["periodId"] == oct_.id
    row = period_row(admin, oct_.id)
    assert row["stale"] is True and row["staleReasons"] == ["adjustment", "correction"] and row["staleSince"]
    oct_.refresh_from_db()                                               # the agent and finance are told the same
    assert agent._head(oct_)["stale_reasons"] == ["adjustment", "correction"] and finance_mcp._period_head(oct_)["stale"] is True

    r = admin.post(f"payroll/periods/{oct_.id}/freeze")
    assert (r.status_code, r.json()["code"]) == (409, "stale")
    assert PayrollPeriod.objects.get(id=oct_.id).status == "CALCULATED"
    assert admin.post(f"payroll/periods/{oct_.id}/calculate").json()["stale"] is False
    assert admin.post(f"payroll/periods/{oct_.id}/freeze").status_code == 200
    assert lines_of(PayrollRecord.objects.get(period=oct_, employee=world.bobur))["FINE"] == -500_000 * SO_M
    assert lines_of(PayrollRecord.objects.get(period=oct_, employee=world.aziza))["CORRECTION"] == 700_000 * SO_M
    assert all(e.effective_amount is not None for e in PayrollAdjustment.objects.filter(period=oct_))


def test_every_kind_of_change_names_itself_and_touches_only_the_calculated_periods_it_reaches(world):
    retail_rules()
    admin = Signed("admin1")
    oct_, nov = month(date(2026, 10, 1)), month(date(2026, 11, 1))
    for p in (oct_, nov):
        services.transition(p.id, "calculate")
    v2.create_advance(ALL, {"employeeId": world.bobur.id, "principal": 100_000 * SO_M, "installment": 50_000 * SO_M, "startMonth": "2026-11"})
    assert (reasons(oct_), reasons(nov)) == ([], ["advance"])
    services.transition(nov.id, "calculate")
    data = "Sotuvchi,Summa,Sana\nAziza Sinov,\"5 000 000\",2026-11-10\n".encode()
    assert admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="0").json()["saved"] is True
    assert (reasons(oct_), reasons(nov)) == ([], ["sales"])
    services.transition(nov.id, "calculate")
    assert admin.post(f"payroll/employees/{world.bobur.id}/profile",
                      {"baseSalary": 6_000_000 * SO_M, "salaryEffectiveFrom": "2026-11-15"}).status_code == 200
    assert (reasons(oct_), reasons(nov)) == ([], ["salary"])
    services.transition(nov.id, "calculate")
    rec = PayrollRecord.objects.get(period=nov, employee=world.bobur)
    assert admin.post(f"payroll/records/{rec.id}", {"oneOffItems": [{"label": "mukofot", "amount": 100}]}).status_code == 200
    assert (reasons(oct_), reasons(nov)) == ([], ["manual"])
    v2.save_rules({"seniority": []})
    assert (reasons(oct_), reasons(nov)) == (["rules"], ["manual", "rules"])
    world.sep.refresh_from_db()
    assert world.sep.stale_since is None                         # a closed month never changes, nor becomes stale


# 2 ---------------------------------------------------------------- one day, one period
def test_periods_never_overlap_and_a_day_is_paid_once(world):
    admin = Signed("admin1")
    a = admin.post("payroll/periods", {"periodStart": "2026-11-01", "periodEnd": "2026-11-30"})
    assert a.status_code == 201
    for start, end in (("2026-11-16", "2026-11-30"), ("2026-10-15", "2026-11-05"), ("2026-11-30", "2026-12-31")):
        r = admin.post("payroll/periods", {"periodStart": start, "periodEnd": end})
        assert (r.status_code, r.json()["code"], r.json()["fields"]) == (409, "state", {"periodStart": "overlap"}), (start, end)
    assert admin.post("payroll/periods", {"periodStart": "2026-12-01"}).status_code == 201
    # two overlapping periods made before this rule: the second is never frozen over the first
    legacy = PayrollPeriod.objects.create(period_start=date(2026, 11, 16), period_end=date(2026, 11, 30))
    for pid in (a.json()["id"], legacy.id):
        assert admin.post(f"payroll/periods/{pid}/calculate").status_code == 200
    assert admin.post(f"payroll/periods/{a.json()['id']}/freeze").status_code == 200
    r = admin.post(f"payroll/periods/{legacy.id}/freeze")
    assert (r.status_code, r.json()["code"]) == (409, "state")


# 3 ---------------------------------------------------------------- sales: never one's own, a manager only their direct reports
def test_nobody_imports_their_own_sales_and_a_manager_only_their_direct_reports(world):
    retail_rules()
    month(date(2026, 11, 1))
    deep = person("emp-t05", "Dilnoza", "Chuqur", manager=world.aziza)          # rahbar → aziza → dilnoza
    data = "Sotuvchi,Summa,Sana\nHamida Kadrlar,\"350 000 000\",2026-11-10\nBobur Sinov,\"1 000 000\",2026-11-11\n".encode()
    body = Signed("admin1").upload("payroll/sales/import", data, "savdo.csv", dryRun="0").json()   # admin1 is Hamida
    assert body["saved"] is True and [m["employeeId"] for m in body["matched"]] == [world.bobur.id]
    assert [(r["employeeId"], r["reason"], r["amount"]) for r in body["refused"]] == [(world.hr.id, "self", 350_000_000 * SO_M)]
    assert not SalesFigure.objects.filter(employee=world.hr).exists()

    data = ("Sotuvchi,Summa,Sana\nRahbar Sinov,\"100 000 000\",2026-11-10\nDilnoza Chuqur,\"300 000 000\",2026-11-10\n"
            "Aziza Sinov,\"5 000 000\",2026-11-12\n").encode()
    body = Signed("rahbar").upload("payroll/sales/import", data, "savdo.csv", dryRun="0").json()
    assert {r["employeeId"]: r["reason"] for r in body["refused"]} == {world.lead.id: "self", deep.id: "not_direct"}
    assert [m["employeeId"] for m in body["matched"]] == [world.aziza.id]
    assert not SalesFigure.objects.filter(employee__in=[world.lead, deep]).exists()
    assert SalesFigure.objects.get(employee=world.aziza, month=date(2026, 11, 1)).amount == 5_000_000 * SO_M
    detail = json.loads(AuditEntry.objects.filter(kind="hr.payroll.sales_imported").order_by("-id").first().detail)
    assert detail["refused"] == 2 and detail["matched"] == 1


# 7 ---------------------------------------------------------------- a write racing a freeze: waits, then refused
def _other_connection() -> psycopg.Connection:
    s = connection.settings_dict
    info = dict(dbname=s["NAME"], host=s.get("HOST") or "127.0.0.1", port=s.get("PORT") or 5432)
    for key, name in (("USER", "user"), ("PASSWORD", "password")):
        if s.get(key):
            info[name] = s[key]
    return psycopg.connect(**info)


def _freeze_in_flight(period: PayrollPeriod) -> psycopg.Connection:
    """What services.transition("freeze") holds while it issues the payslips: the period row FOR UPDATE, set FROZEN,
    not committed yet."""
    freezer = _other_connection()
    freezer.execute("SELECT id FROM hr_payroll_period WHERE id = %s FOR UPDATE", (period.id,))
    freezer.execute("UPDATE hr_payroll_period SET status = 'FROZEN', frozen_at = now() WHERE id = %s", (period.id,))
    return freezer


def _start(fn) -> tuple[threading.Thread, dict]:
    out: dict = {}

    def go():
        from django.db import connection as own
        try:
            out["ok"] = fn()
        except HrError as exc:
            out["error"] = (exc.status, exc.code)
        except Exception as exc:  # noqa: BLE001
            out["error"] = type(exc).__name__
        finally:
            own.close()
    t = threading.Thread(target=go)
    t.start()
    return t, out


def _raw_line(record_id: int):
    """A line written past every service, straight into the database: the trigger is the last line."""
    with _other_connection() as c:
        try:
            c.execute("INSERT INTO hr_payroll_record_line (record_id, category, label, amount, minutes, overtime_type, position,"
                      " label_ru, reason, reason_ru) VALUES (%s, 'ONE_OFF', 'x', 1, 0, '', 0, '', '', '')", (record_id,))
            c.commit()
        except psycopg.errors.IntegrityError:
            raise HrError("refused by the database", "integrity", 409)
    return True


@pytest.mark.django_db(transaction=True)
def test_every_write_racing_a_freeze_waits_for_it_and_is_refused_after_it():
    emp = person("emp-r1", "Poyga", "Sinov")
    PayrollProfile.objects.create(employee=emp, base_salary=1_000_000 * SO_M)
    services.settings_row()
    sep = month(date(2026, 9, 1))
    for action in ("calculate", "freeze", "mark-paid"):
        services.transition(sep.id, action)
    starts = [date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1), date(2027, 2, 1)]
    ready = {}
    for start in starts:
        p = month(start)
        adj = v2.create_adjustment(ALL, {"employeeId": emp.id, "periodId": p.id, "kind": "FINE", "amount": 1, "reason": "x"})
        services.transition(p.id, "calculate")
        ready[start] = (p, PayrollRecord.objects.get(period=p, employee=emp), adj)
    sales = "Sotuvchi,Summa,Sana\nPoyga Sinov,\"9 000 000\",2027-01-15\n".encode()
    writers = {
        date(2026, 10, 1): lambda p, rec, adj: v2.create_correction(ALL, {"employeeId": emp.id, "correctsPeriodId": sep.id,
                                                                          "amount": 5, "reason": "x"}),
        date(2026, 11, 1): lambda p, rec, adj: services.update_record(ALL, rec.id, {"oneOffItems": [{"label": "premiya", "amount": 2}]}),
        date(2026, 12, 1): lambda p, rec, adj: v2.cancel_adjustment(ALL, adj["id"]),
        date(2027, 1, 1): lambda p, rec, adj: v2.import_sales(ALL, SimpleUploadedFile("s.csv", sales, "text/csv"), {"dryRun": "0"}),
        date(2027, 2, 1): lambda p, rec, adj: _raw_line(rec.id),
    }
    for start, write in writers.items():
        p, rec, adj = ready[start]
        lines = rec.lines.count()
        freezer = _freeze_in_flight(p)
        try:                                                     # the freeze ends whatever happens: never a hung suite
            t, out = _start(lambda: write(p, rec, adj))
            time.sleep(0.8)
            waiting = t.is_alive()
            freezer.commit()
        finally:
            freezer.close()
        t.join(15)
        assert waiting, start                                    # it waited for the freeze's lock, not writing past it
        assert not t.is_alive()
        if start == date(2027, 1, 1):                            # sales of a month the freeze closed: kept out of it
            assert out["ok"]["saved"] is True and out["ok"]["closedMonths"] == ["2027-01"]
            assert not SalesFigure.objects.filter(month=date(2027, 1, 1)).exists()
        else:
            assert out.get("error") in ((409, "state"), (409, "integrity")), (start, out)
        assert PayrollRecord.objects.get(id=rec.id).lines.count() == lines, start
        assert PayrollAdjustment.objects.get(id=adj["id"]).status == "ACTIVE"
        assert PayrollPeriod.objects.get(id=p.id).status == "FROZEN"


# 22п ------------------------------------------------------------- two calculations at once never take one advance twice
@pytest.mark.django_db(transaction=True)
def test_a_calculation_waits_for_the_advance_another_one_is_taking():
    emp = person("emp-r2", "Avans", "Sinov")
    PayrollProfile.objects.create(employee=emp, base_salary=1_000_000 * SO_M)
    services.settings_row()
    oct_, nov = month(date(2026, 10, 1)), month(date(2026, 11, 1))
    adv = v2.create_advance(ALL, {"employeeId": emp.id, "principal": 300_000 * SO_M, "installment": 300_000 * SO_M, "startMonth": "2026-10"})
    other = _other_connection()                                  # October's calculation in flight: it holds the advance
    try:
        other.execute("SELECT id FROM hr_payroll_advance WHERE id = %s FOR UPDATE", (adv["id"],))
        other.execute("INSERT INTO hr_payroll_advance_repayment (advance_id, period_id, amount, created_at) VALUES (%s, %s, %s, now())",
                      (adv["id"], oct_.id, 300_000 * SO_M))
        t, out = _start(lambda: services.transition(nov.id, "calculate"))
        time.sleep(0.8)
        waiting = t.is_alive()
        other.commit()
    finally:
        other.close()
    t.join(15)
    assert waiting                                               # November waited for it ...
    assert "error" not in out, out
    taken = sum(r.amount for r in AdvanceRepayment.objects.filter(advance_id=adv["id"]))
    assert taken == 300_000 * SO_M                               # ... and takes nothing more: never above what was lent
    assert Advance.objects.get(id=adv["id"]).status == "CLOSED"


# 8 ---------------------------------------------------------------- the salary in force on the period's last day
def test_a_period_is_paid_at_the_salary_in_force_on_its_last_day(world):
    admin = Signed("admin1")
    nov, jan = month(date(2026, 11, 1)), month(date(2027, 1, 1))
    old = PayrollProfile.objects.get(employee=world.bobur).base_salary
    r = admin.post(f"payroll/employees/{world.bobur.legacy_id}/profile",
                   {"baseSalary": 9_000_000 * SO_M, "salaryEffectiveFrom": "2027-01-01", "salaryReason": "yanvardan"})
    assert r.status_code == 200 and r.json()["baseSalary"] == 9_000_000 * SO_M
    for p in (nov, jan):
        services.transition(p.id, "calculate")
    assert PayrollRecord.objects.get(period=nov, employee=world.bobur).base_salary == old          # not the January salary
    assert PayrollRecord.objects.get(period=jan, employee=world.bobur).base_salary == 9_000_000 * SO_M
    # dated inside November: November at it; January keeps the raise planned for it
    assert admin.post(f"payroll/employees/{world.bobur.id}/profile",
                      {"baseSalary": 6_000_000 * SO_M, "salaryEffectiveFrom": "2026-11-20"}).status_code == 200
    assert (reasons(nov), reasons(jan)) == (["salary"], ["salary"])
    assert SalaryChange.objects.get(employee=world.bobur, effective_from=date(2026, 11, 20)).old_amount == old
    for p in (nov, jan):
        services.transition(p.id, "calculate")
    assert PayrollRecord.objects.get(period=nov, employee=world.bobur).base_salary == 6_000_000 * SO_M
    assert PayrollRecord.objects.get(period=jan, employee=world.bobur).base_salary == 9_000_000 * SO_M
    # the first salary of someone new is theirs from the start: the open October pays it
    yangi = person("emp-t09", "Yangi", "Xodim")
    oct_ = month(date(2026, 10, 1))
    assert admin.post(f"payroll/employees/{yangi.id}/profile", {"baseSalary": 3_000_000 * SO_M}).status_code == 200
    services.transition(oct_.id, "calculate")
    assert PayrollRecord.objects.get(period=oct_, employee=yangi).base_salary == 3_000_000 * SO_M


# 12 ---------------------------------------------------------------- cancelling takes the rights of making it
def test_cancelling_takes_the_rights_of_making_it(world):
    oct_ = month(date(2026, 10, 1))
    admin, lead = Signed("admin1"), Signed("rahbar")
    corr = admin.post("payroll/corrections", {"employeeId": world.aziza.id, "correctsPeriodId": world.sep.id,
                                             "amount": -400_000 * SO_M, "reason": "sentyabrda ortiqcha"})
    assert corr.status_code == 201
    assert lead.post(f"payroll/adjustments/{corr.json()['id']}/cancel").status_code == 403         # a correction: admins
    only_admins = v2.save_type({"kind": "FINE", "labelUz": "Intizom", "method": "FIXED", "amount": 1_000_000 * SO_M,
                                "allowedRoles": ["pay_admin"]})
    fine = admin.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": oct_.id, "typeId": only_admins["id"]})
    assert fine.status_code == 201
    assert lead.post(f"payroll/adjustments/{fine.json()['id']}/cancel").status_code == 403         # the role it names
    typed = lead.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": oct_.id, "kind": "FINE",
                                             "amount": 1_000_000 * SO_M, "reason": "Intizom"})
    assert typed.status_code == 403                                                                 # not around the catalog
    open_fine = v2.save_type({"kind": "FINE", "labelUz": "Kechikish", "method": "FIXED", "amount": 50_000 * SO_M})
    mine = lead.post("payroll/adjustments", {"employeeId": world.aziza.id, "periodId": oct_.id, "typeId": open_fine["id"]})
    assert mine.status_code == 201 and lead.post(f"payroll/adjustments/{mine.json()['id']}/cancel").status_code == 200
    for made in (corr, fine):
        assert admin.post(f"payroll/adjustments/{made.json()['id']}/cancel").status_code == 200
    assert {a.status for a in PayrollAdjustment.objects.filter(period=oct_)} == {"CANCELLED"}


# 19 ---------------------------------------------------------------- "150.000" is 150 000, and what is unclear is shown, not guessed
@pytest.mark.parametrize("cell,value", [
    ("150.000", 150_000), ("150,000", 150_000), ("1.250.000", 1_250_000), ("1,250,000", 1_250_000), ("1 250 000", 1_250_000),
    ("12500,5", Decimal("12500.5")), ("12 500,50", Decimal("12500.50")), ("1,250.50", Decimal("1250.50")),
    ("1.250,50", Decimal("1250.50")), ("15 000 so'm", 15_000), ("(300)", -300), ("−2.000", -2_000), (".5", Decimal("0.5")),
    (150_000, 150_000), (1250.5, Decimal("1250.5")), ("", None), (None, None)])     # "abc": shown, not skipped (fix2 P7)
def test_a_sales_amount_is_read_exactly(cell, value):
    assert v2.sales_decimal(cell) == (None if value is None else Decimal(value))


@pytest.mark.parametrize("cell", ["0.500", "1500.000", "1.25.000", "12.3456", "1,250.500", "150.", "1.250,5.0", "abc"])
def test_an_amount_that_reads_two_ways_is_never_guessed(cell):
    with pytest.raises(v2.Ambiguous):
        v2.sales_decimal(cell)


def test_the_sales_import_reads_thousands_and_refuses_to_save_an_unclear_row(world):
    month(date(2026, 11, 1))
    admin = Signed("admin1")
    data = "Sotuvchi,Summa,Sana\nAziza Sinov,150.000,2026-11-10\nBobur Sinov,\"1.250.000\",2026-11-11\n".encode()
    body = admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="0").json()
    assert body["saved"] is True and body["badRows"] == []
    assert {m["employeeId"]: m["amount"] for m in body["matched"]} == {world.aziza.id: 150_000 * SO_M, world.bobur.id: 1_250_000 * SO_M}
    data = "Sotuvchi,Summa,Sana\nAziza Sinov,200.000,2026-11-10\nBobur Sinov,0.500,2026-11-11\n".encode()
    body = admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="1").json()
    assert body["badRows"] == [{"row": 3, "seller": "Bobur Sinov", "value": "0.500", "reason": "ambiguous"}] and body["badRowsCount"] == 1
    r = admin.upload("payroll/sales/import", data, "savdo.csv", dryRun="0")
    assert (r.status_code, r.json()["fields"]) == (400, {"file": "bad_rows"})
    assert SalesFigure.objects.get(employee=world.aziza, month=date(2026, 11, 1)).amount == 150_000 * SO_M    # nothing saved


# 21 ---------------------------------------------------------------- never one's own salary or record
def test_nobody_changes_their_own_salary_or_record_and_a_manager_only_a_direct_reports(world):
    admin, lead = Signed("admin1"), Signed("rahbar")
    salary = PayrollProfile.objects.get(employee=world.hr).base_salary
    r = admin.post(f"payroll/employees/{world.hr.legacy_id}/profile", {"baseSalary": 99_000_000 * SO_M, "salaryReason": "oʻzim"})
    assert (r.status_code, r.json()["code"]) == (403, "forbidden")
    assert PayrollProfile.objects.get(employee=world.hr).base_salary == salary
    deep = person("emp-t05", "Dilnoza", "Chuqur", manager=world.aziza)
    PayrollProfile.objects.create(employee=deep, base_salary=3_000_000 * SO_M)
    nov = month(date(2026, 11, 1))
    services.transition(nov.id, "calculate")
    own = PayrollRecord.objects.get(period=nov, employee=world.hr)
    assert admin.post(f"payroll/records/{own.id}", {"oneOffItems": [{"label": "mukofot", "amount": 50_000_000 * SO_M}]}).status_code == 403
    assert PayrollRecord.objects.get(id=own.id).net == own.net
    assert lead.post(f"payroll/employees/{world.lead.id}/profile", {"baseSalary": 1}).status_code == 403
    assert lead.post(f"payroll/employees/{deep.id}/profile", {"baseSalary": 1}).status_code == 403   # seen, not decided
    deep_rec = PayrollRecord.objects.get(period=nov, employee=deep)
    assert lead.post(f"payroll/records/{deep_rec.id}", {"oneOffItems": [{"label": "x", "amount": 1}]}).status_code == 403
    assert lead.post(f"payroll/employees/{world.aziza.id}/profile", {"dependents": []}).status_code == 200   # a direct report


# 22п --------------------------------------------------------------- the small ones
def test_the_sales_file_limit_is_the_same_on_the_page_and_the_server():
    mb = 1024 * 1024
    assert views_v2.SALES_UPLOAD_LIMIT // mb == 10
    page = (ROOT / "frontend/src/features/payroll/components/v2/sales-import.tsx").read_text()
    assert "maxSizeMb={10}" in page and "maxSizeMb={20}" not in page
    for lang, text in (("uz", "10 MB"), ("ru", "10 МБ")):
        hint = next(line for line in (ROOT / f"frontend/src/i18n/{lang}/payroll-v2.ts").read_text().splitlines()
                    if '"payrollV2.import.fileHint"' in line)
        assert text in hint, hint


def test_refused_finance_calls_fill_the_journal_at_most_five_a_minute(world, monkeypatch):
    views_v2._refusals.clear()
    monkeypatch.setenv(finance_mcp.ENV_VAR, TOKEN)
    monkeypatch.setattr(views_v2, "_minute", lambda: 1000)
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    for _ in range(8):
        assert mcp("x" + TOKEN[1:], call).status_code == 401
    assert finance_audit() == ["hr.finance_mcp.refused"] * views_v2.REFUSALS_PER_MINUTE
    monkeypatch.setattr(views_v2, "_minute", lambda: 1001)
    assert mcp(None, call).status_code == 401
    assert finance_audit()[-2:] == ["hr.finance_mcp.refused_more", "hr.finance_mcp.refused"]
    more = json.loads(AuditEntry.objects.get(kind="hr.finance_mcp.refused_more").detail)
    assert more["count"] == 3 and TOKEN[1:] not in json.dumps(more)
    assert mcp(TOKEN, call).status_code == 200                   # the right token is never held back


def test_the_sales_percent_is_one_component(world):
    retail_rules()
    admin = Signed("admin1")
    r = admin.post("payroll/settings", {"components": [{"key": "sales_2", "label": "Ikkinchi foiz", "kind": "EARNING",
                                                         "method": "SALES_PERCENT", "percent": "3"}]})
    assert (r.status_code, r.json()["fields"]) == (400, {"components.method": "sales_percent"})
    assert PayrollComponent.objects.filter(method="SALES_PERCENT").count() == 1
    # two already in the database (made before this rule): the first by position is paid, once
    PayrollComponent.objects.create(key="sales_old", label="Eski foiz", kind="EARNING", method="SALES_PERCENT", percent=3, position=99)
    nov = month(date(2026, 11, 1))
    SalesFigure.objects.create(employee=world.aziza, month=date(2026, 11, 1), amount=10_000_000 * SO_M)
    services.transition(nov.id, "calculate")
    rec = PayrollRecord.objects.get(period=nov, employee=world.aziza)
    assert rec.lines.filter(category="COMMISSION").count() == 1 and lines_of(rec)["COMMISSION"] == 300_000 * SO_M


def test_nothing_is_added_for_someone_the_calculation_does_not_pay(world):
    month(date(2026, 11, 1))
    gone = person("emp-t08", "Ketgan", "Xodim")
    gone.status = "INACTIVE"
    gone.save()
    admin = Signed("admin1")
    nov = PayrollPeriod.objects.get(period_start=date(2026, 11, 1))
    for path, body in (("payroll/adjustments", {"periodId": nov.id, "kind": "FINE", "amount": 100, "reason": "x"}),
                       ("payroll/corrections", {"correctsPeriodId": world.sep.id, "amount": 100, "reason": "x"}),
                       ("payroll/advances", {"principal": 100, "installment": 100, "startMonth": "2026-11"})):
        r = admin.post(path, {**body, "employeeId": gone.id})
        assert (r.status_code, r.json()["code"]) == (409, "not_paid"), path
    assert not PayrollAdjustment.objects.filter(employee=gone).exists() and not Advance.objects.filter(employee=gone).exists()


# 22п: the way back before 0005 -------------------------------------------------------------------------------------
@pytest.mark.django_db(transaction=True)
def test_going_back_before_payroll_v2_is_refused_clearly_over_its_data_and_works_without_it():
    from django.db.migrations.exceptions import IrreversibleError
    from django.db.migrations.executor import MigrationExecutor

    def executor():
        ex = MigrationExecutor(connection)
        ex.loader.build_graph()
        return ex
    old = [("hr", "0004_workspace")]
    leaf = executor().loader.graph.leaf_nodes()                   # every app's: whatever went back with hr comes forward
    try:
        executor().migrate(old)                                  # without v2 rows: back, then forward again
        executor().migrate(leaf)
        emp = person("emp-m1", "Migratsiya", "Sinov")
        p = month(date(2026, 10, 1))
        rec = PayrollRecord.objects.create(period=p, employee=emp)
        with connection.cursor() as c:
            c.execute("INSERT INTO hr_payroll_record_line (record_id, category, label, amount, minutes, overtime_type, position,"
                      " label_ru, reason, reason_ru) VALUES (%s, 'COMMISSION', 'x', 1, 0, '', 0, '', '', '')", [rec.id])
        with pytest.raises(IrreversibleError) as refused:
            executor().migrate(old)
        assert "payroll v2 data (1 payroll lines" in str(refused.value) and "hrapp backup restore" in str(refused.value)
        with connection.cursor() as c:                           # 0005 itself untouched: its tables and triggers stay
            c.execute("SELECT count(*) FROM hr_payroll_record_line WHERE category = 'COMMISSION'")
            assert c.fetchone()[0] == 1
    finally:
        executor().migrate(leaf)
