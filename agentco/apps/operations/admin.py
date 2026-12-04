from datetime import datetime, timezone

from django.contrib import admin

from agentco.apps.core.backoffice import BigTableAdmin, ReadOnlyAdmin

from .models import Approval, AuditEntry, Followup, Invite, Memory, ScheduleRun, Switch, UsageRecord


def _when(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if ts else "—"


@admin.register(AuditEntry)
class AuditEntryAdmin(BigTableAdmin):
    list_display = ("id", "when", "agent", "kind", "run_id")

    @admin.display(description="time (UTC)", ordering="ts")
    def when(self, obj):
        return _when(obj.ts)


@admin.register(Approval)
class ApprovalAdmin(ReadOnlyAdmin):
    list_display = ("id", "when", "agent", "approver", "action", "amount_uzs", "status", "decided_by")
    list_filter = ("status", "approver")

    @admin.display(description="time (UTC)", ordering="ts")
    def when(self, obj):
        return _when(obj.ts)


@admin.register(UsageRecord)
class UsageRecordAdmin(BigTableAdmin):
    list_display = ("id", "day", "agent", "model", "input_tokens", "output_tokens", "cost_usd", "run_id")


@admin.register(Memory)
class MemoryAdmin(ReadOnlyAdmin):
    list_display = ("id", "agent", "department", "text")
    list_filter = ("department",)


@admin.register(Followup)
class FollowupAdmin(ReadOnlyAdmin):
    list_display = ("id", "agent", "due", "task", "done")
    list_filter = ("done",)


@admin.register(ScheduleRun)
class ScheduleRunAdmin(ReadOnlyAdmin):
    list_display = ("key", "last_run")


@admin.register(Switch)
class SwitchAdmin(ReadOnlyAdmin):
    list_display = ("name", "active", "changed_by", "changed_at")


@admin.register(Invite)
class InviteAdmin(ReadOnlyAdmin):
    list_display = ("name", "role", "expires_at", "used_by")
    list_display_links = None              # the code is the link's secret and the row's key: never in a page or an address
    exclude = ("code",)

    @admin.display(description="expires (UTC)", ordering="expires")
    def expires_at(self, obj):
        return _when(obj.expires)
