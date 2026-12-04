"""COMPANY_DIR=… ./manage.py hr_reset_chat <telegram user id> [--username name] [--hired] — start a test chat over.

The candidate chat has no commands any more (the owner, 2026-11-21: «ЭТО ДОЛЖЕН БЫТЬ ОБЫЧНЫЙ ЧАТ КАК С ЧЕЛОВЕКОМ»), so
a tester's chat is reset here, never from the chat: the chat's state goes, their undecided applications go (a hire too
with --hired: the owner's own hired test card otherwise hides the vacancy), and a «no» / /stop of theirs is lifted, so
the recruiter answers them again. Nothing is sent to them.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Reset one person's recruiter chat for a test (state, applications, their «no»); sends nothing."

    def add_arguments(self, parser):
        parser.add_argument("user_id", type=int)
        parser.add_argument("--username", default="")
        parser.add_argument("--hired", action="store_true", help="also delete a hired test card of theirs")

    def handle(self, *args, **options):
        from hrapp.apps.hr.recruitment.models import Candidate, StageKind
        from hrapp.apps.hr.recruitment.yollash import outreach
        from hrapp.apps.hr.recruitment.yollash_models import BotChat, Decision, OutreachContact

        uid, username = int(options["user_id"]), str(options["username"] or "").lstrip("@")
        if uid <= 0:
            raise CommandError("a Telegram user id")
        with transaction.atomic():
            chats = BotChat.objects.filter(telegram_user_id=uid).delete()[0]
            cands = Candidate.objects.filter(card__telegram_user_id=uid)
            if not options["hired"]:
                cands = cands.exclude(card__decision=Decision.HIRED).exclude(stage__kind=StageKind.HIRED)
            n = cands.count()
            cands.delete()
            rows = outreach._group(outreach._keys(username, uid))
            lifted = OutreachContact.objects.filter(id__in=[c.id for c in rows], declined_at__isnull=False).update(
                declined_at=None)
        self.stdout.write(f"chat: {chats}, applications deleted: {n}, «no» lifted: {lifted}. Restart the HR runner so "
                          "it forgets what it read in memory.")
