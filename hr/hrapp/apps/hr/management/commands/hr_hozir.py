"""COMPANY_DIR=… ./manage.py hr_hozir <message id> [<id> …] [--by <web account>] — «Hozir yubor» without the cabinet.

The same as the cabinet's «Hozir yubor / Отправить сейчас» (outreach.send_now): each waiting first message (DRAFT or
APPROVED) is approved if still a draft and marked to go now — the quiet hours and the hard night do not hold it; the
per-hour and per-day caps, the gap, the pause after a failure, a "no" and a closed vacancy still do. Who asked is in the
journal (`outreach.hozir`): the web account named by --by, else «admin command». Nothing is sent from here: the HR
runner sends it on its next round (within about 30 seconds).
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Mark waiting first messages «send now» (not held by the quiet hours); the HR runner sends them."

    def add_arguments(self, parser):
        parser.add_argument("ids", type=int, nargs="+")
        parser.add_argument("--by", default="", help="the web account (username) who asked for it")

    def handle(self, *args, **options):
        from django.contrib.auth import get_user_model

        from hrapp.apps.hr.recruitment.yollash import outreach
        from hrapp.apps.hr.recruitment.yollash_models import OutreachMessage

        ids = [int(i) for i in options["ids"] if int(i) > 0]
        if not ids:
            raise CommandError("message ids")
        user_id, by = None, "admin command"
        if options["by"]:
            model = get_user_model()
            user = model.objects.filter(**{model.USERNAME_FIELD: options["by"]}).first()
            if user is None:
                raise CommandError(f"no web account «{options['by']}»")
            user_id = user.pk
        before = dict(OutreachMessage.objects.filter(id__in=ids).values_list("id", "status"))
        n = outreach.send_now(ids, user_id, by=by)
        after = {m.id: (m.status, m.error, m.hozir_at) for m in OutreachMessage.objects.filter(id__in=ids)}
        for i in ids:
            if i not in after:
                self.stdout.write(f"{i}: no such message")
                continue
            status, error, hozir = after[i]
            self.stdout.write(f"{i}: {before.get(i)} → {status}{' (' + error + ')' if error else ''}"
                              f"{', hozir' if hozir else ''}")
        state = outreach.counts()
        self.stdout.write(f"marked: {n}. Now: quiet={state['quietNow']}, sent this hour {state['sentLastHour']}/"
                          f"{state['perHour']}, today {state['sentToday']}/{state['perDay']}. The HR runner sends it on "
                          "its next round.")
