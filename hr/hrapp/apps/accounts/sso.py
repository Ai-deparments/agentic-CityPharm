"""Signing in from the platform the HR pages are shown inside (GET /api/auth/sso; views.sso): one account there, no
second password here. The platform signs a short-lived link with a key both sides hold (HR_SSO_KEY in the company's
environment, at least MIN_KEY characters):

    /api/auth/sso?u=<login>&e=<unix time it expires>&n=<nonce, 16–64 hex>&s=<hex HMAC-SHA256>&next=/hr/…
    s = HMAC-SHA256(key, f"{u}\\n{e}\\n{n}".encode("utf-8")).hexdigest()

A link lives at most MAX_AHEAD seconds and opens once (its nonce is remembered in this process until it expires: the
web server is one process, config/server.py). Which account `u` names is found as the password sign-in finds it
(WebUserManager.by_login: the user name or the e-mail, in any case).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import threading
import time
from typing import Dict, Optional

from django.conf import settings

MIN_KEY = 32                    # characters of HR_SSO_KEY: a shorter key is no key (every link is refused)
MAX_AHEAD = 120                 # seconds: a link that expires later than this is refused
NONCE = re.compile(r"^[0-9a-fA-F]{16,64}$")
SIGNATURE = re.compile(r"^[0-9a-fA-F]{64}$")
EXPIRES = re.compile(r"^[0-9]{1,12}$")
FETCH_SITES = frozenset({"same-origin", "same-site", "none"})   # Sec-Fetch-Site a sign-in link may come with
MAX_LOGIN = 254


def key() -> bytes:
    """HR_SSO_KEY as bytes; b"" when it is missing or too short (then nothing signs in this way)."""
    value = str(getattr(settings, "HR_SSO_KEY", "") or "").strip()
    return value.encode("utf-8") if len(value) >= MIN_KEY else b""


def signature(secret: bytes, login: str, expires: str, nonce: str) -> str:
    """What the platform sends as `s` (hex, small letters)."""
    return hmac.new(secret, f"{login}\n{expires}\n{nonce}".encode("utf-8"), hashlib.sha256).hexdigest()


def plain_login(login: str) -> bool:
    """A login that cannot blur the signed message: not empty, not too long, no line breaks or other control signs."""
    return 0 < len(login) <= MAX_LOGIN and not any(ord(c) < 32 or ord(c) == 127 for c in login)


def safe_next(value: Optional[str]) -> str:
    """Where to go after the sign-in: the HR pages only (`/hr` or under `/hr/`), never another site; else `/hr/`."""
    value = value or ""
    if (value == "/hr" or value.startswith("/hr/")) and "//" not in value and "\\" not in value \
            and not any(ord(c) <= 32 or ord(c) == 127 for c in value):
        return value
    return "/hr/"


class Nonces:
    """The nonces of the links already used, each kept until its link expires (then the link is refused anyway)."""

    def __init__(self, limit: int = 100_000):
        self.limit = limit
        self.seen: Dict[str, int] = {}
        self.lock = threading.Lock()
        self._purged = 0

    def spend(self, nonce: str, expires: int, now: int) -> bool:
        """True the first time this nonce is used (it is remembered now); False when it was used already, or when the
        memory is full of live ones (refusing is safer than forgetting one)."""
        nonce = nonce.lower()
        with self.lock:
            if now != self._purged or len(self.seen) >= self.limit:
                for k in [k for k, until in self.seen.items() if until < now]:
                    del self.seen[k]
                self._purged = now
            until = self.seen.get(nonce)
            if until is not None and until >= now:
                return False
            if len(self.seen) >= self.limit:
                return False
            self.seen[nonce] = expires + 1
            return True

    def clear(self) -> None:
        with self.lock:
            self.seen.clear()


USED = Nonces()


def check(login: str, expires: str, nonce: str, given: str, now: Optional[int] = None) -> bool:
    """Whether this link is genuine and fresh: the key is set, the fields are well formed, it has not expired and does
    not live longer than MAX_AHEAD, the signature matches (in constant time), and its nonce was not used before. The
    nonce is spent only by a link whose signature matched."""
    secret = key()
    if not secret or not plain_login(login) or not EXPIRES.match(expires) or not NONCE.match(nonce) \
            or not SIGNATURE.match(given):
        return False
    now = int(time.time()) if now is None else now
    until = int(expires)
    if until < now or until > now + MAX_AHEAD:
        return False
    if not hmac.compare_digest(signature(secret, login, expires, nonce), given.lower()):
        return False
    return USED.spend(nonce, until, now)
