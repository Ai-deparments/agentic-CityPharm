"""The pages themselves (HTML) and their files. A page opens to a signed-in account allowed to see it, and to anyone on
this computer while the company has no web account yet (the page then asks for the one-time key itself); anyone else
is sent to sign in. The setup page never opens at the public address (core.middleware sends it to the monitor).

The pages are React (decisions/015, phase 4), built in frontend/ into static/app/: one HTML file per page, and assets/
with names that change with their content, so a browser may keep them."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import quote

import django.contrib.admin
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect

from agentco.apps.accounts.access import accounts_exist, who
from agentco.apps.core.http import answer, methods

STATIC = Path(__file__).resolve().parent.parent / "static"     # the built pages: agentco/apps/pages/static/app
ADMIN_STATIC = Path(django.contrib.admin.__file__).resolve().parent / "static"     # /static/admin/… (the back office)
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml"}
# Each page: its file, and the permission needed to open it (agentco/apps/accounts/permissions.py); a tuple = any of
# them (home: the owner's business page, the conversations, or the Marketing pages).
HOME = ("business.view", "monitor.view", "marketing.view", "seller.view")
PAGES = {"/": ("app/monitor.html", HOME), "/monitor": ("app/monitor.html", HOME),
         "/board": ("app/board.html", "agents.ask"), "/index.html": ("app/board.html", "agents.ask"),
         "/setup": ("app/setup.html", "settings.view"), "/setup/": ("app/setup.html", "settings.view")}


def file_response(name: str) -> HttpResponse:
    """A file of the pages (agentco/apps/pages/static), or of the back office (/static/admin/…); never anything outside them.
    A built page's script or style (static/app/assets/, its name changes with its content) may be kept by the browser;
    everything else is asked for again (core.middleware: no-store)."""
    root = ADMIN_STATIC if name.startswith("admin/") else STATIC
    path = (root / name).resolve()
    if root not in path.parents or not path.is_file():
        return answer({"error": "not found"}, 404)
    kind = TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    response = HttpResponse(path.read_bytes(), content_type=kind)
    if name.startswith("app/assets/"):
        response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@methods("GET")
def static(request: HttpRequest, name: str) -> HttpResponse:
    return file_response(name)


@methods("GET")
def login_page(request: HttpRequest) -> HttpResponse:
    """The sign-in page (React: frontend/src/pages/login)."""
    return file_response("app/login.html")


@methods("GET")
def page(request: HttpRequest) -> HttpResponse:
    name, need = PAGES[request.path]
    person = who(request, key=False)
    after = quote(request.path, safe="/")
    if person is not None:
        if person.must_change_password:
            return HttpResponseRedirect(f"/login?next={after}")
        if any(person.can(n) for n in (need if isinstance(need, tuple) else (need,))):
            return file_response(name)
        return HttpResponseRedirect(f"/login?denied={after}")
    if not accounts_exist() and not request.agentco_public:
        return file_response(name)
    return HttpResponseRedirect(f"/login?next={after}")
