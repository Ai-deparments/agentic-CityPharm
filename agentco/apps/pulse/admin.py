from django.contrib import admin

from agentco.apps.core.backoffice import ReadOnlyAdmin

from .models import PulseLayout, PulseReading


@admin.register(PulseReading)
class PulseReadingAdmin(ReadOnlyAdmin):
    list_display = ("block", "at", "value", "error", "close_of")
    list_filter = ("block",)


@admin.register(PulseLayout)
class PulseLayoutAdmin(ReadOnlyAdmin):
    list_display = ("user", "changed_at")
