"""The web pages' public address: its host (for the origin check) and one HTTPS probe (`hrapp check`). Putting the
pages on the internet is the installer's job (deploy/: its own Caddy snippet), never this app's: it writes no Caddyfile
and opens no firewall."""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request


def _fetch(url: str) -> int:
    """The HTTP status of a GET over HTTPS with a verified certificate; raises OSError when there is no HTTPS yet."""
    try:
        with urllib.request.urlopen(url, timeout=10, context=ssl.create_default_context()) as r:
            return r.status
    except urllib.error.HTTPError as exc:
        return exc.code


def urlhost(url: str) -> str:
    return url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
