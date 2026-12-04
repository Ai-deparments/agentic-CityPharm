from django.contrib import admin

from agentco.apps.core.backoffice import ReadOnlyAdmin

from .models import Participant, ParticipantIdentity, TelegramContact


@admin.register(Participant)
class ParticipantAdmin(ReadOnlyAdmin):
    list_display = ("display_name", "kind", "member_name", "created_at")
    list_filter = ("kind",)
    search_fields = ("display_name", "member_name")


@admin.register(ParticipantIdentity)
class ParticipantIdentityAdmin(ReadOnlyAdmin):
    list_display = ("participant", "channel", "external_id", "username", "created_at")
    list_filter = ("channel",)
    search_fields = ("external_id", "username", "participant__display_name")
    list_select_related = ("participant",)


@admin.register(TelegramContact)
class TelegramContactAdmin(ReadOnlyAdmin):
    list_display = ("telegram_id", "username", "first_name", "last_name", "front", "messages", "last_seen", "hidden_at")
    list_filter = ("front",)
    search_fields = ("username", "first_name", "last_name")
    ordering = ("-last_seen",)
