"""HR tables in the back office (/admin/, read-only like every table there: hrapp/apps/core/backoffice.py).

TimePay: who each turnstile user is and every pass, matched or not. A mapping is changed with the command that checks
it and rebuilds the days (`hrapp timepay link TIMEPAY_ID EMPLOYEE_ID`, `--nobody`, `auto`), never from here."""

from django.contrib import admin

from hrapp.apps.core.backoffice import BigTableAdmin, ReadOnlyAdmin

from .attendance.models import TimePayEvent, TimePayUser


@admin.register(TimePayUser)
class TimePayUserAdmin(ReadOnlyAdmin):
    list_display = ("timepay_id", "full_name", "employee", "matched_by", "updated_at")
    list_filter = ("matched_by",)
    search_fields = ("timepay_id", "full_name")


@admin.register(TimePayEvent)
class TimePayEventAdmin(BigTableAdmin):
    list_display = ("id", "work_date", "at", "direction", "timepay_id", "full_name", "employee", "branch_name", "via",
                    "reason")
    list_filter = ("via", "direction")
    date_hierarchy = "work_date"
    search_fields = ("timepay_id",)
