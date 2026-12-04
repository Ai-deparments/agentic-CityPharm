from django.contrib import admin

from agentco.apps.core.backoffice import ReadOnlyAdmin

from .models import SellerChannel, SellerCustomer, SellerOrder


@admin.register(SellerCustomer)
class SellerCustomerAdmin(ReadOnlyAdmin):
    list_display = ("id", "channel", "brand", "name", "username", "source", "stage", "heat", "updated_at")
    list_filter = ("channel", "brand", "stage")


@admin.register(SellerOrder)
class SellerOrderAdmin(ReadOnlyAdmin):
    list_display = ("id", "kind", "status", "customer", "summary", "created_at")
    list_filter = ("kind", "status")


@admin.register(SellerChannel)
class SellerChannelAdmin(ReadOnlyAdmin):
    list_display = ("channel", "ai_off", "off_by", "off_at")
