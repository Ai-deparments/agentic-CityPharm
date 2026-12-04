"""Attendance by check-in (docs/attendance.md): staff never type a command. Each person expected at work gets a private
message from the bot before their own start with one button, ✅ Keldim; pressing it, they prove they are at work by
sharing a Telegram LIVE location within their branch's radius (presence.py), and at their end time a 🏁 Ketdim button
checks them out. Each mark is kept in the company's database with the company's clock — the branch, the distance and the
phone's accuracy, never a position; who is expected at work is the staff list's people holding a role with
`attendance` (their record's hours, branch and language), or — without such a role — the deprecated `staff:` setting;
book.py tells present, late, absent or off, in code. Every evening the day is posted to each group with attendance on;
HR's agents read the same book through the connector `checkin` (the attendance contract), exactly as from Verifix or
Hikvision.

Without a branch with a position (or with `verify: none`) the buttons alone check in, as before: under the bot's board
in an approved group where the company switched the `attendance` feature on, or in a private chat with the bot. With
location check-in, ✅ in a group asks the person to confirm privately (a group cannot see where anyone is).

    /davomat  (/attendance)  the board with the two buttons
    /keldim   (/checkin)     I came      — the same as ✅ (/keldim 2: the second branch the bot offered)
    /ketdim   (/checkout)    I am leaving — the same as 🏁

On the server: python -m hrapp.runtime --org … --run attendance-checkin:report [YYYY-MM-DD] [branch]   (the report)
               python -m hrapp.runtime --org … --run attendance-checkin:unlisted   (accounts not on the staff list)
"""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

from hrapp.runtime import clock

FEATURE = "attendance"


def _load(name: str):
    path = Path(__file__).with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"hrapp_pkg_attendance_checkin_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def _book():
    return _load("book")


def register(app):
    book = _book()
    app.migrate(book.TABLES)
    attendance = book.Book(app.store, app.company_dir, app.config)
    presence = _load("presence").Presence(book, attendance, app)

    def menu(key):
        return {"uz": key[0], "ru": key[1], "en": key[2]}

    def elsewhere(ctx):
        """A private chat with a bot that is not the employees' one (setting `front`): point to that bot instead."""
        if ctx["chat_kind"] == "private" and ctx.get("front") and ctx["front"] != presence.front:
            return book.say("other_bot", ctx["lang"])
        return None

    @app.chat_command("davomat", feature=FEATURE, private=True, aliases=("attendance",),
                      help=menu(("Davomat: Keldim / Ketdim tugmalari", "Учёт времени: кнопки Пришёл / Ушёл",
                                 "Attendance: the Came / Left buttons")))
    def board(ctx):
        lang = ctx["lang"]
        if elsewhere(ctx):
            return elsewhere(ctx)
        if ctx["chat_kind"] == "private" and not attendance.settings().private:
            return book.say("private_off", lang)
        return {"text": book.say("board", lang),
                "buttons": [[{"text": book.say("in_button", lang), "command": "keldim"},
                             {"text": book.say("out_button", lang), "command": "ketdim"}]]}

    @app.chat_command("keldim", feature=FEATURE, private=True, aliases=("checkin",),
                      help=menu(("Keldim", "Пришёл", "I came")))
    def came(ctx):
        return elsewhere(ctx) or presence.press(ctx, "in")

    @app.chat_command("ketdim", feature=FEATURE, private=True, aliases=("checkout",),
                      help=menu(("Ketdim", "Ушёл", "I am leaving")))
    def left(ctx):
        return elsewhere(ctx) or presence.press(ctx, "out")

    @app.location(feature=FEATURE)
    def here(ctx):
        if ctx.get("front") and ctx["front"] != presence.front:
            return None                                # a location sent to another bot: not a check-in
        return presence.located(ctx)

    @app.schedule("* * * * *")
    def reminders():
        """Every minute: the private reminders before each person's start and at their end, and their day's summary."""
        return presence.tick()                         # None: nothing was due (the log stays quiet)

    def report(day=None):
        """The day's report to every group with attendance on (its branch's people, when the group has one), in the
        company's language; a group with nobody expected and nobody who came gets nothing."""
        lang = app.engine.lang if app.engine.lang in ("uz", "ru", "en") else "en"
        sent = 0
        for g in app.groups(FEATURE):
            text = attendance.report(day, g["settings"].get("branch"), lang)
            if text and app.post(g["chat"], text, front=g["front"]):
                sent += 1
        return f"attendance report posted to {sent} group(s)"

    when = attendance.settings().report_time
    if when is not None:
        @app.schedule(f"daily@{when[0]:02d}:{when[1]:02d}")
        def daily_report():
            return report()

    @app.schedule("daily@04:40")
    def forget_old_marks():
        gone = attendance.forget()
        attendance.forget_notices()
        presence.forget()
        if gone:
            app.log("marks_deleted", {"marks": gone, "keep_days": attendance.settings().keep_days})
        return f"{gone} old marks deleted"

    @app.command("report")
    def report_cmd(args):
        day = date.fromisoformat(args[0]) if args else clock.company_date()
        lang = app.engine.lang if app.engine.lang in ("uz", "ru", "en") else "en"
        return attendance.report(day, " ".join(args[1:]) or None, lang) or "nobody was expected and nobody checked in"

    @app.command("unlisted")
    def unlisted_cmd(args):
        rows = attendance.unlisted(int(args[0]) if args else 30)
        return "\n".join(f"{r['telegram_id']}  {r['name']}  (last: {r['last_mark']})" for r in rows) or "everyone is listed"
