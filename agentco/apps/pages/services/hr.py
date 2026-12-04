"""The company's HR service shown inside the monitor (its HR view): one sign-in, one menu.

The HR service (hr/ in this repository) runs beside the platform on the same site. The monitor's HR view frames its
pages; this side signs a one-minute link that lets the HR service open a session for the account with the same login
there (hr/: GET /api/auth/sso), so nobody signs in twice. Two settings in the company's environment:

    HR_URL       where the HR service answers, e.g. https://hr.example.uz or http://127.0.0.1:8274 (no path)
    HR_SSO_KEY   the key both services share (32 characters or more); without it there are no links

The link: u=<login>, e=<unix time it ends>, n=<random hex>, s=hex HMAC-SHA256(HR_SSO_KEY, "u\\ne\\nn"), next=/hr/...
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from typing import Dict, Optional
from urllib.parse import urlencode, urlsplit

from agentco.config.settings import company_setting

LIFETIME = 60
ORIGIN = re.compile(r"^https?://[A-Za-z0-9.-]+(?::\d{1,5})?$")
INSIDE = re.compile(r"^/(?:[A-Za-z0-9._~-]+/)*[A-Za-z0-9._~-]*$")


class HrError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def hr_origin() -> str:
    """The HR service's origin, or "" when it is not set (or not a plain origin)."""
    raw = company_setting("HR_URL").strip().rstrip("/")
    if not raw:
        return ""
    parts = urlsplit(raw)
    origin = f"{parts.scheme}://{parts.netloc}"
    return origin if ORIGIN.match(origin) else ""


def link(login: str, to: str = "/", now: Optional[float] = None) -> Dict[str, str]:
    """A one-minute link that opens the HR page `to` (a path inside the HR pages) signed in as `login`."""
    origin = hr_origin()
    key = company_setting("HR_SSO_KEY")
    if not origin or len(key) < 32:
        raise HrError("hr.not_connected", 503)
    to = to if to.startswith("/") and INSIDE.match(to) and ".." not in to else "/"
    if not login:
        raise HrError("hr.no_login", 403)
    ends = str(int((now if now is not None else time.time()) + LIFETIME))
    nonce = os.urandom(16).hex()
    sig = hmac.new(key.encode(), f"{login}\n{ends}\n{nonce}".encode(), hashlib.sha256).hexdigest()
    target = "/hr" + ("" if to == "/" else to)
    return {"url": f"{origin}/api/auth/sso?" + urlencode({"u": login, "e": ends, "n": nonce, "s": sig, "next": target}),
            "origin": origin}
