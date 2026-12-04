"""Which view answers which address. Each app lists its own (hrapp/apps/<app>/urls.py); this file only mounts them.

    /admin/        the back office: every table, read-only, for accounts with `backoffice.view` (hrapp/apps/*/admin.py)
    /api/auth/     signing in, web accounts and their roles (hrapp/apps/accounts/urls.py)
    /api/hr/       the HR module's API (hrapp/apps/hr/api.py)
    /oauth/hh/callback     hh.uz sends the employer back after «hh.uz ulash» (hrapp/hh/web.py)
    /api/webhook/timepay   TimePay's turnstile passes (hrapp/apps/hr/attendance/timepay.py): no session, its own token
    the rest       the HR pages (/hr), the Mini App (/tma), the sign-in page, staff's API, the logo
                   (hrapp/apps/pages/urls.py)

Anything else answers 404 as JSON, as the pages expect.
"""

from django.contrib import admin
from django.urls import include, path

from hrapp.apps.hr.attendance import timepay
from hrapp.hh import web as hh_web

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("hrapp.apps.accounts.urls")),
    path("api/hr/", include("hrapp.apps.hr.api")),
    path("api/webhook/timepay", timepay.webhook),
    path("oauth/hh/callback", hh_web.callback),     # hh sends the employer back here (hrapp/hh/web.py)
    path("", include("hrapp.apps.pages.urls")),
]

handler404 = "hrapp.apps.core.http.not_found"
handler500 = "hrapp.apps.core.http.server_error"
