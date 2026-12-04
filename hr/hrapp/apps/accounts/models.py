"""Staff web accounts, their roles and what each role may do, and signed-in browsers (hrapp/runtime/migrations 0007
and 0010; docs/web-access.md).

    WebUser ──< UserRole >── Role ──< RolePermission      an account, its roles, and the permission keys they grant
    WebSession                                            a signed-in browser (staff, or later a member)

The rules live here, next to the data they guard (decisions/015):
- an account signs in by user name or e-mail; MAX_FAILURES wrong passwords in a row lock it for LOCK_MINUTES; an
  unknown name takes as long as a wrong password and gets the same answer (WebUserManager.sign_in);
- passwords are Argon2id hashes (hashers.py), chosen by the platform's rule (hrapp/apps/accounts/passwords.problem);
- an account is disabled, never deleted, so the audit keeps meaning something; the last active owner can be neither
  disabled nor lose the owner role, so the company never locks itself out;
- a permission is a key the code checks (hrapp/apps/accounts/permissions.py lists them); roles are bundles of keys in the
  database, so a new role or grant is a row; '*' grants every key, 'area.*' every key of one area;
- an account may be limited to some departments (`departments`; docs/web-access.md → Departments): it then keeps of
  its roles only what concerns those departments (permissions.within) and the monitor shows it their work alone;
- every change is audited (agent `web`, kinds `auth.*`), never with a password.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Iterable, Optional, Tuple

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.postgres.fields import ArrayField
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Func, Q
from django.db.models.functions import Cast, Length, Lower, Now
from django.db.models.lookups import GreaterThanOrEqual, LessThanOrEqual
from django.utils import timezone

from hrapp.apps.core.db import length_at_most, length_between, length_is, null_or, same
from hrapp.apps.accounts.passwords import PasswordError, problem
from hrapp.apps.accounts.permissions import PERMISSIONS, Principal, allows, within

from .managers import RoleManager, WebSessionManager, WebUserManager, audit

USERNAME = r"^[a-z0-9][a-z0-9._-]{1,62}$"
MAX_DEPARTMENTS = 100


class Role(models.Model):
    """A bundle of permission keys (owner: '*'; admin; viewer; and any a company adds). Built-in roles change only by
    migration."""

    id = models.BigAutoField(primary_key=True)
    key = models.TextField(unique=True)
    name = models.TextField()
    description = models.TextField(db_default="", blank=True)
    builtin = models.BooleanField(db_default=False)
    created_at = models.DateTimeField(db_default=Now())

    objects = RoleManager()

    class Meta:
        db_table = "web_roles"
        constraints = [
            models.CheckConstraint(condition=Q(key__regex=r"^[a-z][a-z0-9_-]{1,40}$"), name="web_roles_key_check"),
            models.CheckConstraint(condition=length_between("name", 1, 100), name="web_roles_name_check"),
        ]

    def permissions(self) -> List[str]:
        return sorted(self.grants.values_list("permission", flat=True))

    def __str__(self) -> str:
        return self.name


class RolePermission(models.Model):
    """One permission key a role grants: 'area.action', 'area.section.action' (the HR module's keys), 'area.*' or '*'."""

    pk = models.CompositePrimaryKey("role_id", "permission")
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="grants")
    permission = models.TextField()

    class Meta:
        db_table = "web_role_permissions"
        constraints = [models.CheckConstraint(
            condition=Q(permission="*") | Q(permission__regex=r"^[a-z][a-z_]*(\.[a-z_]+)?\.([a-z_]+|\*)$"),
            name="web_role_permissions_permission_check")]

    def __str__(self) -> str:
        return f"{self.role_id}: {self.permission}"


class WebUser(AbstractBaseUser):
    """A staff web account: the owner, managers, our team. Signs in with a user name or e-mail and a password."""

    class Status(models.TextChoices):
        ACTIVE = "active"
        DISABLED = "disabled"

    id = models.BigAutoField(primary_key=True)
    username = models.TextField(unique=True, validators=[RegexValidator(USERNAME)])
    email = models.TextField(null=True, blank=True)
    display_name = models.TextField()
    password = models.TextField("password", db_column="password_hash", null=True, blank=True)   # a hash; never a password
    status = models.TextField(choices=Status.choices, db_default="active")
    must_change_password = models.BooleanField(db_default=False)
    failed_logins = models.IntegerField(db_default=0)                  # wrong passwords in a row
    locked_until = models.DateTimeField(null=True, blank=True)
    last_login = models.DateTimeField("last sign-in", db_column="last_login_at", null=True, blank=True)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())
    created_by = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, db_column="created_by",
                                   related_name="+")
    # NULL: every department; else the company.yaml department ids it is limited to (no foreign key: they are not rows)
    departments = ArrayField(models.TextField(), null=True, blank=True)

    USERNAME_FIELD = "username"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["display_name"]

    objects = WebUserManager()

    class Meta:
        db_table = "web_users"
        verbose_name = "web account"
        constraints = [
            models.UniqueConstraint(Lower("email"), condition=Q(email__isnull=False), name="web_users_email"),
            models.CheckConstraint(condition=Q(username__regex=USERNAME), name="web_users_username_check"),
            models.CheckConstraint(
                condition=null_or("email", Q(LessThanOrEqual(Length("email"), 254))
                                  & Q(email__regex=r"^[^@[:space:]]+@[^@[:space:]]+$")),
                name="web_users_email_check"),
            models.CheckConstraint(condition=length_between("display_name", 1, 200), name="web_users_display_name_check"),
            models.CheckConstraint(condition=null_or("password", Q(password__regex=r"^[a-z][a-z0-9_]*\$[a-z0-9-]+\$")),
                                   name="web_users_password_hash_check"),
            models.CheckConstraint(condition=Q(status__in=["active", "disabled"]), name="web_users_status_check"),
            models.CheckConstraint(condition=Q(failed_logins__gte=0), name="web_users_failed_logins_check"),
            models.CheckConstraint(                     # cardinality: an empty array is 0, where its length is NULL
                condition=null_or("departments",
                                  Q(GreaterThanOrEqual(Func(F("departments"), function="cardinality",
                                                            output_field=models.IntegerField()), 1))
                                  & Q(LessThanOrEqual(Func(F("departments"), function="cardinality",
                                                           output_field=models.IntegerField()), MAX_DEPARTMENTS))),
                name="web_users_departments_check"),
        ]

    def __str__(self) -> str:
        return f"{self.display_name} ({self.username})"

    # -------------------------------------------------------------------------------------------- who they are
    @property
    def is_active(self) -> bool:                                       # type: ignore[override]
        return self.status == self.Status.ACTIVE

    @property
    def is_staff(self) -> bool:
        """May open the back office (/admin): an active account with `backoffice.view`, its own password chosen."""
        return self.is_active and not self.must_change_password and self.has_perm("backoffice.view")

    def get_full_name(self) -> str:
        return self.display_name

    def get_short_name(self) -> str:
        return self.username

    def has_usable_password(self) -> bool:
        return bool(self.password)

    def set_unusable_password(self) -> None:
        self.password = None                    # no password: nobody signs in with this account (only hashes are stored)

    # -------------------------------------------------------------------------------------------- what they may do
    def _grants(self) -> Tuple[Tuple[str, ...], FrozenSet[str]]:
        """(role keys, permission keys), read once per request (a role change applies at the next one); for an account
        limited to some departments, only what its roles give within them (permissions.within)."""
        cached = getattr(self, "_grants_cache", None)
        if cached is None:
            roles, grants = Role.objects.db_manager(self._state.db or "default").grants_of(self.id)
            cached = self._grants_cache = (roles, within(grants, self.limited_to()))
        return cached

    def limited_to(self) -> Optional[FrozenSet[str]]:
        """The departments this account is limited to; None: every department."""
        return None if self.departments is None else frozenset(self.departments)

    def roles(self) -> Tuple[str, ...]:
        return self._grants()[0]

    def has_perm(self, perm: str, obj: Any = None) -> bool:
        """A permission key (hrapp/apps/accounts/permissions.py), or a Django model permission for the back office: viewing
        needs `backoffice.view`; adding, changing and deleting are never allowed there. An unknown key raises
        KeyError: a misspelt check must fail loudly, not quietly allow or deny."""
        if not self.is_active:
            return False
        if perm in PERMISSIONS:
            return allows(self._grants()[1], perm)
        codename = perm.partition(".")[2]
        if codename.startswith("view_"):
            return allows(self._grants()[1], "backoffice.view")
        if codename.startswith(("add_", "change_", "delete_")):
            return False
        raise KeyError(f"unknown permission '{perm}' (hrapp/apps/accounts/permissions.py)")

    def has_perms(self, perm_list: Iterable[str], obj: Any = None) -> bool:
        return all(self.has_perm(p, obj) for p in perm_list)

    def has_module_perms(self, app_label: str) -> bool:
        return self.is_active and allows(self._grants()[1], "backoffice.view")

    def principal(self, session_id: Optional[int] = None) -> Principal:
        """This account as the platform's Principal (what hrapp/auth.describe tells the pages)."""
        roles, grants = self._grants()
        return Principal("staff", self.id, self.display_name, self.username, roles, grants, session_id,
                         bool(self.must_change_password), self.limited_to())

    # -------------------------------------------------------------------------------------------- changes
    def change_password(self, password: str, by: Optional[int] = None, temporary: bool = False,
                        keep_session: Optional[int] = None) -> None:
        """A new password (the platform's rule); every other session of the account ends. `temporary`: they must
        replace it at their next sign-in."""
        code = problem(password, self.username, self.email)
        if code:
            raise PasswordError(code)
        self.set_password(password)
        self.password_changed_at = timezone.now()
        self.must_change_password, self.failed_logins, self.locked_until = temporary, 0, None
        self.updated_at = timezone.now()
        self.save(update_fields=["password", "password_changed_at", "must_change_password", "failed_logins",
                                 "locked_until", "updated_at"])
        self.end_sessions(keep=keep_session)
        audit("auth.password_changed", self._state.db or "default", user=self.username, by=by, temporary=temporary)

    def end_sessions(self, keep: Optional[int] = None) -> int:
        """Sign this account out everywhere (except the session `keep`)."""
        return WebSession.objects.db_manager(self._state.db or "default").end_user(self.id, keep)


class UserRole(models.Model):
    """One role of one account."""

    pk = models.CompositePrimaryKey("user_id", "role_id")
    user = models.ForeignKey(WebUser, on_delete=models.CASCADE, related_name="role_links")
    role = models.ForeignKey(Role, on_delete=models.RESTRICT, related_name="member_links")
    granted_at = models.DateTimeField(db_default=Now())
    granted_by = models.ForeignKey(WebUser, on_delete=models.SET_NULL, null=True, blank=True, db_column="granted_by",
                                   related_name="+")

    class Meta:
        db_table = "web_user_roles"
        indexes = [models.Index(fields=["role"], name="web_user_roles_role")]     # who has this role

    def __str__(self) -> str:
        return f"{self.user_id}: {self.role_id}"


class WebSession(models.Model):
    """A signed-in browser. The cookie carries a random key; only its SHA-256 is kept, so this table cannot be used to
    sign in. A session ends at `expires_at` (7 days after the sign-in), after 12 hours without a request, or when
    revoked: sign-out, a password change, a disabled account (sessions.py)."""

    class Realm(models.TextChoices):
        STAFF = "staff"                          # a web account
        MEMBER = "member"                        # a person who talks to the agents (a future web chat)

    id = models.BigAutoField(primary_key=True)
    token_hash = models.BinaryField(unique=True)
    realm = models.TextField(choices=Realm.choices)
    user = models.ForeignKey(WebUser, on_delete=models.CASCADE, null=True, blank=True, related_name="sessions")
    participant = models.ForeignKey("people.Participant", on_delete=models.CASCADE, null=True, blank=True,
                                    related_name="web_sessions")
    created_at = models.DateTimeField(db_default=Now())
    last_seen_at = models.DateTimeField(db_default=Now())
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    ip = models.TextField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    data = models.JSONField(default=dict, blank=True)   # Django's session data: who signed in, the CSRF secret

    objects = WebSessionManager()

    class Meta:
        db_table = "web_sessions"
        verbose_name = "web session"
        constraints = [
            models.CheckConstraint(condition=length_is("token_hash", 32), name="web_sessions_token_hash_check"),
            models.CheckConstraint(condition=Q(realm__in=["staff", "member"]), name="web_sessions_realm_check"),
            models.CheckConstraint(condition=same(Q(realm="staff"), Q(user__isnull=False)), name="web_sessions_check"),
            models.CheckConstraint(condition=same(Q(realm="member"), Q(participant__isnull=False)),
                                   name="web_sessions_check1"),
            models.CheckConstraint(condition=Q(expires_at__gt=F("created_at")), name="web_sessions_check2"),
            models.CheckConstraint(condition=null_or("ip", length_at_most("ip", 64)), name="web_sessions_ip_check"),
            models.CheckConstraint(condition=null_or("user_agent", length_at_most("user_agent", 400)),
                                   name="web_sessions_user_agent_check"),
            models.CheckConstraint(condition=Q(LessThanOrEqual(Length(Cast("data", models.TextField())), 16384)),
                                   name="web_sessions_data_check"),
        ]
        indexes = [
            models.Index(fields=["user"], name="web_sessions_user", condition=Q(user__isnull=False)),   # sign out everywhere
            models.Index(fields=["participant"], name="web_sessions_participant", condition=Q(participant__isnull=False)),
            models.Index(fields=["expires_at"], name="web_sessions_expires"),                         # the nightly clean-up
        ]

    def __str__(self) -> str:
        return f"#{self.id} · {self.realm} · {self.ip or ''}"


def describe(user: WebUser, session_id: Optional[int], csrf: Optional[str]) -> Dict[str, Any]:
    """What the pages are told about the person signed in (hrapp/auth.describe: the same shape as before Django)."""
    from .services import describe as described
    return described(user.principal(session_id), csrf) or {}
