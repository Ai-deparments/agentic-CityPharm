"""Django's session API on the platform's sessions table (web_sessions; settings.SESSION_ENGINE points here).

As before Django (decisions/011):
- only signed-in browsers are kept: a visitor who has not signed in has no row and gets no cookie;
- the cookie carries a random 256-bit key and the table keeps only its SHA-256, so a copy of the database or a backup
  cannot be used to sign in;
- a session ends LIFETIME after the sign-in (never extended), after IDLE without a request, or when revoked: sign-out,
  a password change (the account's other sessions), a disabled account. An ended session's row stays KEEP_DAYS for
  the record (who was signed in, from where), then the nightly upkeep deletes it (clear_expired).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

from django.contrib.auth import SESSION_KEY
from django.contrib.sessions.backends.base import CreateError, SessionBase, UpdateError
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, IntegrityError, router, transaction
from django.utils import timezone

COOKIE = "agentco_session"               # over plain HTTP (this computer, an SSH tunnel)
SECURE_COOKIE = "__Host-agentco_session"  # over HTTPS: Secure, Path=/, no Domain — this site only
IDLE = timedelta(hours=12)
LIFETIME = timedelta(days=7)
TOUCH_SECONDS = 60                        # last_seen_at is written at most once a minute per session
KEEP_DAYS = 30                            # ended sessions stay this long (who was signed in, from where), then go


def digest(key: str) -> bytes:
    return hashlib.sha256(key.encode("ascii", "ignore")).digest()


class SessionStore(SessionBase):
    client: Tuple[Optional[str], Optional[str]] = (None, None)   # (address, browser): set by the middleware

    def __init__(self, session_key: Optional[str] = None):
        super().__init__(session_key)
        self.row_id: Optional[int] = None
        self._expires: Optional[datetime] = None

    @staticmethod
    def _model() -> Any:
        from .models import WebSession
        return WebSession

    def _get_new_session_key(self) -> str:
        return secrets.token_urlsafe(32)                # 256 bits (Django's own keys have about 165)

    def signed_in(self) -> bool:
        """Whether someone signed in on this session (without reading the database again)."""
        return bool((self._session_cache if hasattr(self, "_session_cache") else {}).get(SESSION_KEY))

    # --------------------------------------------------------------------------------------- reading
    def load(self) -> Dict[str, Any]:
        key = self.session_key
        try:
            row = self._model().objects.live(digest(key), IDLE) if key and len(key) <= 128 else None
        except (DatabaseError, ImproperlyConfigured):   # no database yet (a fresh server), or not reachable now
            row = None
        if row is None or row.realm != "staff" or row.user is None or row.user.status != "active":
            self._session_key = None                    # unknown, ended, expired, idle too long, or its account disabled
            return {}
        self.row_id, self._expires = row.id, row.expires_at
        self._model().objects.touch(row.id, timedelta(seconds=TOUCH_SECONDS))
        return dict(row.data or {})

    def exists(self, session_key: str) -> bool:
        return self._model().objects.filter(token_hash=digest(session_key)).exists()

    # --------------------------------------------------------------------------------------- writing
    def create(self) -> None:
        """A new key. Nothing is stored until someone signs in on it (save)."""
        self._session_key = self._get_new_session_key()
        self.row_id, self._expires = None, None
        self.modified = True

    def save(self, must_create: bool = False) -> None:
        if self.session_key is None:
            return self.create()
        data = self._get_session(no_load=must_create)
        user_id = data.get(SESSION_KEY)
        if not user_id:
            return                                      # nobody signed in: nothing is kept
        model = self._model()
        if self.row_id is None:
            ip, browser = self.client
            try:
                with transaction.atomic(using=router.db_for_write(model)):      # the database the row goes to
                    row = model.objects.open("staff", int(user_id), digest(self.session_key), LIFETIME, ip, browser, data)
            except IntegrityError:
                raise CreateError from None
            self.row_id, self._expires = row.id, row.expires_at
            return
        if not model.objects.filter(id=self.row_id, revoked_at__isnull=True).update(data=data):
            raise UpdateError                           # signed out elsewhere meanwhile

    def delete(self, session_key: Optional[str] = None) -> None:
        """Sign-out: the session ends now; its row stays for the record."""
        key = session_key or self.session_key
        if key:
            self._model().objects.end(digest(key))

    @classmethod
    def clear_expired(cls) -> None:
        """The nightly upkeep: sessions that ended more than KEEP_DAYS ago go."""
        cls._model().objects.purge(KEEP_DAYS)

    # --------------------------------------------------------------------------------------- expiry: fixed at sign-in
    def get_expiry_date(self, **kwargs: Any) -> datetime:
        return self._expires or (timezone.now() + LIFETIME)

    def get_expiry_age(self, **kwargs: Any) -> int:
        return max(0, int((self.get_expiry_date() - timezone.now()).total_seconds()))

    def set_expiry(self, value: Any) -> None:
        pass                                            # a session lasts LIFETIME from the sign-in, never more

    def get_expire_at_browser_close(self) -> bool:
        return False
