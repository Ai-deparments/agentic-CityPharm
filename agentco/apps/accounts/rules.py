"""The rules of a web account (web_users and their roles, migration 0007): its name, its e-mail, how many wrong passwords
lock it and for how long, a one-time password. The models and their managers keep them (models.py, managers.py).

Authentication only: who is this, and is the password right. What an account may do is its roles' permissions
(permissions.py). Every change is written to the audit log (agent 'web', kinds 'auth.*'), without
passwords. An account is disabled, never deleted, so the audit keeps meaning something; the last active owner can be
neither disabled nor lose the owner role, nor be limited to some departments, so the company never locks itself out
(the server's command line can always add an owner: `agentco users add NAME --role owner`).

"""

from __future__ import annotations

import re
import secrets
from typing import Any, Iterable, List, Optional

USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,62}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEPARTMENT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_FAILURES = 5                  # wrong passwords in a row before the account waits
LOCK_MINUTES = 15


class AccountError(ValueError):
    """A change that cannot be made; `code` is a setup_text key (user.taken, owner.last …)."""

    def __init__(self, code: str, **detail: Any):
        super().__init__(code)
        self.code, self.detail = code, detail


def temporary_password() -> str:
    """A password for someone to use once and replace: 4 groups of 4 unambiguous characters (about 95 bits)."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))


def clean_username(value: str) -> str:
    name = (value or "").strip().lower()
    if not USERNAME.fullmatch(name):
        raise AccountError("user.name_bad")
    return name


def clean_email(value: Optional[str]) -> Optional[str]:
    email = (value or "").strip()
    if not email:
        return None
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise AccountError("user.email_bad")
    return email


def clean_departments(value: Optional[Iterable[Any]]) -> Optional[List[str]]:
    """The departments an account is limited to, sorted; None (or nothing chosen) is every department. Whether each
    is one of the company's is the caller's to check (company.yaml is not in the database)."""
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise AccountError("user.departments_bad")
    found = sorted({str(d).strip().lower() for d in value if str(d).strip()})
    if not found:
        return None
    if len(found) > 100 or not all(DEPARTMENT.fullmatch(d) for d in found):
        raise AccountError("user.departments_bad")
    return found
