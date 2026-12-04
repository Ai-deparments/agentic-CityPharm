"""COMPANY_DIR=… ./manage.py hr_tg_login — log the company's Telegram account in once, for outbound sourcing.

A person runs it on the server, in a terminal: it reads HR_TG_API_ID and HR_TG_API_HASH (my.telegram.org, entered on
the Connections page), asks the account's phone, the code Telegram sends it and the two-step password if one is set,
and saves the session as HR_TG_SESSION in the company's .env (envfile.write_env, mode 600). The session is never
printed. Needs `pip install telethon`. A user account that writes to strangers can be limited or banned by Telegram:
use a separate SIM for it (docs/hr-recruiting.md).
"""

from __future__ import annotations

import getpass
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from hrapp.envfile import read_env, write_env


class Command(BaseCommand):
    help = "Log the company's Telegram account in for HR outbound sourcing (saves HR_TG_SESSION in the company's .env)."

    def handle(self, *args, **options):
        company = getattr(settings, "COMPANY_DIR", None)
        if company is None:
            raise CommandError("COMPANY_DIR is not set: run it as COMPANY_DIR=<company folder> ./manage.py hr_tg_login")
        env_path = company / ".env"
        env = {**read_env(env_path), **{k: v for k, v in os.environ.items() if k.startswith("HR_TG_")}}
        api_id, api_hash = env.get("HR_TG_API_ID", ""), env.get("HR_TG_API_HASH", "")
        if not api_id.isdigit() or not api_hash:
            raise CommandError("HR_TG_API_ID and HR_TG_API_HASH first (my.telegram.org → API development tools; "
                               "enter them on the Connections page, connector hr-candidates)")
        try:
            from telethon.sessions import StringSession  # type: ignore[import-not-found]
            from telethon.sync import TelegramClient  # type: ignore[import-not-found]
        except ImportError:
            raise CommandError("telethon is not installed: .venv/bin/pip install telethon") from None
        client = TelegramClient(StringSession(), int(api_id), api_hash)
        client.start(phone=lambda: input("The company account's phone (+998…): ").strip(),
                     code_callback=lambda: input("The code Telegram sent: ").strip(),
                     password=lambda: getpass.getpass("Two-step password (empty if none): "))
        me = client.get_me()
        session = client.session.save()
        client.disconnect()
        write_env(env_path, {"HR_TG_SESSION": session})
        self.stdout.write(f"Logged in as @{getattr(me, 'username', '') or me.id}; HR_TG_SESSION saved in {env_path}. "
                          "Restart the company (./bin/hrapp restart) to start outbound sourcing.")
