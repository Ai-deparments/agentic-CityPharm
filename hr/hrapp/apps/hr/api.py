"""/api/hr/* — every module's urls, mounted by hrapp/config/urls.py (coordinator-owned)."""

from django.urls import include, path

urlpatterns = [
    path("", include("hrapp.apps.hr.auth.urls")),           # /api/hr/me, roles
    path("", include("hrapp.apps.hr.core_urls")),           # departments, offices, job titles, schedules, company
    path("", include("hrapp.apps.hr.employees.urls")),
    path("", include("hrapp.apps.hr.attendance.urls")),
    path("", include("hrapp.apps.hr.time_off.urls")),
    path("", include("hrapp.apps.hr.payroll.urls")),
    path("", include("hrapp.apps.hr.recruitment.urls")),
    path("", include("hrapp.apps.hr.documents.urls")),
    path("", include("hrapp.apps.hr.comms.urls")),
    path("", include("hrapp.apps.hr.workspace.urls")),
    path("", include("hrapp.apps.hr.materials.urls")),         # materials/* (each agent's own files)
    path("", include("hrapp.apps.hr.onboarding.urls")),        # lessons/* (onboarding lessons and their tests)
    path("", include("hrapp.apps.hr.reyting.urls")),           # reyting* (the employees' rating cards, read only)
    path("", include("hrapp.apps.hr.tuzilma.urls")),
    path("", include("hrapp.hh.web")),                         # hh, hh/keys, hh/start, hh/disconnect (Sozlamalar → hh.uz)           # tuzilma* (the org chart canvas, the Odoo import)
]
