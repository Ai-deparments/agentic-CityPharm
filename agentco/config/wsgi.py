"""The platform's Django application over HTTP (WSGI), and the server it runs in: cheroot, CherryPy's threaded HTTP
server, inside the platform's own processes — the web pages' (`agentco ui`, agentco/config/server.py) and the runtime's
(each API front of the client apps, agentco/runtime/http_api.py).

    application          Django's WSGI application: the web pages (agentco/config/urls.py; settings.WSGI_APPLICATION,
                         what `manage.py runserver` or any WSGI server loads)
    app_for(front)       the same for an API front: the client apps' API (agentco/apps/api), the front riding in each
                         request's WSGI environ, where no client can put anything (headers arrive as HTTP_…)
    server(...)          cheroot on one address: a fixed pool of threads, idle or stalled connections closed after
                         `timeout`, bodies capped, and a request whose body was left unread closes its connection

Why cheroot (decisions/015): every view is synchronous and a live page is a thread writing as events come, which is
what a threaded WSGI server does; it is pure Python, embeds in our own processes (no separate server to install or
supervise), and has served CherryPy for two decades.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable, Optional, Tuple

from cheroot import wsgi

from agentco.apps.api.middleware import FRONT


def app_for(front: Optional[Any] = None) -> Callable[..., Iterable[bytes]]:
    """Django's WSGI application, for the web pages or (`front`) for that API front."""
    from agentco.config import databases
    databases.setup()
    from django.core.wsgi import get_wsgi_application
    django_app = get_wsgi_application()
    if front is None:
        return django_app

    def through_front(environ: dict, start_response: Callable[..., Any]) -> Iterable[bytes]:
        environ[FRONT] = front
        return django_app(environ, start_response)
    return through_front


_pages: Optional[Callable[..., Iterable[bytes]]] = None


def application(environ: dict, start_response: Callable[..., Any]) -> Iterable[bytes]:
    global _pages
    if _pages is None:
        _pages = app_for()
    return _pages(environ, start_response)


class Gateway(wsgi.Gateway_10):
    """cheroot's WSGI 1.0 gateway, and one rule more: when the application answered without reading the request's
    body to its end (a refusal before the body: a wrong key, a page that is not there), the connection closes with
    `Connection: close`, so those bytes are never read as the next request — behind a proxy that reuses connections,
    the next request is someone else's. (cheroot reads away what is left of a body of known length, but would read the
    rest of an unread chunked body as a new request.)"""

    def start_response(self, status: str, headers: Any, exc_info: Any = None) -> Callable[[bytes], None]:
        req = self.req
        left = not req.rfile.closed if req.chunked_read else getattr(req.rfile, "remaining", 0) > 0
        if left:
            req.close_connection = True
        return super().start_response(status, headers, exc_info)


def server(address: Tuple[str, int], app: Callable[..., Iterable[bytes]], threads: int, timeout: int, max_body: int,
           name: str) -> wsgi.Server:
    """cheroot serving `app` on `address`, bound now (a port another program holds raises OSError here). `threads` is
    the whole pool (cheroot does not grow it): requests beyond it wait for a free thread."""
    s = wsgi.Server(address, app, numthreads=threads, max=threads, request_queue_size=128, timeout=timeout,
                    shutdown_timeout=5, server_name=name)
    s.gateway = Gateway
    s.max_request_body_size = max_body
    s.prepare()
    return s
