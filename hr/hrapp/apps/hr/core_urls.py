# Core (organisation) endpoints — coordinator-owned; the views are hrapp/apps/hr/core_views.py.
from django.urls import path

from hrapp.apps.hr import core_views, grafik
from hrapp.apps.hr import bosh

urlpatterns = [
    path("company", core_views.company), path("company/change", core_views.company_change),
    path("departments", core_views.departments), path("departments/<str:action>", core_views.departments_act),
    path("offices", core_views.offices), path("offices/<str:action>", core_views.offices_act),
    path("offices/<int:pk>/media/<str:kind>", core_views.office_media),
    path("offices/<int:pk>/media/<str:kind>/upload", core_views.office_media_upload),
    path("offices/<int:pk>/media/<str:kind>/remove", core_views.office_media_remove),
    path("job-titles", core_views.job_titles), path("job-titles/<str:action>", core_views.job_titles_act),
    path("work-schedules", core_views.work_schedules), path("work-schedules/<str:action>", core_views.work_schedules_act),
    path("bosh", bosh.bosh),                               # the Home page as an HR lead's desk (bosh.py)
    path("home/<str:block>", core_views.home), path("reports/<str:name>", core_views.report),
    path("grafik/<str:block>", grafik.grafik),            # the web cabinet's charts (grafik.py)
]
