"""An API front on the internet, encrypted: `agentco front public <id> --domain api.client.uz`, or the setup menu's
"Make an API reachable from the internet". The company's web pages the same way: `agentco ui public --domain
admin.client.uz` (publish_web).

The API itself keeps listening on 127.0.0.1 only. Caddy, a small web server, answers for the company's domain on ports
443 and 80, gets a free certificate from Let's Encrypt and renews it by itself, and passes every request on to the API
inside this machine. So an app on the internet talks HTTPS all the way, and nothing listens in plain HTTP outside.

What the company provides: a domain or subdomain whose DNS A record points to this server, and ports 80 and 443 open
to the internet in the hosting provider's firewall (ufw on this server is opened here). It runs on Linux with apt
(Ubuntu, Debian), as root or through sudo. /etc/caddy/Caddyfile is ours: it is written only when it is empty, the
package's starter file, or one we wrote before — never over someone else's sites.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

CADDYFILE = Path("/etc/caddy/Caddyfile")
MARK = "# Managed by Agent Company"
DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
STARTER = {":80 {", "root * /usr/share/caddy", "file_server", "}"}       # the caddy package's own first Caddyfile


class PublicError(Exception):
    """Why the API could not be made public: `code` is a text key (setup_text.TEXT), `params` fill it in."""

    def __init__(self, code: str, **params: Any):
        super().__init__(code)
        self.code, self.params = code, params


def _run(cmd: List[str]) -> Tuple[int, str]:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)     # sudo asks for its password on the terminal
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _resolve(domain: str) -> List[str]:
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(domain, 443, proto=socket.IPPROTO_TCP)})
    except (socket.gaierror, UnicodeError):
        return []


def _fetch(url: str) -> int:
    """The HTTP status of a GET over HTTPS with a verified certificate; raises OSError when there is no HTTPS yet."""
    try:
        with urllib.request.urlopen(url, timeout=10, context=ssl.create_default_context()) as r:
            return r.status
    except urllib.error.HTTPError as exc:
        return exc.code


@dataclass
class System:
    """Everything make_public needs from the machine (replaced in tests)."""
    platform: str = sys.platform
    root: bool = field(default_factory=lambda: hasattr(os, "geteuid") and os.geteuid() == 0)
    which: Callable[[str], Optional[str]] = shutil.which
    run: Callable[[List[str]], Tuple[int, str]] = _run
    resolve: Callable[[str], List[str]] = _resolve
    fetch: Callable[[str], int] = _fetch
    caddyfile: Path = CADDYFILE
    wait: float = 120.0                                  # how long to wait for the certificate and the first answer
    sleep: Callable[[float], None] = time.sleep


def clean_domain(value: str) -> str:
    """'https://API.client.uz/' → 'api.client.uz'; PublicError when it is not a domain name."""
    domain = (value or "").strip().lower()
    for prefix in ("https://", "http://"):
        if domain.startswith(prefix):
            domain = domain[len(prefix):]
    domain = domain.split("/")[0]
    if not DOMAIN.match(domain):
        raise PublicError("pub.domain_bad", domain=value)
    return domain


SLOW_CLIENTS = ["{", "\tservers {", "\t\ttimeouts {", "\t\t\tread_header 10s", "\t\t\tidle 2m", "\t\t}", "\t}", "}", ""]
API_BODY = "1MiB"         # an API front takes a JSON object of 64 KB (its own server refuses more than 1 MiB)
WEB_BODY = "21MiB"        # the web pages' largest upload there: a document or a spreadsheet (20 MB; the setup page
                          # with the company's zip is never at the public address)


def caddyfile(sites: Dict[str, Tuple[int, str]]) -> str:
    """The Caddyfile for these domains → (the local port of one of the company's APIs or its web pages, the largest
    request body it takes).

    Slow clients stay in Caddy: it waits at most 10 s for a request's headers, closes a connection idle for 2 minutes,
    and reads the first 64 KiB of a request (every JSON request whole) before passing it on, so a client that sends
    slowly holds one of Caddy's cheap connections, never one of our threads. A body larger than the site takes is
    refused by Caddy (413) before it reaches us. There is no time limit on a whole request: in Caddy that would also
    cut the monitor's live events and answers that take minutes."""
    lines = [f"{MARK} (./bin/agentco front public, ./bin/agentco ui public): the company's APIs and web pages over HTTPS.",
             "# Rewritten each time: change a domain with those commands, not here.", ""] + SLOW_CLIENTS
    for domain, (port, body) in sorted(sites.items()):      # no compression: it would hold back streamed answers
        lines += [f"{domain} {{", "\trequest_body {", f"\t\tmax_size {body}", "\t}",
                  f"\treverse_proxy 127.0.0.1:{port} {{", "\t\trequest_buffers 64KiB", "\t}", "}", ""]
    return "\n".join(lines)


def _ours(text: str) -> bool:
    if not text.strip() or MARK in text:
        return True
    lines = {line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")}
    return lines == STARTER


def _tail(text: str, n: int = 12) -> str:
    return "\n".join((text or "").strip().splitlines()[-n:])


def _api_fronts(company_dir: Path) -> Dict[str, Dict[str, Any]]:
    import json
    from .service import ensure_build
    org = json.loads(ensure_build(company_dir).read_text(encoding="utf-8"))
    return {fid: fr for fid, fr in (org.get("fronts") or {}).items() if fr.get("type") == "api"}


def _sites(company_dir: Path, skip_front: Optional[str] = None, skip_web: bool = False) -> Dict[str, Tuple[int, str]]:
    """Every domain this company has on the internet → the port on this computer Caddy passes it to, and the largest
    body it takes: its public API fronts and its web pages. Writing the Caddyfile for one of them keeps the others."""
    from .service import web_settings
    sites = {urlhost(fr["public_url"]): (int(fr["port"]), API_BODY) for other, fr in _api_fronts(company_dir).items()
             if other != skip_front and fr.get("public_url")}
    web = web_settings(company_dir)
    if web["public_url"] and not skip_web:
        sites[urlhost(web["public_url"])] = (int(web["port"]), WEB_BODY)
    return sites


def _sudo(system: System) -> List[str]:
    if not system.platform.startswith("linux") or not system.which("systemctl"):
        raise PublicError("pub.linux")
    sudo: List[str] = [] if system.root else (["sudo"] if system.which("sudo") else [])
    if not system.root and not sudo:
        raise PublicError("pub.root")
    return sudo


def _apply(sites: Dict[str, Tuple[int, str]], domain: Optional[str], system: System, sudo: List[str], say: Callable[..., None]) -> None:
    """Caddy serving exactly these sites: installed first when a domain is added, the Caddyfile checked and written,
    ports 80 and 443 opened in ufw when it is on, Caddy reloaded."""
    current = system.caddyfile.read_text(encoding="utf-8") if system.caddyfile.exists() else ""
    if not _ours(current):
        raise PublicError("pub.caddy_foreign", path=system.caddyfile)
    if domain and not system.which("caddy"):
        say("pub.installing")
        for cmd in (["apt-get", "update", "-qq"], ["apt-get", "install", "-y", "-qq", "caddy"]):
            code, out = system.run(sudo + ["env", "DEBIAN_FRONTEND=noninteractive"] + cmd)
            if code != 0:
                raise PublicError("pub.install_failed", detail=_tail(out, 4))
    with tempfile.NamedTemporaryFile("w", suffix=".Caddyfile", delete=False, encoding="utf-8") as tmp:
        tmp.write(caddyfile(sites))
    try:
        if system.which("caddy"):
            code, out = system.run(["caddy", "validate", "--config", tmp.name, "--adapter", "caddyfile"])
            if code != 0:
                raise PublicError("pub.caddy_invalid", detail=_tail(out, 4))
        code, out = system.run(sudo + ["install", "-D", "-m", "644", tmp.name, str(system.caddyfile)])
        if code != 0:
            raise PublicError("pub.write_failed", path=system.caddyfile, detail=_tail(out, 2))
    finally:
        os.unlink(tmp.name)
    if domain and system.which("ufw"):                   # this server's own firewall, when it is on
        code, out = system.run(sudo + ["ufw", "status"])
        if code == 0 and "Status: active" in out:
            for port in ("80/tcp", "443/tcp"):
                system.run(sudo + ["ufw", "allow", port])
            say("pub.firewall")
    if system.which("caddy"):
        system.run(sudo + ["systemctl", "enable", "--now", "caddy"])
        code, out = system.run(sudo + ["systemctl", "reload", "caddy"])
        if code != 0:
            code, out = system.run(sudo + ["systemctl", "restart", "caddy"])
            if code != 0:
                raise PublicError("pub.caddy_start", detail=_tail(out, 4))


def _wait(url: str, path: str, system: System, sudo: List[str], domain: str, say: Callable[..., None]) -> Tuple[Optional[int], str]:
    """(the status the address answered over HTTPS, or None without a certificate yet; Caddy's last log lines then)."""
    say("pub.waiting", domain=domain)
    deadline, status = time.monotonic() + system.wait, None
    while time.monotonic() < deadline:
        try:
            status = system.fetch(f"{url}{path}")
            if status in (200, 503, 502):
                break
        except OSError:
            pass
        system.sleep(3)
    log = "" if status is not None else _tail(system.run(sudo + ["journalctl", "-u", "caddy", "-n", "15", "--no-pager"])[1])
    return status, log


def publish(company_dir: Path, fid: str, domain: Optional[str], system: Optional[System] = None,
            say: Callable[..., None] = lambda key, **kw: None) -> Dict[str, Any]:
    """Make the API front `fid` reachable at https://<domain> (domain None: take it off the internet again).
    Returns {url, https, api, log}: https = the certificate works; api = the API answered through it (a company that is
    not running yet answers 502 through Caddy: start it). Raises PublicError before anything is changed when it cannot
    be done here. `say(key, **params)` reports progress (setup_text keys)."""
    from .fronts import set_public_url
    system = system or System()
    company_dir = Path(company_dir)
    fronts = _api_fronts(company_dir)
    if fid not in fronts:
        raise PublicError("pub.no_front", id=fid)
    front = fronts[fid]
    if front.get("host", "127.0.0.1") not in ("127.0.0.1", "localhost", "::1"):
        raise PublicError("pub.host", id=fid, host=front.get("host"))
    domain = clean_domain(domain) if domain is not None else None
    if not domain and not front.get("public_url"):
        return {"url": "", "https": False, "api": False, "log": ""}             # it was not public: nothing to undo
    sudo = _sudo(system)
    if domain:
        ips = system.resolve(domain)
        if not ips:
            raise PublicError("pub.dns", domain=domain)
        say("pub.dns_ok", domain=domain, ips=", ".join(ips))
    sites = _sites(company_dir, skip_front=fid)
    if domain and domain in sites:
        raise PublicError("pub.taken", domain=domain)
    if domain:
        sites[domain] = (int(front["port"]), API_BODY)
    _apply(sites, domain, system, sudo, say)
    url = f"https://{domain}" if domain else ""
    set_public_url(company_dir, fid, url)
    if not domain:
        return {"url": "", "https": False, "api": False, "log": ""}
    status, log = _wait(url, "/v1/health", system, sudo, domain, say)
    return {"url": url, "https": status is not None, "api": status in (200, 503), "log": log}


def publish_web(company_dir: Path, domain: Optional[str], system: Optional[System] = None,
                say: Callable[..., None] = lambda key, **kw: None) -> Dict[str, Any]:
    """The company's web pages (the monitor) at https://<domain>; domain None: on this computer only again.
    Returns {url, https, pages, log}: pages = the sign-in page answered through HTTPS (the always-on web pages are
    running). The setup page and the one-time key are never served there (config/server.py)."""
    from .service import web_settings
    system = system or System()
    company_dir = Path(company_dir)
    web = web_settings(company_dir)
    domain = clean_domain(domain) if domain is not None else None
    if not domain and not web["public_url"]:
        return {"url": "", "https": False, "pages": False, "log": ""}
    sudo = _sudo(system)
    if domain:
        ips = system.resolve(domain)
        if not ips:
            raise PublicError("pub.dns", domain=domain)
        say("pub.dns_ok", domain=domain, ips=", ".join(ips))
    sites = _sites(company_dir, skip_web=True)
    if domain and domain in sites:
        raise PublicError("pub.taken", domain=domain)
    if domain:
        sites[domain] = (int(web["port"]), WEB_BODY)
    _apply(sites, domain, system, sudo, say)
    url = f"https://{domain}" if domain else ""
    set_web_url(company_dir, url)
    if not domain:
        return {"url": "", "https": False, "pages": False, "log": ""}
    status, log = _wait(url, "/login", system, sudo, domain, say)
    return {"url": url, "https": status is not None, "pages": status == 200, "log": log}


def set_web_url(company_dir: Path, url: str) -> None:
    """company.yaml `web: public_url` (under its lock); empty removes it."""
    from .switch import locked, read_company, write_company

    @locked
    def change(folder: Path) -> None:
        header, data = read_company(folder / "company.yaml")
        web = data.get("web") if isinstance(data.get("web"), dict) else {}
        if url:
            web["public_url"] = url
        else:
            web.pop("public_url", None)
        if web:
            data["web"] = web
        else:
            data.pop("web", None)
        write_company(folder / "company.yaml", header, data)
    change(Path(company_dir))


def urlhost(url: str) -> str:
    return url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
