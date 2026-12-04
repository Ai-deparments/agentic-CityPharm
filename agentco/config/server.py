"""`agentco ui`: the company's web pages — and `agentco setup --web`: the same server with the setup page (apps/pages/services/setup.py),
where a company is installed by clicking.

    ./bin/agentco ui            → http://127.0.0.1:8200/  (sign in with a web account)
    ./bin/agentco setup --web   → http://127.0.0.1:8200/setup#t=<one-time key> on a fresh server (through an SSH tunnel)

    /          the monitor (apps/pages/services/monitor.py): who asks what, through which bot or app, how it was answered — live
    /board     ask any agent a question from here and watch it being answered (who asked whom, tools, cost)
    /setup     the setup page
    /login     sign in, and choose a new password after a one-time one
    /admin/    the back office: every table, read-only (backoffice.view)

The pages are Django (decisions/015): agentco/apps/pages and accounts answer every address, with the platform's rules
for who may reach them (agentco/apps/core/middleware.py) and who may do what (agentco/apps/accounts/access.py). This
module serves them: a `UIServer` is the company the pages show (agentco/apps/core/site.py) served by cheroot, a
threaded WSGI server in this process (agentco/config/wsgi.py) — on 127.0.0.1 only, a fixed pool of threads, idle or
stalled connections closed after 2 minutes, request bodies capped. Until the company's first web account exists, the
one-time key printed in the terminal opens the pages (but makes no accounts); after, it opens nothing.
"""

from __future__ import annotations

import getpass
import os
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from agentco import service
from agentco.apps.core.site import Site, install, uninstall
from agentco.envfile import django_secret_key
from agentco.setup_text import text
from agentco.apps.pages.services.setup import COMPANY_ZIP_MB, Setup

THREADS = 32                           # a few staff and their live pages (site.LIVE_PAGES of them at most): bounded
TIMEOUT = 120                          # an idle or stalled connection gives its thread back (live events write every 15 s)
MAX_BODY = (COMPANY_ZIP_MB + 1) * 2 ** 20


def use_secret_key(key: str) -> None:
    """The company's DJANGO_SECRET_KEY (envfile.django_secret_key) for this process's sessions."""
    os.environ["DJANGO_SECRET_KEY"] = key
    from django.conf import settings
    if settings.configured:
        settings.SECRET_KEY = key
        settings.SECRET_KEY_MISSING = False


class UIServer(Site):
    def __init__(self, company_dir: Optional[Path], port: int = 8200, token: Optional[str] = None,
                 ask: Optional[Callable[..., Any]] = None, setup: Optional[Setup] = None, monitor: Any = None,
                 auth: Any = None, data: Any = None):
        super().__init__(company_dir, token=token, ask=ask, setup=setup, monitor=monitor, auth=auth, data=data)
        from agentco.config.wsgi import app_for, server
        self._closed = False
        try:
            self._server = server(("127.0.0.1", port), app_for(), THREADS, TIMEOUT, MAX_BODY, "agentco-ui")
        except BaseException:                            # the port is taken (OSError): nothing stays open
            Site.close(self)
            raise
        install(self)
        from agentco.apps.accounts.backends import LOGIN_THROTTLE
        LOGIN_THROTTLE.hits.clear()                      # sign-in attempts are counted from this server's start

    @property
    def server_address(self) -> Tuple[str, int]:
        return tuple(self._server.bind_addr)[:2]         # type: ignore[return-value]

    @property
    def login_throttle(self) -> Any:
        from agentco.apps.accounts.backends import LOGIN_THROTTLE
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

    @property
    def board_url(self) -> str:
        return self.address("/board")

    @property
    def setup_url(self) -> str:
        return self.address("/setup")


def _running_pages(folder: Optional[Path]) -> Optional[Dict[str, Any]]:
    """The company's always-on web pages (its auto-start service), when they answer: {port, public_url}."""
    if folder is None:
        return None
    info = service.service_info(Path(folder))
    web = service.web_settings(Path(folder))
    return web if info and info.get("web") and service.web_up(web["port"]) else None


def serve(company_dir: Path, port: Optional[int] = None, open_browser: bool = True, strict: bool = False) -> int:
    """`agentco ui`. With `strict` (`--serve`: the always-on service) exactly the company's port, or exit 1 while
    another program holds it (the service tries again). By hand: the always-on pages when they run, else the first free
    port from the company's."""
    lang = service.ui_lang()
    web = service.web_settings(Path(company_dir))
    port = port or web["port"]
    running = None if strict else _running_pages(Path(company_dir))
    if running is not None:
        print(text("ui.running", lang, url=f"http://127.0.0.1:{running['port']}/",
                   public=f"\n  {running['public_url']}" if running["public_url"] else ""), flush=True)
        return 0
    use_secret_key(django_secret_key(Path(company_dir)))
    server = None
    for p in ([port] if strict else range(port, port + 20)):
        try:
            server = UIServer(company_dir, p)
            break
        except OSError:
            continue
    if server is None:
        print(text("ui.busy", lang, port=port) if strict else f"No free port between {port} and {port + 19}.", flush=True)
        return 1
    from agentco import companydata
    companydata.keep_saving(Path(company_dir))        # two servers: uploads and edits back to the company's database
    if strict:
        open_browser = False
    name = server.org_summary()["company"]
    if server.accounts_exist():
        url = server.address("/")
        print(text("ui.signin", lang, name=name, url=url), flush=True)
    else:
        url = server.address("/login")
        print(text("ui.first", lang, name=name, url=url), flush=True)
    print(text("ui.pages", lang), flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0


def serve_setup(company: Optional[str] = None, port: int = 8200, open_browser: bool = True) -> int:
    """`agentco setup --web`: the setup page for the company here, or for none yet (a fresh server: the page takes the
    company's zip from the office). On a server it opens on the installer's own computer through an SSH tunnel; the
    terminal prints the exact command."""
    lang = service.ui_lang()
    setup = Setup(service.find_company(company))
    running = _running_pages(setup.current())
    if running is not None:                              # the always-on pages have the setup page too
        print(text("web.running", lang, url=f"http://127.0.0.1:{running['port']}/setup"))
        ssh = os.environ.get("SSH_CONNECTION", "").split()
        if ssh:
            print(text("web.ssh", lang, port=running["port"], user=getpass.getuser(), host=ssh[2] if len(ssh) > 2 else "SERVER_IP"))
        return 0
    if setup.current() is not None:
        use_secret_key(django_secret_key(setup.current()))
    server = None
    for p in range(port, port + 20):
        try:
            server = UIServer(None, p, setup=setup)
            break
        except OSError:
            continue
    if server is None:
        print(text("web.no_port", lang, a=port, b=port + 19))
        return 1
    actual = server.server_address[1]
    print(text("web.title", lang))
    print()
    if actual != port:
        print(text("web.port", lang, want=port, port=actual))
    print(text("web.here", lang, url=server.setup_url))
    ssh = os.environ.get("SSH_CONNECTION", "").split()       # "client port server-address port" when logged in over SSH
    if ssh:
        try:
            user = getpass.getuser()
        except Exception:  # noqa: BLE001
            user = "root"
        print()
        print(text("web.ssh", lang, port=actual, user=user, host=ssh[2] if len(ssh) > 2 else "SERVER_IP"))
    elif open_browser:
        webbrowser.open(server.setup_url)
    print()
    print(text("web.keep", lang), flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0
