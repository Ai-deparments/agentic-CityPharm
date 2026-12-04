# URL patterns of the attendance module, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import tma, views

urlpatterns = [
    path("attendance/records", views.records),
    path("attendance/records/<str:record_id>/paid-time", views.paid_time),
    path("attendance/summary", views.summary),
    path("attendance/employees", views.employees),
    path("attendance/employees/<str:employee_id>/approve", views.approve),
    path("attendance/clock", views.clock),
    path("attendance/clock/in", views.clock_in),
    path("attendance/clock/out", views.clock_out),
    path("attendance/settings", views.settings),
    path("attendance/locations", views.locations),
    path("attendance/locations/<str:location_id>", views.location),
    path("attendance/locations/<str:location_id>/<str:action>", views.location),
    path("attendance/qr", views.qr),
    path("attendance/photos/<str:session_id>/<str:side>", views.photo),
    path("attendance/shift", views.shift),
    # the HR bot's Mini App (tma.py): its own identity (Telegram initData), never the web session
    path("tma/me", tma.me),
    path("tma/today", tma.today),
    path("tma/checkin", tma.check_in),
    path("tma/checkout", tma.check_out),
    path("tma/photo/<str:session_id>/<str:side>", tma.photo),
    path("tma/month", tma.month),
    path("tma/requests", tma.requests),
    path("tma/corrections", tma.corrections),
    path("tma/hr/today", tma.hr_today),
    path("tma/hr/month", tma.hr_month),
    path("tma/hr/corrections", tma.hr_corrections),
    path("tma/hr/corrections/<str:correction_id>/<str:action>", tma.hr_decide),
]
