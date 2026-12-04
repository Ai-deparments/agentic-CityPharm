from django.apps import AppConfig


class HrConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "hrapp.apps.hr"
    label = "hr"
    verbose_name = "HR"

    def ready(self) -> None:
        # every save and delete that changes what a candidate is searched by re-chunks them (candidate_index.py)
        from .recruitment.candidate_index import connect
        connect()
