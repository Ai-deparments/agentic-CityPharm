from django.contrib import admin
from django.contrib.auth.models import Group

from agentco.apps.core.backoffice import ReadOnlyAdmin

from .models import Role, WebSession, WebUser

admin.site.unregister(Group)               # roles are the platform's own (web_roles), not Django's groups


@admin.register(WebUser)
class WebUserAdmin(ReadOnlyAdmin):
    list_display = ("username", "display_name", "email", "status", "role_keys", "last_login", "locked_until")
    list_filter = ("status",)
    search_fields = ("username", "display_name", "email")
    exclude = ("password",)                # a hash, but still nobody's business

    @admin.display(description="roles")
    def role_keys(self, obj: WebUser) -> str:
        return ", ".join(obj.roles())


@admin.register(Role)
class RoleAdmin(ReadOnlyAdmin):
    list_display = ("key", "name", "builtin", "granted")

    @admin.display(description="permissions")
    def granted(self, obj: Role) -> str:
        return ", ".join(obj.permissions())


@admin.register(WebSession)
class WebSessionAdmin(ReadOnlyAdmin):
    list_display = ("id", "realm", "user", "ip", "created_at", "last_seen_at", "expires_at", "revoked_at")
    list_filter = ("realm",)
    exclude = ("token_hash", "data")       # the key's hash and the CSRF secret stay out of every page
    list_select_related = ("user",)
