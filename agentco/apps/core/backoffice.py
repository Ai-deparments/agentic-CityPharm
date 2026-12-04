"""The Django admin as the company's back office (/admin/): every table, read-only, for web accounts with the
permission `backoffice.view` (the owner has it). Changes go through the pages and commands that check and audit them;
nothing is ever deleted from here — people's messages above all (decisions/009). Signing in is the platform's own
page (/login), with its lock after wrong passwords and its audit; Django's admin login form is not used."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote

from django.contrib import admin
from django.contrib.admin.apps import AdminConfig
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponseRedirect
from django.utils.functional import cached_property

COUNT_CAP = 10_000          # a big table's pages are counted up to here, never in full


class BackOffice(admin.AdminSite):
    site_header = "Agent Company · back office"
    site_title = "Back office"
    index_title = "Every table, read-only"

    def has_permission(self, request: HttpRequest) -> bool:
        user = request.user
        return bool(user.is_active and user.is_staff)

    def login(self, request: HttpRequest, extra_context: Optional[dict] = None) -> HttpResponseRedirect:
        target = request.GET.get("next") or "/admin/"
        if not target.startswith("/") or target.startswith("//"):
            target = "/admin/"
        return HttpResponseRedirect(f"/login?next={quote(target, safe='/')}")


class BackOfficeConfig(AdminConfig):
    default_site = "agentco.apps.core.backoffice.BackOffice"


class ReadOnlyAdmin(admin.ModelAdmin):
    """A table in the back office: listed, searched and opened; never added to, changed or deleted from."""

    actions = None

    def has_add_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_view_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return bool(request.user.is_active and request.user.has_perm("backoffice.view"))


class CappedPaginator(Paginator):
    """Counts at most COUNT_CAP + 1 rows (`SELECT count(*) FROM (… LIMIT n)`): a full count(*) of millions of messages
    would read the whole table on every page. Pages past the cap are reached through the filters."""

    @cached_property
    def count(self) -> int:
        return self.object_list[:COUNT_CAP + 1].count()


class BigTableAdmin(ReadOnlyAdmin):
    """A table that grows without bound (messages, runs, audit, usage): newest first by its key, counted only up to a
    cap, and only filters that need no scan of the table (fields with fixed choices, dates through an index). Every
    query on it goes through an index, as everywhere else (decisions/002, 008)."""

    paginator = CappedPaginator
    show_full_result_count = False

