"""The company the web pages show, and what the pages keep while their server runs (hrapp/config/server.py serves it).

One per server process (`current()`): the company's folder (COMPANY_DIR), its web sign-in (its database) and the
one-time key (it opens nothing once the company has a web account; the HR app makes the owner from the terminal:
`hrapp owner`). Django's views read it; Django's own queries go to its database (hrapp/config/databases.SiteRouter).
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from hrapp import service

LOGO_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg"}
PHOTO_TYPES = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
LIVE_PAGES = 24            # live pages (server-sent events) open at once: each holds a thread of the server's pool
_current: Optional["Site"] = None


def current() -> Optional["Site"]:
    """The site this process serves, or None (the runtime, a command, a test of something else)."""
    return _current


def install(site: "Site") -> None:
    global _current
    _current = site


def uninstall(site: "Site") -> None:
    global _current
    if _current is site:
        _current = None


class Site:
    def __init__(self, company_dir: Optional[Path], token: Optional[str] = None, auth: Any = None, **_: Any):
        self._company_dir = Path(company_dir).resolve() if company_dir is not None else None
        self.token = token or secrets.token_urlsafe(18)        # the one-time key: only until the first web account
        self.lock = threading.Lock()
        self.stopping = threading.Event()                       # the server stops: its live pages end their streams
        self.live_pages = threading.BoundedSemaphore(LIVE_PAGES)
        self._auth, self._auth_fixed = auth, auth is not None
        self._auth_retry = 0.0
        self._public_seen: Any = None
        self._public_host = ""

    @property
    def company_dir(self) -> Path:
        if self._company_dir is None:
            raise service.ServiceError("no company set up here yet", "no_company")
        return self._company_dir

    @property
    def auth(self) -> Any:
        """The web sign-in of the company here (its accounts live in its database), or None while its database is not
        reachable (asked again in a few seconds)."""
        from hrapp.apps.accounts.services import auth_for
        if self._auth_fixed:
            return self._auth
        if self._company_dir is None:
            return None
        with self.lock:
            if self._auth is not None:
                return self._auth
            if time.monotonic() < self._auth_retry:
                return None
            from hrapp.config.databases import use_company
            use_company(self._company_dir)
            auth = auth_for(self._company_dir)
            if auth is None:
                self._auth_retry = time.monotonic() + 5
                return None
            self._auth = auth
            return auth

    @property
    def staff(self) -> Any:
        """The company's own staff list and its branches (apps/pages/services/staff.py): an employee's Telegram access."""
        from hrapp.apps.pages.services.staff import Staff
        from hrapp.catalog import DEFAULT_MARKETPLACE

        def store() -> Any:
            auth = self.auth
            if auth is None:
                raise service.ServiceError("no database", "db.connect")
            return auth.store
        return Staff(self.company_dir, store, DEFAULT_MARKETPLACE)

    def database(self) -> Optional[str]:
        """The Django connection alias of the company's database, or None while there is none."""
        auth = self.auth
        return auth.store.alias if auth is not None else None

    def accounts_exist(self) -> bool:
        auth = self.auth
        try:
            return auth is not None and auth.has_accounts()
        except Exception:  # noqa: BLE001 — the database away: nobody can sign in
            return False

    def public_host(self) -> str:
        """The web pages' own address on the internet (HRAPP_PUBLIC_URL, or company.yaml `web: public_url`), served
        through Caddy on this computer; "" when they are reached on this computer only."""
        if self._company_dir is None:
            return ""
        env = os.environ.get("HRAPP_PUBLIC_URL", "")
        f = self._company_dir / "company.yaml"
        try:
            stamp = (env, str(f), f.stat().st_mtime_ns)
        except OSError:
            stamp = (env, "", 0)
        if self._public_seen != stamp:
            from hrapp.public import urlhost
            url = env or (service.web_settings(self._company_dir)["public_url"] if stamp[2] else "")
            self._public_seen, self._public_host = stamp, (urlhost(url) if url else "")
        return self._public_host

    def company_name(self) -> str:
        try:
            import yaml
            data = yaml.safe_load((self._company_dir / "company.yaml").read_text(encoding="utf-8")) or {}
            return str((data.get("company") or {}).get("name") or "")
        except Exception:  # noqa: BLE001 — no company yet: the page shows the app's name
            return ""

    def brand(self) -> Dict[str, Any]:
        """company.yaml `brand:` for the pages: name, letters, colour, languages, and whether a logo picture is there
        (served at /brand/logo). Read again when company.yaml changes."""
        out: Dict[str, Any] = {"name": "HR", "short": "HR", "color": "#2D4BD8", "languages": ["uz", "ru"], "logo": False, "photo": False,
                               "company": "", "language": "uz", "timezone": "Asia/Tashkent", "currency": "UZS"}
        if self._company_dir is None:
            return out
        try:
            import yaml
            data = yaml.safe_load((self._company_dir / "company.yaml").read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001 — no company.yaml: the app's own name
            return out
        b, c = data.get("brand") or {}, data.get("company") or {}
        for key in ("name", "short", "color", "support_email"):
            if isinstance(b.get(key), str) and b[key].strip():
                out[key] = b[key].strip()
        langs = [x for x in (b.get("languages") or []) if x in ("uz", "ru", "en")]
        out["languages"] = langs or out["languages"]
        out["logo"] = self.logo_path() is not None
        out["photo"] = self.photo_path() is not None
        out["company"] = str(c.get("name") or "")
        for key in ("language", "timezone", "currency"):
            if c.get(key):
                out[key] = str(c[key])
        return out

    def logo_path(self) -> Optional[Path]:
        """The company's logo picture (company.yaml brand.logo), only a file inside the company's folder."""
        return self._brand_file("logo", LOGO_TYPES)

    def photo_path(self) -> Optional[Path]:
        """The photo beside the sign-in form (company.yaml brand.photo), only a file inside the company's folder."""
        return self._brand_file("photo", PHOTO_TYPES)

    def _brand_file(self, key: str, types: Dict[str, str]) -> Optional[Path]:
        if self._company_dir is None:
            return None
        try:
            import yaml
            data = yaml.safe_load((self._company_dir / "company.yaml").read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001
            return None
        name = str((data.get("brand") or {}).get(key) or "")
        if not name:
            return None
        path = (self._company_dir / name).resolve()
        if self._company_dir not in path.parents or not path.is_file() or path.suffix.lower() not in types:
            return None
        return path

    def close(self) -> None:
        self.stopping.set()
        if getattr(self, "_auth", None) is not None and not self._auth_fixed:
            self._auth.close()
