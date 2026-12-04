"""Which view answers which address. Each app lists its own (agentco/apps/<app>/urls.py); this file only mounts them.

    /admin/        the back office: every table, read-only, for accounts with `backoffice.view` (agentco/apps/*/admin.py)
    /api/auth/     signing in, web accounts and their roles (agentco/apps/accounts/urls.py)
    the rest       the pages and their API: the monitor, the test board, Data, Bot users, the setup page
                   (agentco/apps/pages/urls.py)

Anything else answers 404 as JSON, as the pages expect.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("agentco.apps.accounts.urls")),
    path("", include("agentco.apps.pages.urls")),
]

handler404 = "agentco.apps.core.http.not_found"
handler500 = "agentco.apps.core.http.server_error"
