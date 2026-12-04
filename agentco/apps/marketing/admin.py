from django.contrib import admin

from agentco.apps.core.backoffice import ReadOnlyAdmin

from .models import (MarketingAdDay, MarketingCampaign, MarketingDay, MarketingPost, MarketingStory, MarketingSync,
                     MarketingThread)


@admin.register(MarketingDay)
class MarketingDayAdmin(ReadOnlyAdmin):
    list_display = ("brand", "day", "account", "followers", "reach", "read_at")
    list_filter = ("brand",)


@admin.register(MarketingPost)
class MarketingPostAdmin(ReadOnlyAdmin):
    list_display = ("brand", "posted_at", "kind", "reach", "shares", "saves", "score")
    list_filter = ("brand", "kind")


@admin.register(MarketingStory)
class MarketingStoryAdmin(ReadOnlyAdmin):
    list_display = ("brand", "posted_at", "kind", "reach", "views", "replies", "profile_visits")
    list_filter = ("brand", "kind")


@admin.register(MarketingThread)
class MarketingThreadAdmin(ReadOnlyAdmin):
    list_display = ("brand", "ref", "last_at", "waiting", "window_open")
    list_filter = ("brand", "waiting")


@admin.register(MarketingAdDay)
class MarketingAdDayAdmin(ReadOnlyAdmin):
    list_display = ("brand", "day", "currency", "spend", "clicks", "leads", "conversations")
    list_filter = ("brand",)


@admin.register(MarketingCampaign)
class MarketingCampaignAdmin(ReadOnlyAdmin):
    list_display = ("brand", "name", "status", "spend", "results", "leads", "conversations", "read_at")
    list_filter = ("brand", "status")


@admin.register(MarketingSync)
class MarketingSyncAdmin(ReadOnlyAdmin):
    list_display = ("source", "last_ok_at", "ok", "error")
