"""Which door a request came through. A request through an API front's own server (agentco/runtime/http_api.py puts
the front in the request's WSGI environ, agentco/config/wsgi.py) is the client apps' API: its own addresses
(apps/api/urls.py) and rules (the front's key), none of the web pages' (core.middleware, accounts.access)."""

from __future__ import annotations

from typing import Callable

from django.http import HttpRequest, HttpResponse

FRONT = "agentco.front"          # the WSGI environ key that carries the front: no client can set it (headers are HTTP_…)


class FrontMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        front = request.META.get(FRONT)
        if front is None:
            return self.get_response(request)
        request.agentco_front = front                           # type: ignore[attr-defined]
        request.urlconf = "agentco.apps.api.urls"               # type: ignore[attr-defined]
        response = self.get_response(request)
        if response.status_code == 405 and not response.get("Content-Type", "").startswith("application/json"):
            from .views import refusal                          # an endpoint asked with another method: say which
            allowed = response.get("Allow", "")
            response = refusal(405, "method", f"use {allowed}" if allowed else "not with this method",
                               {"Allow": allowed} if allowed else None)
        return response


def through_front(request: HttpRequest) -> bool:
    """Whether this request is the client apps' API (the web pages' rules do not apply to it)."""
    return getattr(request, "agentco_front", None) is not None
