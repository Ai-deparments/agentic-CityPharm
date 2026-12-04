"""The payroll agents on the salary sheet (03.12, payroll/sheet_agent.py): payroll_status and the payroll_summary
contract read the sheet's months (the page's own figures), never a person; the HR bot's reminder to close last month
while it is open. Every person and number here is made up."""

from __future__ import annotations

import contextlib
import json
from datetime import date

import pytest

from hrapp.apps.hr.agents import data
from hrapp.apps.hr.payroll import agent, sheet, sheet_agent

from test_payroll_sheet import NOV, _fresh, world  # noqa: F401 (fixtures)

pytestmark = pytest.mark.django_db


class _Store:
    @contextlib.contextmanager
    def using(self):
        yield "default"


@pytest.fixture
def bound():
    data.bind(_Store())
    yield
    data.bind(None)


def _close(month=NOV):
    return sheet.close_month(month, {"confirm": sheet.MONTH_NAMES_UZ[month.month - 1], "acknowledged": True}, "test")


def test_payroll_status_reads_the_sheet_month_without_a_person(world):
    out = agent.payroll_status("2026-11")
    page = sheet.sheet(None, NOV)
    assert out["status"] == "open" and out["people"] == 4 and out["in_hand_total"] == page["totals"]["qolga"]
    assert out["attention"]["no_attendance"] == 2                        # Charos (none kept) and Doniyor (hired 16th)
    assert sum(d["employees"] for d in out["by_department"]) == 4
    assert "Anvar" not in json.dumps(out) and "Sinov" not in json.dumps(out)
    assert "to_close" in out
    _close()
    closed = agent.payroll_status("2026-11")
    assert closed["status"] == "closed" and closed["in_hand_total"] == page["totals"]["qolga"]
    overview = agent.payroll_status()
    assert overview["sheet_months"][0]["month"] == "2026-11" and overview["sheet_months"][0]["status"] == "closed"


def test_the_payroll_summary_contract_gives_a_closed_sheet_month_in_minor_units(world, bound):
    assert "error" in data.payroll_period_totals("2026-11")             # open: not a closed month, no older period
    _close()
    page = sheet.sheet(None, NOV)
    out = data.payroll_period_totals("2026-11")
    assert out["source"] == "salary sheet" and out["status"] == "closed" and out["employees"] == 4
    assert out["net_minor"] == page["totals"]["qolga"] * 100
    assert data.payroll_period_totals("")["period_start"] == "2026-11-01"   # the latest closed month
    cost = data.headcount_cost_by_department("2026-11")
    assert cost["total_minor"] == page["totals"]["qolga"] * 100
    assert all(d["employees"] >= 3 for d in cost["departments"])         # two departments of 2: shown together


def test_hr_is_reminded_to_close_last_month_only_while_it_is_open(world, monkeypatch):
    monkeypatch.setattr(sheet, "_today", lambda: date(2026, 12, 3))
    text = sheet_agent.close_reminder(date(2026, 12, 3), base="https://hr.example.uz")
    assert text.startswith("Noyabr 2026 ish haqi jadvali hali yopilmagan: 4 xodim.")
    assert "https://hr.example.uz/hr/payroll/employee?month=2026-11" in text and "soʻm" not in text
    ru = sheet_agent.close_reminder(date(2026, 12, 3), lang="ru")
    assert ru.startswith("Ведомость за Ноябрь 2026 ещё не закрыта")
    assert sheet_agent.close_reminder(date(2026, 12, 15)) is None       # after the 10th: no more
    _close()
    assert sheet_agent.close_reminder(date(2026, 12, 3)) is None
