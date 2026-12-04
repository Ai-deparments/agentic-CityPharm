"""The platform's rule for a password, for Django's validate_password (forms, the back office)."""

from __future__ import annotations

from typing import Any

from django.core.exceptions import ValidationError

from agentco.apps.accounts.passwords import problem
from agentco.setup_text import text


class PlatformPasswordValidator:
    """At least 10 characters, not one of the most common, not the person's own name; no composition rules
    (NIST SP 800-63B; agentco/apps/accounts/passwords.problem)."""

    def validate(self, password: str, user: Any = None) -> None:
        code = problem(password, getattr(user, "username", "") or "", getattr(user, "email", None))
        if code:
            raise ValidationError(text(code, "en"), code=code)

    def get_help_text(self) -> str:
        return "At least 10 characters; a few words together work well. Not a common password, not your own name."
