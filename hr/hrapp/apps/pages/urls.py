"""Every address of the web pages: the HR cabinet (/hr), its sign-in page (/login), the HR bot's Mini App (/tma) and
their files. The API is /api/auth/ (accounts), /api/hr/ (the HR module) and /api/staff (the staff list); an address not listed answers 404."""

from django.urls import path, re_path

from .views import pages, staff

urlpatterns = [
    path("", pages.home),
    # the HR pages (hrapp/apps/hr): one client-routed app, gated by hr.pages
    path("hr", pages.hr_page),
    re_path(r"^hr/(?P<rest>.*)$", pages.hr_page),
    # the HR bot's Telegram Mini App (tma/, built into static/app/tma): open to load, its API checks who
    path("tma", pages.tma_page),
    re_path(r"^tma/(?P<rest>.*)$", pages.tma_page),
    path("login", pages.login_page),
    path("login/", pages.login_page),
    path("static/<path:name>", pages.static),
    path("brand/logo", pages.brand_logo),
    path("brand/photo", pages.brand_photo),
    # the staff list behind an employee's Telegram access (the bots' people): staff.view to read, staff.manage to change
    path("api/staff", staff.overview),
    re_path(r"^api/staff/(?P<action>add|change|leave|back|invite|unbind|hours_cancel)$", staff.change),
    re_path(r"^api/staff/branches/(?P<action>add|change|remove)$", staff.branch),
    re_path(r"^api/staff/import/(?P<action>preview|apply)$", staff.upload),
]
