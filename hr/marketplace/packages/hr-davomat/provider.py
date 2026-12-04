"""The check-in Mini App (owner 20.11): the menu button of each employee's private chat with the employees' bot (setting
`front`, default the `onboarding` front when there is one, else `main`) opens it,
/ilova sends it as a button, and every few minutes the sessions nobody closed are closed (checkin.auto_close).

The Mini App itself is the web pages' /tma (tma/ in this repository); its address is HR_TMA_URL in the company's env file
and must be public https (Telegram's rule): a Cloudflare tunnel or the company's own public address. Who sees what is
decided by its API (hrapp/apps/hr/attendance/tma.py) from Telegram's signed initData, never by this button.
"""

from __future__ import annotations

import os
from pathlib import Path

MENU_TEXT = "Davomat"
SYNC_EVERY = 10                        # minutes between two looks at who should have the button
ACTIVE = ("ACTIVE", "PROBATION", "ON_LEAVE", "ONBOARDING", "OFFBOARDING")


def _url(app) -> str:
    value = os.environ.get("HR_TMA_URL") or ""
    if not value:
        try:
            from hrapp.envfile import read_env
            value = read_env(Path(app.company_dir) / ".env").get("HR_TMA_URL", "")
        except Exception:  # noqa: BLE001
            value = ""
    return value.strip()


def bot_front(app) -> str:
    """The employees' bot (the owner, 2026-11-20): the setting `front` when that front exists, else `onboarding` when
    the company has it, else `main`."""
    fronts = (getattr(getattr(app, "engine", None), "org", None) or {}).get("fronts") or {}
    want = str((getattr(app, "config", None) or {}).get("front") or "").strip()
    if want and want in fronts:
        return want
    return "onboarding" if "onboarding" in fronts else "main"


def register(app):
    from hrapp.runtime.packages import web_app_url

    front = bot_front(app)

    given: dict = {}                    # telegram id → the url its button was set to (this process)
    ticks = {"n": 0}

    def bound():
        from hrapp.apps.hr.core.models import EmployeeProfile
        with app.store.using():
            return list(EmployeeProfile.objects.filter(employee__telegram_id__isnull=False, employee__status="active",
                                                       status__in=ACTIVE)
                        .values_list("employee__telegram_id", flat=True))

    def sync() -> int:
        url = _url(app)
        if not web_app_url(url):
            return 0
        done = 0
        for tid in bound():
            if given.get(tid) == url:
                continue
            if app.menu_button(tid, MENU_TEXT, url, front=front):
                given[tid] = url
                done += 1
        return done

    @app.chat_command("ilova", private=True, aliases=("miniapp",),
                      help={"uz": "Davomat ilovasi: Keldim / Ketdim", "ru": "Приложение учёта: Пришёл / Ушёл",
                            "en": "Attendance app: came / left"})
    def open_app(ctx):
        if ctx.get("chat_kind") == "private" and ctx.get("front") and ctx["front"] != front:
            return "Davomat ilovasi xodimlar botida (oʻqish boti): oʻsha botda /ilova yozing yoki menyu tugmasini bosing."
        url = _url(app)
        if not web_app_url(url):
            return "Davomat ilovasining manzili hali sozlanmagan. HR boʻlimiga ayting."
        return {"text": "Davomat ilovasi: «Keldim» va «Ketdim», oyingiz va soʻrovlaringiz.",
                "buttons": [[{"text": "Ilovani ochish", "web_app": url}]]}

    @app.schedule("* * * * *")
    def every_minute():
        ticks["n"] += 1
        if ticks["n"] % SYNC_EVERY == 1:
            sync()
        if ticks["n"] % 5 == 0:
            from hrapp.apps.hr.attendance import checkin
            with app.store.using():
                checkin.auto_close()

    @app.command("menu")
    def menu_now(args):
        """--run hr-davomat:menu: look at who should have the button now (the bot must be running in this process)."""
        given.clear()
        return f"{sync()} menu buttons set"
