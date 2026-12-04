"""The platform's session cookie, on Django's session middleware: `agentco_session` over plain HTTP (this computer, the
SSH tunnel) and `__Host-agentco_session` over HTTPS (Secure, Path=/, no Domain: this site only); always HttpOnly
(page scripts cannot read it) and SameSite=Strict (other sites' requests do not carry it). A browser gets the cookie
only when someone signs in, and loses it when the session ends."""

from __future__ import annotations

from django.contrib.sessions.backends.base import UpdateError
from django.contrib.sessions.exceptions import SessionInterrupted
from django.contrib.sessions.middleware import SessionMiddleware as DjangoSessionMiddleware
from django.http import HttpRequest, HttpResponse
from django.utils.cache import patch_vary_headers

from agentco.apps.accounts.sessions import COOKIE, SECURE_COOKIE      # agentco_session; __Host-agentco_session over HTTPS


class SessionMiddleware(DjangoSessionMiddleware):
    def process_request(self, request: HttpRequest) -> None:
        key = request.COOKIES.get(SECURE_COOKIE) or request.COOKIES.get(COOKIE)
        request.session = self.SessionStore(key)
        request.session.client = (getattr(request, "client_ip", None), request.META.get("HTTP_USER_AGENT"))

    def process_response(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        session = getattr(request, "session", None)
        if session is None or not (session.accessed or session.modified):
            return response                             # never read nor changed: the cookie stays as it is
        patch_vary_headers(response, ("Cookie",))
        had = COOKIE in request.COOKIES or SECURE_COOKIE in request.COOKIES
        if not session.signed_in():
            if had:                                     # signed out, ended or unknown: the browser forgets it
                for name in (COOKIE, SECURE_COOKIE):
                    response.delete_cookie(name, path="/", samesite="Strict")
            return response
        if session.modified and response.status_code < 500:
            try:
                session.save()
            except UpdateError:
                raise SessionInterrupted("The session ended (signed out in another request) before this one finished.")
            secure = request.is_secure()
            response.set_cookie(SECURE_COOKIE if secure else COOKIE, session.session_key, max_age=session.get_expiry_age(),
                                path="/", secure=secure or None, httponly=True, samesite="Strict")
            if secure and COOKIE in request.COOKIES:
                response.delete_cookie(COOKIE, path="/", samesite="Strict")
        return response
