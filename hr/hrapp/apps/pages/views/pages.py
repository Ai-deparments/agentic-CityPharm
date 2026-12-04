"""The pages themselves (HTML) and their files: the HR cabinet (frontend/ → static/app/hr), its sign-in page and the
HR bot's Mini App (tma/ → static/app/tma). Assets have names that change with their content, so a browser may keep them."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import quote

import django.contrib.admin
from django.views.decorators.clickjacking import xframe_options_exempt
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect

from hrapp.apps.accounts.access import who
from hrapp.apps.core.http import answer, methods

STATIC = Path(__file__).resolve().parent.parent / "static"     # the built pages: hrapp/apps/pages/static/app
ADMIN_STATIC = Path(django.contrib.admin.__file__).resolve().parent / "static"     # /static/admin/… (the back office)
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml"}


def file_response(name: str) -> HttpResponse:
    """A file of the pages (hrapp/apps/pages/static), or of the back office (/static/admin/…); never anything outside them.
    A built page's script or style (static/app/assets/, its name changes with its content) may be kept by the browser;
    everything else is asked for again (core.middleware: no-store)."""
    root = ADMIN_STATIC if name.startswith("admin/") else STATIC
    path = (root / name).resolve()
    if root not in path.parents or not path.is_file():
        return answer({"error": "not found"}, 404)
    kind = TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    response = HttpResponse(path.read_bytes(), content_type=kind)
    if name.startswith(("app/hr/assets/", "app/tma/assets/")):
        response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@methods("GET")
def static(request: HttpRequest, name: str) -> HttpResponse:
    return file_response(name)


@methods("GET")
def login_page(request: HttpRequest) -> HttpResponse:
    """The sign-in page (React: frontend/login.html, built next to the HR pages)."""
    return file_response("app/hr/login.html")


# Telegram shows a Mini App in a frame on its web client (web.telegram.org); everywhere else in its own view
TMA_CSP = ("default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; "
           "frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'none'; form-action 'self'")


@xframe_options_exempt
@methods("GET")
def tma_page(request: HttpRequest, rest: str = "") -> HttpResponse:
    """The HR bot's Mini App (check-in, one's month; HR's board). The page itself holds nothing: every call it makes
    carries Telegram's signed initData, checked by /api/hr/tma/* (hrapp/apps/hr/attendance/tma.py)."""
    response = file_response("app/tma/index.html")
    response.headers["Content-Security-Policy"] = TMA_CSP
    return response


@methods("GET")
def hr_page(request: HttpRequest, rest: str = "") -> HttpResponse:
    """The HR pages (/hr and every path under it): one React app (frontend-hr/, built into static/app/hr) that routes on
    the client; opening it needs hr.pages (hrapp/apps/hr; docs/integration/INTEGRATION_PLAN.md)."""
    person = who(request, key=False)
    after = quote(request.path, safe="/")
    if person is None or person.must_change_password:
        return HttpResponseRedirect(f"/login?next={after}")
    if not person.can("hr.pages"):
        return HttpResponseRedirect(f"/login?denied={after}")
    return file_response("app/hr/index.html")


@methods("GET")
def home(request: HttpRequest) -> HttpResponse:
    """The site's root: the HR pages (they send whoever is not signed in to /login)."""
    return HttpResponseRedirect("/hr")


@methods("GET")
def brand_logo(request: HttpRequest) -> HttpResponse:
    """The company's logo (company.yaml brand.logo), for the pages and the sign-in page; 404 when it has none."""
    from hrapp.apps.core.site import LOGO_TYPES, current
    site = current()
    path = site.logo_path() if site else None
    if path is None:
        return answer({"error": "not found"}, 404)
    response = HttpResponse(path.read_bytes(), content_type=LOGO_TYPES[path.suffix.lower()])
    response["Cache-Control"] = "public, max-age=300"
    if path.suffix.lower() == ".svg":                      # a picture, never a page: no scripts inside an SVG
        response["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return response


@methods("GET")
def brand_photo(request: HttpRequest) -> HttpResponse:
    """The photo beside the sign-in form (company.yaml brand.photo); 404 when the company has none."""
    from hrapp.apps.core.site import PHOTO_TYPES, current
    site = current()
    path = site.photo_path() if site else None
    if path is None:
        return answer({"error": "not found"}, 404)
    response = HttpResponse(path.read_bytes(), content_type=PHOTO_TYPES[path.suffix.lower()])
    response["Cache-Control"] = "public, max-age=3600"
    return response
