"""TimePay turnstile attendance from the console (hrapp/apps/hr/attendance/timepay.py). On the server:

    hrapp timepay status                        tokens set or not (never their values), the last pull, today's passes,
                                                unmatched passes and users
    hrapp timepay sync [--date YYYY-MM-DD]      pull one day now (default today); the same pass twice is one pass
    hrapp timepay users [--unmatched]           TimePay users and their employees (unmatched: with a name suggestion)
    hrapp timepay link TIMEPAY_ID EMPLOYEE_ID   map by hand (EMPLOYEE_ID: the HR profile id, `hrapp timepay users`
                                                shows suggestions); earlier passes are attached and their days rebuilt
    hrapp timepay link TIMEPAY_ID --nobody      never this user (not one of ours): no automatic match any more
    hrapp timepay auto TIMEPAY_ID               undo a hand mapping: back to matching by phone/name
    hrapp timepay rematch                       try phone/name again for every unmatched user (after new hires)

(`./manage.py timepay …` with COMPANY_DIR set is the same.) Exit code 1 when a pull failed.
"""

from __future__ import annotations

from datetime import date

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "TimePay (Face ID turnstile) attendance: status | sync | users | link | auto | rematch"

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="action", required=True)
        sub.add_parser("status")
        s = sub.add_parser("sync")
        s.add_argument("--date", default="")
        s = sub.add_parser("users")
        s.add_argument("--unmatched", action="store_true")
        s = sub.add_parser("link")
        s.add_argument("timepay_id")
        s.add_argument("employee_id", nargs="?", default="")
        s.add_argument("--nobody", action="store_true")
        s = sub.add_parser("auto")
        s.add_argument("timepay_id")
        sub.add_parser("rematch")

    def handle(self, *args, **options):
        from hrapp.apps.hr.attendance import timepay
        action = options["action"]
        if action == "status":
            return self._status(timepay.status())
        if action == "sync":
            try:
                day = date.fromisoformat(options["date"]) if options["date"] else None
            except ValueError:
                raise CommandError("--date must be YYYY-MM-DD") from None
            r = timepay.sync(day)
            if not r.get("ok"):
                self.stdout.write(f"✗ {r['day']}: {r.get('error', 'failed')}")
                raise SystemExit(1)
            self.stdout.write(f"✓ {r['day']}: {r['total']} rows from TimePay ({r['skipped']} skipped: tracking/refused) · "
                              f"{r['new']} new, {r['duplicate']} already taken · {r['matched']} matched, "
                              f"{r['unmatched']} unmatched, {r['unreadable']} unreadable · {r['days']} days rebuilt")
            return
        if action == "users":
            return self._users(timepay, options["unmatched"])
        if action == "link":
            emp = None
            if not options["nobody"]:
                emp = self._employee(options["employee_id"])
            elif options["employee_id"]:
                raise CommandError("either EMPLOYEE_ID or --nobody")
            try:
                r = timepay.link(options["timepay_id"], emp)
            except LookupError as exc:
                raise CommandError(str(exc)) from None
            who = f"{emp.full_name} (#{emp.id})" if emp else "nobody"
            self.stdout.write(f"✓ timepay:{r['timepay_id']} → {who} · {r['days']} days rebuilt")
            return
        if action == "auto":
            try:
                r = timepay.forget_manual(options["timepay_id"])
            except LookupError as exc:
                raise CommandError(str(exc)) from None
            self.stdout.write(f"✓ timepay:{r['timepay_id']} automatic again → "
                              f"{('#' + str(r['employee_id'])) if r['employee_id'] else 'not matched'} · {r['days']} days")
            return
        if action == "rematch":
            r = timepay.rematch()
            self.stdout.write(f"✓ {r['linked']} users matched · {r['days']} days rebuilt")
            return

    def _employee(self, ref: str):
        from hrapp.apps.hr.core.models import EmployeeProfile
        if not str(ref).strip().isdigit():
            raise CommandError("EMPLOYEE_ID: the HR profile's number (see `hrapp timepay users`), or --nobody")
        emp = EmployeeProfile.objects.filter(id=int(ref)).first()
        if emp is None:
            raise CommandError(f"no employee #{ref}")
        return emp

    def _status(self, st: dict) -> None:
        w = self.stdout.write
        w(f"TimePay API token (TIMEPAY_API_TOKEN): {'set' if st['apiToken'] else 'EMPTY — no pull'}")
        w(f"Webhook token (TIMEPAY_TOKEN): {'set' if st['webhookToken'] else 'empty — /api/webhook/timepay is off'}")
        w(f"API base: {st['apiBase']} · pull every {st['syncMinutes'] or 'never (0)'} min")
        last = st["lastSync"]
        if last:
            state = "ok" if last.get("ok") else f"FAILED ({last.get('error', '?')})"
            w(f"Last pull: {last['at']} for {last.get('day')} — {state}"
              + (f", {last.get('total', 0)} rows, {last.get('new', 0)} new" if last.get("ok") else ""))
        else:
            w("Last pull: never")
        w(f"Today ({st['today']}): {st['eventsToday']} passes, {st['matchedToday']} matched, "
          f"{st['unmatchedToday']} unmatched")
        w(f"All: {st['events']} passes, {st['unmatched']} unmatched · users {st['users']}: {st['usersMatched']} matched, "
          f"{st['usersUnmatched']} unmatched")

    def _users(self, timepay, unmatched_only: bool) -> None:
        from django.db.models import Count, Max

        from hrapp.apps.hr.attendance.models import TimePayUser
        rows = TimePayUser.objects.select_related("employee").order_by("full_name")
        if unmatched_only:
            rows = rows.filter(employee__isnull=True)
        stats = {r["timepay_id"]: r for r in timepay.TimePayEvent.objects.values("timepay_id")
                 .annotate(n=Count("id"), last=Max("work_date"))}
        cands = timepay._candidates()
        if not rows:
            self.stdout.write("no TimePay users yet")
            return
        for tp in rows:
            st = stats.get(tp.timepay_id) or {}
            seen = f"{st.get('n', 0)} passes, last {st.get('last') or '—'}"
            if tp.employee_id:
                who = f"→ #{tp.employee_id} {tp.employee.full_name} ({tp.matched_by.lower() or 'auto'})"
            elif tp.matched_by == "MANUAL":
                who = "→ nobody (by hand)"
            else:
                hint = timepay.suggest(tp.full_name, cands)
                who = "→ unmatched" + (f"; maybe #{hint['employee_id']} ({hint['score']})" if hint else "")
            self.stdout.write(f"timepay:{tp.timepay_id:<10} {tp.full_name[:32]:<32} {who} · {seen}")
