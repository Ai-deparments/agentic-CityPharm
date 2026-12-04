"""Who may reach the pages and how: the rules of the standard-library server this replaces, kept for every Django view
(docs/web-access.md, decisions/011, 013, 015). Each rule is tested in tests/test_django_security.py.

EdgeMiddleware, first of all:
- only this computer talks to the server (it listens on 127.0.0.1: the SSH tunnel, or Caddy); a request from anywhere
  else is refused, should it ever listen elsewhere;
- a request names this computer (127.0.0.1, localhost, ::1) or the company's public address (company.yaml
  `web: public_url`), and the public address counts only over Caddy's HTTPS (X-Forwarded-Proto from this computer):
  another Host is refused, which also stops DNS rebinding;
- the client's address is the last X-Forwarded-For entry (the hop Caddy saw), never what a client claims;
- the setup page and its requests stay on the server: at the public address /setup goes to the monitor and
  /api/setup/… answers 404;
- every answer carries the Content-Security-Policy and `Cache-Control: no-store` (SecurityMiddleware adds nosniff,
  the referrer policy and, over HTTPS, HSTS).

JsonOnlyMiddleware: a change sent to the pages' API (/api/…) must be JSON (`Content-Type: application/json`), at most
JSON_LIMIT bytes unless its view allows more (`body_limit`) or takes a file (`accepts_upload`). A form on another site
cannot send JSON without asking this server first (a CORS preflight it never answers), so it cannot fake a change.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional, Tuple

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse

from .http import JSON_LIMIT, refuse

LOOPBACK = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
LOCAL_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})
CSP = ("default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def csp() -> str:
    """The policy; with the company's HR service (HR_URL, the HR pages shown inside the monitor) its origin may be
    framed by the monitor's HR view, and nothing else."""
    from agentco.apps.pages.services.hr import hr_origin
    origin = hr_origin()
    return CSP if not origin else CSP.replace("frame-ancestors", f"frame-src {origin}; frame-ancestors", 1)


def host_of(request: HttpRequest) -> str:
    """The Host header without its port, in small letters ("[::1]:8200" → "::1")."""
    return (request.META.get("HTTP_HOST") or "").rsplit(":", 1)[0].strip("[]").lower()


def local_only(path: str) -> bool:
    """The setup page and its requests: on the server only (through the SSH tunnel), never at the public address."""
    return path in ("/setup", "/setup/") or path.startswith("/api/setup/")


class PublicAddress:
    """The host of company.yaml `web: public_url` — of the company the pages show (core.site), else of the settings'
    company — read again when company.yaml changes ("" when there is none)."""

    def __init__(self) -> None:
        self._seen: Optional[Tuple[str, int]] = None
        self._host = ""

    def host(self) -> str:
        from .site import current
        site = current()
        if site is not None:
            return site.public_host()
        folder = getattr(settings, "COMPANY_DIR", None)
        if not folder:
            return ""
        f = Path(folder) / "company.yaml"
        try:
            stamp = (str(f), f.stat().st_mtime_ns)
        except OSError:
            return ""
        if stamp != self._seen:
            from agentco.public import urlhost
            from agentco.service import web_settings
            url = web_settings(Path(folder))["public_url"]
            self._seen, self._host = stamp, (urlhost(url) if url else "")
        return self._host


class EdgeMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response
        self.public = PublicAddress()

    def __call__(self, request: HttpRequest) -> HttpResponse:
        from agentco.apps.api.middleware import through_front
        if through_front(request):                     # the client apps' API: the front's key is its rule (apps/api)
            return self._finish(self.get_response(request))
        peer = request.META.get("REMOTE_ADDR") or ""
        if peer not in LOOPBACK:
            return self._finish(JsonResponse({"error": "forbidden"}, status=403))
        host = host_of(request)
        https = (request.META.get("HTTP_X_FORWARDED_PROTO") or "").lower() == "https"
        public_host = self.public.host()
        public = bool(public_host) and host == public_host
        if not (host in LOCAL_NAMES or (public and https)):
            return self._finish(JsonResponse({"error": "host"}, status=403))
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        request.client_ip = forwarded.split(",")[-1].strip()[:64] if forwarded else peer      # type: ignore[attr-defined]
        request.agentco_public = public                                                        # type: ignore[attr-defined]
        if public and local_only(request.path):
            if not request.path.startswith("/api/"):
                return self._finish(HttpResponseRedirect("/"))
            return self._finish(refuse(request, 404, "web.local_only"))
        return self._finish(self.get_response(request))

    @staticmethod
    def _finish(response: HttpResponse) -> HttpResponse:
        response.headers.setdefault("Content-Security-Policy", csp())
        response.headers.setdefault("Cache-Control", "no-store")
        return response


def body_limit(limit: int) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """A view that takes a larger JSON body than JSON_LIMIT (bytes)."""
    def mark(view: Callable[..., Any]) -> Callable[..., Any]:
        view.body_limit = limit                       # type: ignore[attr-defined]
        return view
    return mark


def accepts_upload(limit: int) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """A view that takes a file as its body (any type), at most `limit` bytes."""
    def mark(view: Callable[..., Any]) -> Callable[..., Any]:
        view.body_limit = limit                       # type: ignore[attr-defined]
        view.accepts_upload = True                    # type: ignore[attr-defined]
        return view
    return mark


class JsonOnlyMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        return self.get_response(request)

    def process_view(self, request: HttpRequest, view: Callable[..., Any], args: Any, kwargs: Any) -> Optional[HttpResponse]:
        if request.method not in UNSAFE or not request.path.startswith("/api/"):
            return None
        limit = getattr(view, "body_limit", JSON_LIMIT)
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > limit:
            return refuse(request, 413, "web.too_big", mb=max(1, limit // 2 ** 20))
        if getattr(view, "accepts_upload", False):
            return None
        if (request.META.get("CONTENT_TYPE") or "").split(";")[0].strip().lower() != "application/json":
            return JsonResponse({"error": "send JSON (Content-Type: application/json)"}, status=415)
        return None
