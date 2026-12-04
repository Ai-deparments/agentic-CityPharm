from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "agentco.apps.core"
    label = "core"
    verbose_name = "Core"

    def ready(self) -> None:
        from . import checks  # noqa: F401 — registers the platform's system checks
