# URL patterns of the time_off module, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import tma, views

urlpatterns = [
    path("time-off/requests", views.requests),
    path("time-off/requests/create", views.create_request),
    path("time-off/requests/bulk-approve", views.bulk_approve),
    path("time-off/requests/bulk-reject", views.bulk_reject),
    path("time-off/requests/calendar", views.calendar),
    path("time-off/requests/<int:request_id>", views.request_detail),
    path("time-off/requests/<int:request_id>/update", views.update_request),
    path("time-off/requests/<int:request_id>/approve", views.approve),
    path("time-off/requests/<int:request_id>/reject", views.reject),
    path("time-off/requests/<int:request_id>/cancel", views.cancel),
    path("time-off/requests/<int:request_id>/delete", views.delete_request),
    path("time-off/requests/<int:request_id>/history", views.request_history),
    path("time-off/balances", views.balances),
    path("time-off/balance-events", views.balance_events),
    path("time-off/types", views.types),
    path("time-off/types/create", views.create_type),
    path("time-off/types/<str:type_id>/update", views.update_type),
    path("time-off/types/<str:type_id>/delete", views.delete_type),
    path("time-off/policies", views.policies),
    path("time-off/policies/create", views.create_policy),
    path("time-off/policies/<str:policy_id>/update", views.update_policy),
    path("time-off/policies/<str:policy_id>/delete", views.delete_policy),
    path("time-off/holidays", views.holidays),
    path("time-off/holidays/create", views.create_holiday),
    path("time-off/holidays/<str:holiday_id>/update", views.update_holiday),
    path("time-off/holidays/<str:holiday_id>/delete", views.delete_holiday),
    # the HR bot's Mini App (tma.py): its own identity (Telegram initData), never the web session
    path("tma/leave", tma.leave),
    path("tma/leave/<int:request_id>/cancel", tma.cancel),
    path("tma/hr/leave", tma.hr_leave),
    path("tma/hr/leave/<int:request_id>/<str:action>", tma.hr_decide),
]
