from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "agentco.apps.accounts"
    label = "accounts"
    verbose_name = "Web accounts"

    def ready(self) -> None:
        # WebUserManager.sign_in already records the sign-in time with the rest of the sign-in's changes: Django's
        # own handler would write it a second time.
        from django.contrib.auth.models import update_last_login
        from django.contrib.auth.signals import user_logged_in
        user_logged_in.disconnect(update_last_login, dispatch_uid="update_last_login")
