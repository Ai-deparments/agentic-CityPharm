"""The queries on web accounts, roles and sessions (models.py) — the one place signing in, accounts and sessions touch
the database, for Django's own views (views.py, sessions.py) and for the commands' and setup's (services.py) alike.

Each manager works on the database it was given (`Model.objects.db_manager(alias)`: see agentco/runtime/store.py), and
everything it touches follows it — the audit row of a sign-in goes to the same database as the sign-in.
"""

from __future__ import annotations

import secrets
from collections import defaultdict
from datetime import timedelta
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, models, transaction
from django.db.models import Case, Count, F, Q, Value, When
from django.db.models.functions import Lower, Now
from django.utils import timezone

from . import rules
from agentco.apps.accounts.rules import AccountError, clean_departments, clean_email, clean_username
from agentco.apps.accounts.passwords import PasswordError, problem
from agentco.apps.accounts.permissions import known

LOCK = timedelta(minutes=rules.LOCK_MINUTES)
ACCOUNT = ("id", "username", "email", "display_name", "status", "must_change_password", "failed_logins", "locked_until",
           "password_changed_at", "created_at", "departments")
_DUMMY: Optional[str] = None


def audit(kind: str, using: str = "default", /, **detail: Any) -> None:
    """A sign-in or account event for the record (agent `web`): names and addresses, never a password. `kind` and
    `using` are positional, so a detail may itself be called kind (a spreadsheet's kind, for example)."""
    from agentco.apps.operations.models import AuditEntry
    AuditEntry.objects.db_manager(using).record("web", kind, {k: v for k, v in detail.items() if v is not None})


def burn(password: str) -> None:
    """Spend the time a real check takes, for a name with no account: how long a sign-in takes must not tell whether
    the account exists."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = make_password(secrets.token_hex(16))
    check_password(password, _DUMMY)


class RoleManager(models.Manager):
    def ids(self, roles: Iterable[str]) -> List[int]:
        """The ids of these role keys; AccountError when none is given or one does not exist."""
        wanted = sorted({str(r).strip().lower() for r in roles if str(r).strip()})
        if not wanted:
            raise AccountError("role.none")
        found = dict(self.filter(key__in=wanted).values_list("key", "id"))
        missing = [r for r in wanted if r not in found]
        if missing:
            raise AccountError("role.unknown", role=", ".join(missing))
        return [found[r] for r in wanted]

    def grants_for(self, roles: Iterable[str]) -> FrozenSet[str]:
        """The permission keys these role keys grant together (a key that is no role gives nothing: ids() refuses it)."""
        wanted = {str(r).strip().lower() for r in roles if str(r).strip()}
        return known(self.filter(key__in=wanted).values_list("grants__permission", flat=True))

    def grants_of(self, user_id: int) -> Tuple[Tuple[str, ...], FrozenSet[str]]:
        """(the account's role keys, the permission keys they grant). A grant for a permission no code checks gives
        nothing."""
        rows = list(self.filter(member_links__user_id=user_id).values_list("key", "grants__permission"))
        return tuple(sorted({key for key, _ in rows})), known(p for _, p in rows)

    def listing(self) -> List[Dict[str, Any]]:
        """Every role with its permission keys and how many accounts hold it (the Accounts page)."""
        from .models import RolePermission
        grants: Dict[int, List[str]] = defaultdict(list)
        for role_id, permission in RolePermission.objects.using(self.db).values_list("role_id", "permission"):
            grants[role_id].append(permission)
        return [{"key": r["key"], "name": r["name"], "description": r["description"], "builtin": r["builtin"],
                 "permissions": sorted(grants[r["id"]]), "members": r["members"]}
                for r in self.annotate(members=Count("member_links__user_id", distinct=True)).order_by("id")
                .values("id", "key", "name", "description", "builtin", "members")]


class WebUserManager(BaseUserManager):
    # ---------------------------------------------------------------- reading
    def by_login(self, login: str) -> Any:
        """The account with this user name or e-mail, in any case."""
        login = (login or "").strip().lower()[:254]
        if not login:
            return None
        if "@" in login:                                    # through the index on lower(email)
            return self.annotate(email_lower=Lower("email")).filter(email_lower=login).first()
        return self.filter(username=login).first()

    def get_by_natural_key(self, username: Optional[str]) -> Any:
        return self.get(username=(username or "").strip().lower())

    def active_count(self) -> int:
        """Active accounts. None yet = the company is still set up with the terminal's one-time key."""
        return self.filter(status="active").count()

    def account(self, user_id: int) -> Optional[Dict[str, Any]]:
        """One account as the pages show it (never its password hash), with its role keys."""
        from .models import Role
        row = self.filter(id=int(user_id)).values(*ACCOUNT, last_login_at=F("last_login")).first()
        if row is not None:
            row["roles"] = sorted(Role.objects.using(self.db).filter(member_links__user_id=row["id"]).values_list("key", flat=True))
        return row

    def everyone(self) -> List[Dict[str, Any]]:
        """Every account with its role keys and how many live sessions it has (the Accounts page)."""
        from .models import UserRole
        roles: Dict[int, set] = defaultdict(set)
        for user_id, key in UserRole.objects.using(self.db).values_list("user_id", "role__key"):
            roles[user_id].add(key)
        live = Count("sessions", filter=Q(sessions__revoked_at__isnull=True, sessions__expires_at__gt=Now()), distinct=True)
        users = list(self.annotate(live_sessions=live).order_by("status", "display_name")
                     .values(*ACCOUNT, "live_sessions", last_login_at=F("last_login")))
        for u in users:
            u["sessions"] = u.pop("live_sessions")
            u["roles"] = sorted(roles[u["id"]])
        return users

    # ---------------------------------------------------------------- signing in
    def sign_in(self, login: str, password: str, ip: Optional[str] = None) -> Tuple[Any, str]:
        """(account, 'ok') or (None, why): 'bad' (no such account, or a wrong password: the same answer and the same
        time for both), 'locked' (MAX_FAILURES wrong passwords in a row: it waits LOCK_MINUTES, even for the right
        one) or 'disabled' (the right password of a disabled account). A hash made with older costs is renewed.
        Every attempt is audited, never with the password."""
        user = self.by_login(login)
        if user is None or not user.password:
            burn(password)
            audit("auth.login_failed", self.db, login=(login or "")[:80], why="unknown", ip=ip)
            return None, "bad"
        if user.locked_until is not None and user.locked_until > timezone.now():
            burn(password)
            audit("auth.login_failed", self.db, user=user.username, why="locked", ip=ip)
            return None, "locked"
        if not user.check_password(password):
            self.filter(pk=user.pk).update(
                failed_logins=F("failed_logins") + 1, updated_at=Now(),
                locked_until=Case(When(failed_logins__gte=rules.MAX_FAILURES - 1, then=Value(timezone.now() + LOCK)),
                                  default=F("locked_until")))
            user.refresh_from_db(fields=["failed_logins", "locked_until"])
            locked = user.locked_until is not None and user.locked_until > timezone.now()
            audit("auth.login_failed", self.db, user=user.username, why="password", ip=ip, failures=user.failed_logins)
            return None, "locked" if locked else "bad"
        if not user.is_active:
            audit("auth.login_failed", self.db, user=user.username, why="disabled", ip=ip)
            return None, "disabled"
        now = timezone.now()
        self.filter(pk=user.pk).update(failed_logins=0, locked_until=None, last_login=now)
        user.failed_logins, user.locked_until, user.last_login = 0, None, now
        audit("auth.login", self.db, user=user.username, ip=ip)
        return user, "ok"

    # ---------------------------------------------------------------- changing
    def create_user(self, username: str, password: str, display_name: Optional[str] = None, email: Optional[str] = None,
                    roles: Iterable[str] = ("viewer",), by: Optional[int] = None, temporary: bool = False,
                    departments: Optional[Iterable[str]] = None, relaxed: bool = False) -> Any:
        """A new active account. `temporary`: they must choose their own password at the first sign-in.
        `departments`: limited to these (None: every department). `relaxed`: an admin typed this password for the
        account (not their own sign-in), so a simple one is allowed (passwords.problem)."""
        from .models import Role, UserRole
        name = clean_username(username)
        mail = clean_email(email)
        limited = clean_departments(departments)
        shown = " ".join((display_name or "").split())[:200] or name
        code = problem(password, name, mail, relaxed=relaxed)
        if code:
            raise PasswordError(code)
        role_ids = Role.objects.db_manager(self.db).ids(roles)
        try:
            with transaction.atomic(using=self.db):
                user = self.create(username=name, email=mail, display_name=shown, password=make_password(password),
                                   status="active", must_change_password=temporary, failed_logins=0,
                                   password_changed_at=timezone.now(), created_by_id=by, departments=limited)
                UserRole.objects.using(self.db).bulk_create(
                    [UserRole(user=user, role_id=rid, granted_by_id=by) for rid in role_ids])
        except IntegrityError as exc:
            raise AccountError("user.email_taken" if "email" in str(exc) else "user.taken") from None
        audit("auth.user_created", self.db, user=name, roles=sorted({str(r).strip().lower() for r in roles}),
              departments=limited, by=by)
        user.refresh_from_db()
        return user

    def create_superuser(self, username: str, password: str, display_name: Optional[str] = None,
                         email: Optional[str] = None, **extra: Any) -> Any:
        """An owner (Django's `createsuperuser` lands here; the platform seeds owners with `agentco users seed`)."""
        return self.create_user(username, password, display_name, email, roles=("owner",))

    def must(self, user_id: int) -> Any:
        user = self.filter(id=int(user_id)).first()
        if user is None:
            raise AccountError("user.missing")
        return user

    def update_profile(self, user_id: int, display_name: Optional[str] = None, email: Optional[str] = "",
                       by: Optional[int] = None) -> None:
        """The name shown, and the e-mail (None removes it; '' leaves it)."""
        user = self.must(user_id)
        shown = " ".join((display_name or "").split())[:200] or user.display_name
        mail = user.email if email == "" else clean_email(email)
        try:
            with transaction.atomic(using=self.db):
                self.filter(id=user.id).update(display_name=shown, email=mail, updated_at=Now())
        except IntegrityError:
            raise AccountError("user.email_taken") from None
        audit("auth.user_changed", self.db, user=user.username, by=by)

    def set_status(self, user_id: int, status: str, by: Optional[int] = None) -> None:
        """Enable or disable an account (never the last active owner); a disabled one is signed out everywhere."""
        if status not in ("active", "disabled"):
            raise AccountError("user.status_bad")
        user = self.must(user_id)
        with transaction.atomic(using=self.db):
            if status == "disabled":
                self.keep_an_owner(user.id, losing=True)
            self.filter(id=user.id).update(status=status, failed_logins=0, locked_until=None, updated_at=Now())
        if status == "disabled":
            user.end_sessions()
        audit("auth.user_" + ("disabled" if status == "disabled" else "enabled"), self.db, user=user.username, by=by)

    def set_roles(self, user_id: int, roles: Iterable[str], by: Optional[int] = None) -> None:
        """Replace an account's roles (never taking the owner role from the last active owner). Takes effect on its
        next request: permissions are read for each request."""
        from .models import Role, UserRole
        user = self.must(user_id)
        wanted = sorted(set(roles))
        role_ids = Role.objects.db_manager(self.db).ids(wanted)
        with transaction.atomic(using=self.db):
            if "owner" not in wanted:
                self.keep_an_owner(user.id, losing=True)
            UserRole.objects.using(self.db).filter(user_id=user.id).delete()
            UserRole.objects.using(self.db).bulk_create([UserRole(user_id=user.id, role_id=rid, granted_by_id=by)
                                                          for rid in role_ids])
        audit("auth.roles_changed", self.db, user=user.username, roles=wanted, by=by)

    def set_departments(self, user_id: int, departments: Optional[Iterable[str]], by: Optional[int] = None) -> None:
        """Limit an account to these departments (None: every department; never the last active owner who sees them
        all). Applies at its next request, like a role."""
        user = self.must(user_id)
        limited = clean_departments(departments)
        with transaction.atomic(using=self.db):
            if limited is not None:
                self.keep_an_owner(user.id, losing=True)
            self.filter(id=user.id).update(departments=limited, updated_at=Now())
        audit("auth.departments_changed", self.db, user=user.username, departments=limited or "all", by=by)

    def keep_an_owner(self, user_id: int, losing: bool) -> None:
        """Refuse a change that would leave no active owner who sees every department (one limited to some keeps
        none of the owner's management: permissions.within). Locks the owner rows first (inside the caller's
        transaction), so two such changes at once cannot both pass."""
        owners = list(self.filter(role_links__role__key="owner", status="active", departments__isnull=True)
                      .select_for_update(of=("self",)).values_list("id", flat=True))
        if losing and owners == [user_id]:
            raise AccountError("owner.last")


class WebSessionManager(models.Manager):
    def open(self, realm: str, subject: int, token_hash: bytes, lifetime: timedelta, ip: Optional[str] = None,
             user_agent: Optional[str] = None, data: Optional[Dict[str, Any]] = None) -> Any:
        """A new session: realm `staff` (a web account) or `member` (a person who talks to the agents)."""
        if realm not in ("staff", "member"):
            raise ValueError(f"unknown realm {realm}")
        who = {"user_id": int(subject)} if realm == "staff" else {"participant_id": int(subject)}
        return self.create(token_hash=token_hash, realm=realm, expires_at=timezone.now() + lifetime,
                           ip=(ip or "")[:64] or None, user_agent=(user_agent or "")[:400] or None, data=data or {}, **who)

    def live(self, token_hash: bytes, idle: timedelta) -> Any:
        """The session with this token hash, with its account, while it lives: not revoked, not past its lifetime,
        not idle longer than `idle`. None otherwise."""
        now = timezone.now()
        return (self.select_related("user")
                .filter(token_hash=token_hash, revoked_at__isnull=True, expires_at__gt=now, last_seen_at__gt=now - idle)
                .first())

    def touch(self, session_id: int, every: timedelta) -> None:
        """Note a request (last_seen_at), at most once per `every`."""
        self.filter(id=session_id, last_seen_at__lt=timezone.now() - every).update(last_seen_at=Now())

    def end(self, token_hash: bytes) -> bool:
        """Sign-out: the session ends now; its row stays for the record."""
        return self.filter(token_hash=token_hash, revoked_at__isnull=True).update(revoked_at=Now()) > 0

    def end_user(self, user_id: int, keep: Optional[int] = None) -> int:
        """Sign a web account out everywhere (except the session `keep`)."""
        live = self.filter(user_id=int(user_id), revoked_at__isnull=True)
        if keep is not None:
            live = live.exclude(id=keep)
        return live.update(revoked_at=Now())

    def of_user(self, user_id: int, idle: timedelta) -> List[Dict[str, Any]]:
        """Where an account is signed in now, the latest first."""
        now = timezone.now()
        return list(self.filter(user_id=int(user_id), revoked_at__isnull=True, expires_at__gt=now,
                                last_seen_at__gt=now - idle).order_by("-last_seen_at")
                    .values("id", "created_at", "last_seen_at", "expires_at", "ip", "user_agent"))

    def purge(self, days: int) -> int:
        """The nightly clean-up: sessions that ended more than `days` ago."""
        cutoff = timezone.now() - timedelta(days=int(days))
        return self.filter(Q(expires_at__lt=cutoff) | Q(revoked_at__lt=cutoff)).delete()[0]
