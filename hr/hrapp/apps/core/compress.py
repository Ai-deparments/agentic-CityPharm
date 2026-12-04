"""Big answers travel compressed (the pages are used over the internet, through Caddy or a tunnel): the pages' data
(GET /api/… as JSON: the stock list is megabytes) and the built scripts and styles (/static/app/assets/…), with gzip
when the browser takes it. Never compressed: a live stream (it must flush as it goes), the sign-in answers
/api/auth/… (they carry the session's CSRF value: no secret beside reflected input, against BREACH), anything that
is not a GET, and the HTML pages. Tested in tests/test_compress.py."""

from __future__ import annotations

from typing import Callable

from django.http import HttpRequest, HttpResponse
from django.middleware.gzip import GZipMiddleware

KINDS = ("application/json", "text/javascript", "application/javascript", "text/css")


def wanted(request: HttpRequest, response: HttpResponse) -> bool:
    path = request.path
    if request.method != "GET" or getattr(response, "streaming", False) or path.startswith("/api/auth/"):
        return False
    if not (path.startswith("/api/") or path.startswith("/static/app/assets/")):
        return False
    return (response.get("Content-Type") or "").split(";")[0].strip() in KINDS


class CompressMiddleware(GZipMiddleware):
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        super().__init__(get_response)

    def process_response(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        if not wanted(request, response):
            return response
        return super().process_response(request, response)
