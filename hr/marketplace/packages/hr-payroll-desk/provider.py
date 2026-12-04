"""The payroll desk (payroll v2, 2026-11-17): the HR payroll agent's tools over the HR module's payroll tables.

    payroll_status, payroll_adjustments   anonymized reads: periods, states, counts, the catalog's rules, totals over
                                          ≥ 3 people (hrapp/apps/hr/payroll/agent.py, decisions 017/018)
    payroll_calculate                     write + preview: DRAFT/CALCULATED → CALCULATED, only on a person's approval
    payroll_explain_payslip               one payslip, line by line, sent privately (app.tell) to the person who asked
                                          when their HR web account may see it; the model gets {sent, lines}

The logic is the HR module's own (hrapp/apps/hr/payroll/agent.py); this file only wires it to the engine: the
company's database (store.using: its connection goes back after each call), who asked (engine.asker), whether the call
runs on an approval (runtime/acting.py) and the private message (app.tell).
"""

from __future__ import annotations


def register(app):
    from hrapp.apps.hr.payroll import agent as desk
    from hrapp.runtime import acting

    def _lang(asker):
        lang = str((asker or {}).get("language") or getattr(app.engine, "lang", "") or "uz")
        return lang if lang in ("uz", "ru") else "uz"

    @app.tool("payroll_status")
    def payroll_status(period=None):
        with app.store.using():
            return desk.payroll_status(period)

    @app.tool("payroll_adjustments")
    def payroll_adjustments(period=None):
        with app.store.using():
            return desk.payroll_adjustments(period)

    @app.tool("payroll_calculate")
    def payroll_calculate(period, dry_run=False):
        with app.store.using():
            return desk.payroll_calculate(period, bool(dry_run), approved=lambda: bool((acting.current() or {}).get("approval")))

    @app.tool("payroll_explain_payslip")
    def payroll_explain_payslip(employee, period=None):
        asker = app.engine.asker()
        with app.store.using():
            return desk.payroll_explain_payslip(str(employee or ""), period, asker, lambda tid, text: app.tell(tid, text),
                                                lang=_lang(asker))
