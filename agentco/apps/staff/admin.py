from django.contrib import admin

from agentco.apps.core.backoffice import ReadOnlyAdmin

from .models import Employee, EmployeeHours


@admin.register(Employee)
class EmployeeAdmin(ReadOnlyAdmin):
    list_display = ("full_name", "position", "department", "branch", "status", "bound", "start_date", "updated_at")
    list_filter = ("status", "branch", "department")
    search_fields = ("full_name", "position")
    ordering = ("status", "full_name")
    exclude = ("invite_token_hash",)       # the link's secret (its hash): never in a page

    @admin.display(description="Telegram", boolean=True)
    def bound(self, obj):
        return obj.telegram_id is not None


@admin.register(EmployeeHours)
class EmployeeHoursAdmin(ReadOnlyAdmin):
    list_display = ("employee", "valid_from", "start_time", "end_time", "days_off", "changed_by", "changed_at")
    search_fields = ("employee__full_name",)
    ordering = ("employee__full_name", "-valid_from")
