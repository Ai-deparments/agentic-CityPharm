from django.contrib import admin
from django.contrib.postgres.search import SearchQuery

from agentco.apps.core.backoffice import BigTableAdmin, ReadOnlyAdmin

from .models import Chat, Conversation, InboxItem, Message, Run


@admin.register(Chat)
class ChatAdmin(ReadOnlyAdmin):
    list_display = ("id", "front", "kind", "title", "external_id", "created_at")
    list_filter = ("front", "kind")
    search_fields = ("title", "external_id")


@admin.register(Conversation)
class ConversationAdmin(BigTableAdmin):
    list_display = ("id", "chat", "agent", "created_at", "context_from")
    list_select_related = ("chat",)
    raw_id_fields = ("chat",)


@admin.register(Run)
class RunAdmin(BigTableAdmin):
    list_display = ("id", "agent", "kind", "status", "started_at", "finished_at", "steps", "cost_usd")
    list_filter = ("kind", "status", ("started_at", admin.DateFieldListFilter))     # runs_started
    raw_id_fields = ("parent", "root", "conversation")


@admin.register(Message)
class MessageAdmin(BigTableAdmin):
    list_display = ("id", "created_at", "direction", "status", "participant", "conversation", "short_body")
    list_filter = ("direction", "status", ("created_at", admin.DateFieldListFilter))   # messages_created
    search_fields = ("body",)
    exclude = ("search",)
    raw_id_fields = ("conversation", "participant", "run")
    list_select_related = ("participant", "conversation__chat")

    def get_search_results(self, request, queryset, search_term):
        """Words through the full-text index (messages_search), never a scan of every message."""
        if not search_term.strip():
            return queryset, False
        return queryset.filter(search=SearchQuery(search_term, config="simple", search_type="plain")), False

    @admin.display(description="message")
    def short_body(self, obj: Message) -> str:
        return obj.body if len(obj.body) <= 120 else obj.body[:117] + "…"


@admin.register(InboxItem)
class InboxItemAdmin(ReadOnlyAdmin):
    list_display = ("id", "front", "key", "status", "attempts", "received_at", "finished_at")
    list_filter = ("front", "status")
    raw_id_fields = ("reply",)
