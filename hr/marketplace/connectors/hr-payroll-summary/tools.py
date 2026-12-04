"""HR module — payroll summary: answers the payroll_summary contract (marketplace/capabilities/payroll_summary.yaml)
from the HR module's own payroll tables in the company's database, only through hrapp/apps/hr/agents/data.py
(docs/integration/SECURITY_PLAN.md §4).

HR_PAYROLL_SUMMARY_MODE=mock   the contract's demo answers, marked "demo": true.
HR_PAYROLL_SUMMARY_MODE=real   the company's own tables: the engine binds this connector to the company's database
                               (bind). Outside the running company, or while the HR module's payroll tables are not
                               there: "unavailable", saying what is missing — never demo data.

An agent reads totals only, summed in the database: a period's gross and net, the people paid, and the same per
department. No row is about fewer than 3 people (smaller departments are shown together; a period with fewer than 3
people paid is withheld), so never one person's pay — and never a bank account, a card or a payslip. It only reads.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from hrapp import contracts
from hrapp.apps.hr.agents import data

MODE = os.environ.get("HR_PAYROLL_SUMMARY_MODE", "mock")


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database."""
    data.bind(store)


def _period(value: Any) -> Optional[str]:
    """"" (the latest), "YYYY-MM" or "YYYY-MM-DD"; None = not one of them."""
    from datetime import date
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        date.fromisoformat(text + "-01" if len(text) == 7 else text)
    except ValueError:
        return None
    return text


def payroll_period_totals(period: Optional[str] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("payroll_summary", "payroll_period_totals")
    which = _period(period)
    if which is None:
        return {"error": "period is YYYY-MM or YYYY-MM-DD (empty = the latest period)"}
    return data.answer(["payroll"], data.payroll_period_totals, which)


def headcount_cost_by_department(period: Optional[str] = None) -> Dict[str, Any]:
    if MODE == "mock":
        return contracts.demo("payroll_summary", "headcount_cost_by_department")
    which = _period(period)
    if which is None:
        return {"error": "period is YYYY-MM or YYYY-MM-DD (empty = the latest period)"}
    return data.answer(["payroll"], data.headcount_cost_by_department, which)


TOOLS = {"payroll_period_totals": payroll_period_totals, "headcount_cost_by_department": headcount_cost_by_department}
