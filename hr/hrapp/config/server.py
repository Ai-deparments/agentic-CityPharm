"""`hrapp web`: the HR app's web pages on this computer only (127.0.0.1); the public address goes through Caddy.

    /hr        the HR cabinet (frontend/ → apps/pages/static/app/hr), behind a web account with hr.pages
    /login     its sign-in page
    /tma       the HR bot's Mini App (tma/ → apps/pages/static/app/tma)
    /api/auth  signing in (apps/accounts) · /api/hr the HR module (apps/hr)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from hrapp.apps.core.site import Site, install, uninstall
from hrapp.envfile import django_secret_key

THREADS = 32                           # a few staff and their live pages (site.LIVE_PAGES of them at most): bounded
TIMEOUT = 120                          # an idle or stalled connection gives its thread back (live events write every 15 s)
MAX_BODY = 60 * 2 ** 20            # the biggest upload (a candidate's file, a material, a payroll sheet) and a margin


def use_secret_key(key: str) -> None:
    """The company's DJANGO_SECRET_KEY (envfile.django_secret_key) for this process's sessions."""
    os.environ["DJANGO_SECRET_KEY"] = key
    from django.conf import settings
    if settings.configured:
        settings.SECRET_KEY = key
        settings.SECRET_KEY_MISSING = False


class UIServer(Site):
    def __init__(self, company_dir: Optional[Path], port: int = 8245, token: Optional[str] = None, auth: Any = None,
                 **_: Any):
        super().__init__(company_dir, token=token, auth=auth)
        from hrapp.config.wsgi import app_for, server
        self._closed = False
        try:
            self._server = server(("127.0.0.1", port), app_for(), THREADS, TIMEOUT, MAX_BODY, "hrapp-ui")
        except BaseException:                            # the port is taken (OSError): nothing stays open
            Site.close(self)
            raise
        install(self)
        from hrapp.apps.accounts.backends import LOGIN_THROTTLE
        LOGIN_THROTTLE.hits.clear()                      # sign-in attempts are counted from this server's start

    @property
    def server_address(self) -> Tuple[str, int]:
        return tuple(self._server.bind_addr)[:2]         # type: ignore[return-value]

    @property
    def login_throttle(self) -> Any:
        from hrapp.apps.accounts.backends import LOGIN_THROTTLE
        return LOGIN_THROTTLE

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        self._server.serve()

    def shutdown(self) -> None:
        self.stopping.set()                              # open live pages end their streams, so their threads stop
        self._server.stop()

    def server_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.stopping.set()
        try:
            self._server.stop()
        finally:
            uninstall(self)
            Site.close(self)

    def address(self, path: str = "/") -> str:
        """The address of a page: with the one-time key while there is no web account yet, plain after that."""
        base = f"http://127.0.0.1:{self.server_address[1]}{path}"
        return base if self.accounts_exist() else f"{base}#t={self.token}"

    @property
    def url(self) -> str:
        return self.address("/")



def serve(company_dir: Path, port: int) -> int:
    """`hrapp web --port N`: exactly that port on 127.0.0.1, or exit 1 while another program holds it (systemd tries
    again)."""
    use_secret_key(django_secret_key(Path(company_dir)))
    try:
        server = UIServer(company_dir, port)
    except OSError as exc:
        print(f"port {port}: {exc}", flush=True)
        return 1
    print(f"HR app: http://127.0.0.1:{server.server_address[1]}/hr", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0
