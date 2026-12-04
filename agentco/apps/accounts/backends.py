"""Django's authenticate() for web accounts: WebUserManager.sign_in (the lock after wrong passwords, the same time for
unknown names, an audit row for every attempt), at most LOGIN_THROTTLE attempts a minute from one address. What an
account may do is WebUser.has_perm (its roles' permission keys)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, Optional

from django.contrib.auth.backends import BaseBackend
from django.http import HttpRequest

from .models import WebUser


class Throttle:
    """At most `limit` attempts per `window` seconds for one key (an IP address): slows down password guessing from
    one place, on top of each account's own lock after MAX_FAILURES wrong passwords."""

    def __init__(self, limit: int = 10, window: float = 60.0):
        self.limit, self.window = limit, window
        self.hits: Dict[str, Deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            hits = self.hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            if len(self.hits) > 10000:                # never grows without bound
                for k in [k for k, v in self.hits.items() if not v or now - v[-1] > self.window]:
                    del self.hits[k]
            return True

    def retry_after(self, key: str) -> int:
        with self.lock:
            hits = self.hits.get(key)
            return max(1, int(self.window - (time.monotonic() - hits[0]))) if hits else 0


LOGIN_THROTTLE = Throttle(limit=10, window=60)      # sign-in attempts per address per minute (one web process)


class AccountBackend(BaseBackend):
    def authenticate(self, request: Optional[HttpRequest], username: Optional[str] = None,
                     password: Optional[str] = None, **kwargs: Any) -> Optional[WebUser]:
        if username is None or password is None:
            return None
        ip = getattr(request, "client_ip", None)
        if ip is not None and not LOGIN_THROTTLE.allow(ip):
            return None
        user, _ = WebUser.objects.sign_in(username, password, ip)
        return user

    def get_user(self, user_id: Any) -> Optional[WebUser]:
        user = WebUser.objects.filter(pk=user_id).first()
        return user if user is not None and user.is_active else None
