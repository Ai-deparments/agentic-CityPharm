# URL patterns of the payroll module, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views, views_sheet, views_v2

urlpatterns = [
    path("payroll", views.payroll_list),
    # the month's sheet (owner 20.11): every employee, own columns, bonuses, closing, the archive's edit requests
    path("payroll/sheet", views_sheet.sheet_view),
    path("payroll/sheet/export", views_sheet.export),
    path("payroll/sheet/config", views_sheet.config),
    path("payroll/sheet/formula-check", views_sheet.formula_check),
    path("payroll/sheet/bonus", views_sheet.bonus),
    path("payroll/sheet/bonus/<int:bonus_id>/cancel", views_sheet.bonus_cancel),
    path("payroll/sheet/cell", views_sheet.cell),
    path("payroll/sheet/cards-import", views_sheet.cards_import),
    path("payroll/sheet/close-preview", views_sheet.close_preview),
    path("payroll/sheet/close", views_sheet.close),
    path("payroll/sheet/months", views_sheet.months),
    path("payroll/sheet/requests", views_sheet.requests),
    path("payroll/sheet/requests/<int:request_id>/decide", views_sheet.decide),
    path("payroll/sheet/finish", views_sheet.finish),
    path("payroll/sheet/changes", views_sheet.changes),
    path("payroll/export", views.payroll_export),
    path("payroll/settings", views.settings),
    path("payroll/pay-cycles", views.pay_cycles),
    path("payroll/pay-cycles/<int:cycle_id>", views.pay_cycle),
    path("payroll/pay-cycles/<int:cycle_id>/delete", views.pay_cycle_delete),
    path("payroll/periods", views.periods),
    path("payroll/periods/<int:period_id>/summary", views_v2.period_summary),     # v2: before the action route that would take "summary"
    path("payroll/periods/<int:period_id>/delete", views.period_delete),           # 18.11: a mistyped open period (P8)
    path("payroll/periods/<int:period_id>/<str:action>", views.period_action),     # calculate | freeze | mark-paid
    path("payroll/records", views.records),
    path("payroll/records/<int:record_id>", views.record),
    path("payroll/employees/<str:ref>", views.employee_detail),
    path("payroll/employees/<str:ref>/profile", views.employee_profile),
    path("payroll/employees/<str:ref>/bank", views.employee_bank),
    path("payslips", views.payslips),
    path("payslips/years", views.payslip_years),
    path("payslips/<int:slip_id>", views.payslip),
    # payroll v2 (2026-11-17): fines catalog and events, corrections, advances and debts, sales, rules, archive, finance MCP
    path("payroll/adjustment-types", views_v2.adjustment_types),
    path("payroll/adjustment-types/<int:type_id>", views_v2.adjustment_type),
    path("payroll/adjustment-types/<int:type_id>/delete", views_v2.adjustment_type_delete),
    path("payroll/roles", views_v2.roles),
    path("payroll/people", views_v2.people),
    path("payroll/adjustments", views_v2.adjustments),
    path("payroll/adjustments/<int:adj_id>/cancel", views_v2.adjustment_cancel),
    path("payroll/corrections", views_v2.corrections),
    path("payroll/advances", views_v2.advances),
    path("payroll/advances/<int:adv_id>", views_v2.advance),
    path("payroll/advances/<int:adv_id>/cancel", views_v2.advance_cancel),
    path("payroll/sales/import", views_v2.sales_import),
    path("payroll/sales", views_v2.sales),
    path("payroll/rules", views_v2.rules),
    path("payroll/archive", views_v2.archive),
    path("payroll/archive/<int:period_id>", views_v2.archive_detail),
    path("payroll/archive/<int:period_id>/export", views_v2.archive_export),
    path("payroll/finance-mcp", views_v2.finance_mcp_state),
    path("payroll/finance-mcp/token", views_v2.finance_mcp_token),
    path("finance/mcp", views_v2.finance_mcp_endpoint),
]
