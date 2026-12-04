"""The platform's own `./manage.py check` findings (agentco.W…), next to Django's."""

from __future__ import annotations

from typing import Any, List

from django.conf import settings
from django.core.checks import CheckMessage, Tags, Warning, register


@register(Tags.security)
def secret_key(app_configs: Any, **kwargs: Any) -> List[CheckMessage]:
    if getattr(settings, "SECRET_KEY_MISSING", False):
        return [Warning("DJANGO_SECRET_KEY is not set: a random key is used, so everyone signs in again after a restart.",
                        hint="./bin/agentco doctor makes it in the company's .env (the setup does, for a new company).",
                        id="agentco.W001")]
    return []
