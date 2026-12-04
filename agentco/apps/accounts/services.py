"""What signing in needs outside a web request (docs/web-access.md, decisions/011, 015): the command line
(`agentco users`), the setup (the owner's first account: seed_owner), the pages' server (whether anyone can sign in
yet: Auth) and the nightly upkeep (Sessions.purge) — each on a Store's own database. A request's sign-in is Django's
(backends.py, sessions.py, middleware.py, views.py); the rules both keep are rules.py, passwords.py and permissions.py.

One mechanism, two kinds of people, kept apart:
- staff (the owner, managers, our team) sign in with a web account of their own (user name or e-mail + password) and
  get the permissions of their roles: monitoring, settings, agents, company data;
- the people who talk to the agents are not web accounts. They are the company's `people:` (participants in the
  database), known by their Telegram account; a page for talking to the agents will sign them in through Telegram into
  the same sessions table (realm 'member'), and what they may ask stays their `can_ask` (CompanyAPI), as on every front.
Both get sessions from the same table with the same protections (hashed tokens, expiry, revocation), but a member
session never carries staff permissions, and a staff account is never a way to talk to the agents as someone else.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .permissions import Principal
from .rules import AccountError, temporary_password
from .sessions import KEEP_DAYS


class Accounts:
    """A Store's door to the web accounts (WebUserManager), with the answers the command line has always had."""

    def __init__(self, store):
        self.store = store
        self.sessions = Sessions(store)

    def _users(self) -> Any:
        from .models import WebUser
        return self.store.manager(WebUser)

    # ---------------------------------------------------------------- reading
    def count(self) -> int:
        """Active accounts. None yet = the company is still set up with the terminal's one-time key."""
        with self.store.using():
            return self._users().active_count()

    def get(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self.store.using():
            return self._users().account(user_id)

    def find(self, login: str) -> Optional[Dict[str, Any]]:
        """By user name or e-mail, any case."""
        with self.store.using():
            user = self._users().by_login(login)
            return self._users().account(user.id) if user is not None else None

    def list(self) -> List[Dict[str, Any]]:
        with self.store.using():
            return self._users().everyone()

    def roles(self) -> List[Dict[str, Any]]:
        from .models import Role
        with self.store.using():
            return self.store.manager(Role).listing()

    # ---------------------------------------------------------------- signing in
    def authenticate(self, login: str, password: str, ip: Optional[str] = None) -> Tuple[Optional[Dict[str, Any]], str]:
        """(account, 'ok') or (None, why): 'bad' (no such account, or a wrong password: the same answer for both),
        'locked' (too many wrong passwords: wait LOCK_MINUTES) or 'disabled' (the right password of a disabled
        account). WebUserManager.sign_in."""
        with self.store.using():
            user, why = self._users().sign_in(login, password, ip)
            return (self._users().account(user.id), why) if user is not None else (None, why)

    def check_password(self, user_id: int, password: str) -> bool:
        with self.store.using():
            user = self._users().filter(id=int(user_id)).first()
            return user is not None and user.check_password(password)

    # ---------------------------------------------------------------- changing
    def create(self, username: str, password: str, display_name: Optional[str] = None, email: Optional[str] = None,
               roles: Iterable[str] = ("viewer",), by: Optional[int] = None, temporary: bool = False) -> Dict[str, Any]:
        """A new active account. `temporary`: they must choose their own password at the first sign-in."""
        with self.store.using():
            user = self._users().create_user(username, password, display_name, email, roles, by, temporary)
            return self._users().account(user.id)

    def set_password(self, user_id: int, password: str, by: Optional[int] = None, temporary: bool = False,
                     keep_session: Optional[int] = None) -> None:
        """A new password; every other session of the account ends. `temporary`: they must replace it at sign-in."""
        with self.store.using():
            self._users().must(user_id).change_password(password, by=by, temporary=temporary, keep_session=keep_session)

    def update(self, user_id: int, display_name: Optional[str] = None, email: Optional[str] = "",
               by: Optional[int] = None) -> Dict[str, Any]:
        """The name shown, and the e-mail (None removes it; '' leaves it)."""
        with self.store.using():
            self._users().update_profile(user_id, display_name, email, by)
            return self._users().account(user_id)

    def set_status(self, user_id: int, status: str, by: Optional[int] = None) -> None:
        with self.store.using():
            self._users().set_status(user_id, status, by)

    def set_roles(self, user_id: int, roles: Iterable[str], by: Optional[int] = None) -> None:
        """Replace an account's roles. Takes effect on its next request: permissions are read for each request."""
        with self.store.using():
            self._users().set_roles(user_id, roles, by)

    def set_departments(self, user_id: int, departments: Optional[Iterable[str]], by: Optional[int] = None) -> None:
        """Limit an account to these departments (None: every department). Takes effect on its next request."""
        with self.store.using():
            self._users().set_departments(user_id, departments, by)

    def audit(self, kind: str, detail: Dict[str, Any]) -> None:
        from .managers import audit
        with self.store.using() as db:
            audit(kind, db, **detail)


class Sessions:
    """A Store's handle on web_sessions for what runs outside a request: `agentco users signout` and the nightly upkeep.
    Signing in, a session's life and its CSRF value are Django's sessions (sessions.py), on the same table and rules."""

    def __init__(self, store):
        self.store = store

    def _sessions(self) -> Any:
        from .models import WebSession
        return self.store.manager(WebSession)

    def end_user(self, user_id: int, keep: Optional[int] = None) -> int:
        """Sign a web account out everywhere (except the session `keep`)."""
        with self.store.using():
            return self._sessions().end_user(user_id, keep)

    def purge(self, days: int = KEEP_DAYS) -> int:
        """The nightly clean-up: sessions that ended more than `days` ago."""
        with self.store.using():
            return self._sessions().purge(days)


class Auth:
    """A company's web accounts and sessions on its own database, for the commands and the pages' server (a request's
    sign-in is Django's: agentco/apps/accounts)."""

    def __init__(self, store):
        self.store = store
        self.accounts = Accounts(store)
        self.sessions = Sessions(store)
        self._any = False

    def has_accounts(self) -> bool:
        """Whether anyone can sign in yet (until then the terminal's one-time key opens the pages). Asked again on every
        request until the answer is yes — an account seeded from another process closes the key at once — and then
        remembered for this process."""
        if not self._any:
            self._any = self.accounts.count() > 0
        return self._any

    def note_account(self) -> None:
        """An account was just made: from now on everyone signs in (no waiting for the next count)."""
        self._any = True

    def close(self) -> None:
        self.store.close()


def auth_for(company_dir) -> Optional[Auth]:
    """The web sign-in of the company in `company_dir`, or None when it has no database yet (a fresh server: the
    setup page then runs on the terminal's one-time key). The schema is brought up to date first (migration 0007)."""
    from agentco import service
    try:
        return Auth(service.company_store(company_dir, migrate=True, pool_max=3))
    except service.ServiceError:
        return None


CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                    ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                     "u", "f", "x", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))


def login_name(name: str) -> str:
    """A user name from a person's name: the first name in small Latin letters ("Отабек Каримов" → "otabek")."""
    first = (name.split() or [""])[0].lower()
    latin = "".join(CYRILLIC.get(ch, ch) for ch in first)
    latin = unicodedata.normalize("NFKD", latin).encode("ascii", "ignore").decode("ascii")
    clean = re.sub(r"[^a-z0-9._-]", "", latin).strip("._-")
    return clean if len(clean) >= 2 else ""


def seed_owner(company_dir, username: Optional[str] = None, name: Optional[str] = None,
               auth: Optional[Auth] = None) -> Optional[Tuple[Dict[str, Any], str]]:
    """Seed the company's first web account, its owner: named after company.yaml's owner (or `username`/`name`),
    with a one-time password to be replaced at the first sign-in. Returns (account, one-time password), or None when
    the company has web accounts already or no database yet. There is no sign-up page: accounts are seeded here
    (`agentco users seed`, the end of setup) and added by an owner."""
    own = auth is None
    if own:
        auth = auth_for(company_dir)
        if auth is None:
            return None
    try:
        if auth.accounts.count():
            return None
        from agentco.resolver import load_company
        people = load_company(Path(company_dir) / "company.yaml").people
        owner = next((p for p in people if p.owner), None)
        shown = " ".join((name or (owner.name if owner else "") or "Owner").split())
        base = (username or login_name(shown) or "owner").strip().lower()
        password = temporary_password()
        for candidate in [base] + [f"{base}{i}" for i in range(2, 10)]:      # a disabled account may hold the name
            try:
                user = auth.accounts.create(candidate, password, shown, None, ["owner"], temporary=True)
            except AccountError as exc:
                if exc.code == "user.taken":
                    continue
                raise
            auth.note_account()
            auth.accounts.audit("auth.seeded", {"user": user["username"]})
            return user, password
        raise AccountError("user.taken")
    finally:
        if own:
            auth.close()


def describe(principal: Optional[Principal], csrf: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """What the pages are told about the person signed in."""
    if principal is None:
        return None
    return {"realm": principal.realm, "id": principal.id, "name": principal.name, "username": principal.username,
            "roles": list(principal.roles), "permissions": list(principal.allowed()),
            "departments": None if principal.departments is None else sorted(principal.departments),
            "must_change_password": principal.must_change_password, "csrf": csrf}
