"""The attendance book of the `attendance-checkin` package (docs/attendance.md): the check-in and check-out marks staff
make with the bot (a live location within their branch's radius, or a button), kept in the company's own database
(`checkin_marks`), each person's schedule, and what a day or a period was for each person — present, late (minutes, by
their own schedule), absent or off, with arrival, leaving and hours — computed here, in code. The package (provider.py:
the buttons, the reminders, the daily report; presence.py: the live location) and its connector `checkin`
(connectors/checkin/tools.py: the attendance contract HR's agents ask) all read it through Book.

Settings: company.yaml `packages: attendance-checkin: config:` over package.yaml's defaults, read again whenever
company.yaml changes (the report's time needs a restart):

    report_time: "19:00"          the daily report in every group with attendance on; "" = none
    grace_minutes: 5              late only after this many minutes past the start (counted from the start)
    private: true                 people may also check in in a private chat with the bot (location check-in and the
                                  reminders need it)
    verify: location              location | none: a check-in counts only with a live location within a branch's radius
                                  (while any active branch has a position); none = the buttons alone
    verify_checkout: false        the check-out too (by default the 🏁 button alone)
    button_only: []               branches (id or name) whose people check in with the button alone (no GPS there)
    session_minutes: 20           how long the bot waits for a live location after ✅ is pressed
    remind_before: [60, 5]        private reminders this many minutes before each person's start; [] = none
    remind_checkout: true         a private 🏁 reminder at each person's end time while they are checked in
    daily_summary: false          each person's own day, sent to them privately once it is over
    default: {start: "09:00", end: "18:00", days_off: [sun]}     everyone without a schedule of their own
    holidays: ["2026-12-31"]      the company's days off for everyone
    keep_days: 730                marks older than this many days are deleted every night (0 = kept for ever)
    staff:                        DEPRECATED, for companies without roles: who is expected at work, each with a schedule:
      - {name: Aziz Karimov, telegram_id: 111, branch: Chilonzor, start: "08:00", end: "17:00", days_off: [sat, sun],
         leave: ["2026-10-20", "2026-11-01..2026-11-14"]}

Who is expected at work: once company.yaml has a role with the feature `attendance` (hrapp/roles.py, the Roles page),
the people working here on the staff list (the Staff page, the `employees` table) who hold such a role — each with the
branch and language of their record and their working hours over time (`employee_hours`: no hours of their own on a
day = the default), their Telegram account as bound there — and `staff:` is not read any more. Without such a role,
`staff:` as before (and no reminders).

Hours have a history, so a change never rewrites the past: each day is counted with the hours in force THAT day — the
person's row with the greatest date ≤ the day (hrapp/apps/staff/hours.py), else the company's `default` in force that
day. The default is versioned too, in the package's own table `checkin_default_hours`: when the book sees `default`
differ from the latest row it recorded, it records the new one from today (the company's clock); the first row covers
every earlier day. (The deprecated `staff:` entries' own hours have no history.)

Times are the company's (runtime/clock.py), never the server's: a mark keeps its moment (timestamptz) and the company's
day it belongs to (a check-out belongs to the day of the check-in it closes, so a night shift stays one day). People
are kept by their Telegram account; a name comes from `staff:` or `people:` as company.yaml says now (so mapping an
account later names its old marks too), else the Telegram name it had. A mark made with a live location keeps the
branch, how far from it the person was and how sure the phone was (distance_m, accuracy_m) — never a position. Answers
carry names, branches and times only.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import yaml

from hrapp import companyfile
from hrapp.apps.staff.hours import SINCE_ALWAYS, in_force
from hrapp.runtime import clock

PACKAGE = "attendance-checkin"
FEATURE = "attendance"       # the roles that give it say who is expected at work (hrapp/roles.py)
OPEN_HOURS = 16              # a check-in older than this is not open any more (a forgotten check-out)
MAX_DAYS = 62                # the longest period one question reads
LOCK = 0x63686B6E            # pg_advisory_xact_lock(LOCK, account): one person's presses one at a time

TABLES = """
CREATE TABLE IF NOT EXISTS checkin_marks (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  at timestamptz NOT NULL,
  day date NOT NULL,
  kind text NOT NULL CONSTRAINT checkin_marks_kind CHECK (kind IN ('in', 'out')),
  telegram_user bigint NOT NULL,
  person text,
  display text NOT NULL DEFAULT '',
  chat text NOT NULL,
  front text NOT NULL DEFAULT 'main',
  branch text,
  source text NOT NULL CONSTRAINT checkin_marks_source CHECK (source IN ('button', 'command', 'agent', 'location')),
  distance_m integer,
  accuracy_m integer,
  CONSTRAINT checkin_marks_proof CHECK ((distance_m IS NULL) = (accuracy_m IS NULL)
    AND (distance_m IS NULL OR (distance_m BETWEEN 0 AND 1000 AND accuracy_m BETWEEN 0 AND 1000)))
);
CREATE INDEX IF NOT EXISTS checkin_marks_day_at ON checkin_marks (day, at);
CREATE INDEX IF NOT EXISTS checkin_marks_user_at ON checkin_marks (telegram_user, at DESC);

-- 0.2.0: check-in with live location. A mark keeps how far from its branch the person was and how sure the phone was
-- (distance_m, accuracy_m) — never where anyone stood: the position columns of 0.1.0 are dropped, with what they held.
ALTER TABLE checkin_marks DROP CONSTRAINT IF EXISTS checkin_marks_place;
ALTER TABLE checkin_marks DROP COLUMN IF EXISTS lat;
ALTER TABLE checkin_marks DROP COLUMN IF EXISTS lon;
ALTER TABLE checkin_marks ADD COLUMN IF NOT EXISTS distance_m integer;
ALTER TABLE checkin_marks ADD COLUMN IF NOT EXISTS accuracy_m integer;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'checkin_marks'::regclass AND conname = 'checkin_marks_proof') THEN
    ALTER TABLE checkin_marks ADD CONSTRAINT checkin_marks_proof CHECK ((distance_m IS NULL) = (accuracy_m IS NULL)
      AND (distance_m IS NULL OR (distance_m BETWEEN 0 AND 1000 AND accuracy_m BETWEEN 0 AND 1000)));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'checkin_marks'::regclass AND conname = 'checkin_marks_source'
                 AND pg_get_constraintdef(oid) LIKE '%location%') THEN
    ALTER TABLE checkin_marks DROP CONSTRAINT IF EXISTS checkin_marks_source;
    ALTER TABLE checkin_marks ADD CONSTRAINT checkin_marks_source CHECK (source IN ('button', 'command', 'agent', 'location'));
  END IF;
END $$;

-- 0.2.0: the private messages the bot sent each person for a working day (reminders before the start, the check-out
-- reminder, the day's summary): each one once, even across restarts. Kept NOTICE_DAYS days.
CREATE TABLE IF NOT EXISTS checkin_notices (
  telegram_user bigint NOT NULL,
  day date NOT NULL,
  what text NOT NULL CONSTRAINT checkin_notices_what CHECK (what ~ '^(in[0-9]{1,4}|out|summary)$'),
  at timestamptz NOT NULL,
  PRIMARY KEY (telegram_user, day, what)
);
CREATE INDEX IF NOT EXISTS checkin_notices_day ON checkin_notices (day);

-- 0.3.0: the company's default hours (the `default` setting) over time: each row from its date until the next row's,
-- so past days are counted with the default in force then. The book adds a row (from today) when the setting changes;
-- the first row is dated 2000-01-01 (every earlier day). Its primary key finds the row in force on a day.
CREATE TABLE IF NOT EXISTS checkin_default_hours (
  valid_from date PRIMARY KEY CONSTRAINT checkin_default_hours_from CHECK (valid_from >= DATE '2000-01-01'),
  start_time time NOT NULL,
  end_time time NOT NULL,
  days_off jsonb NOT NULL DEFAULT '[]' CONSTRAINT checkin_default_hours_days CHECK (jsonb_typeof(days_off) = 'array'),
  recorded_at timestamptz NOT NULL,
  CONSTRAINT checkin_default_hours_span CHECK (start_time <> end_time)
);
"""
# checkin_marks_day_at: one day's or a period's marks (the report, attendance_day, attendance_period) and the nightly
# cleanup; checkin_marks_user_at: a person's last mark (is a check-in open?), their recent accounts, and the reminders'
# look at who is in. checkin_notices: its primary key answers "was it sent?", checkin_notices_day the nightly cleanup.
NOTICE_DAYS = 7              # the notices' record is kept this long (it only stops a message going twice)

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_NAMES = {**{d: i for i, d in enumerate(WEEKDAYS)},
             **{d: i for i, d in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"))},
             **{d: i for i, d in enumerate(("dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"))},
             **{d: i for i, d in enumerate(("du", "se", "chor", "pay", "ju", "sha", "yak"))}}
REASONS = {"holiday": "holiday", "leave": "leave", "day_off": "day off"}
LANGS = ("uz", "ru", "en")

T: Dict[str, Dict[str, str]] = {
    "board": {"uz": "📋 Davomat\nKelganingizda ✅ Keldim, ketayotganingizda 🏁 Ketdim tugmasini bosing. Har kim faqat "
                    "o'zini belgilaydi; vaqt bot qabul qilgan paytdan olinadi.",
              "ru": "📋 Учёт времени\nПришли — нажмите ✅ Пришёл, уходите — 🏁 Ушёл. Каждый отмечает только себя; время — "
                    "когда бот получил нажатие.",
              "en": "📋 Attendance\nPress ✅ Came when you arrive and 🏁 Left when you go. Everyone marks only themselves; "
                    "the time is when the bot got the press."},
    "in_button": {"uz": "✅ Keldim", "ru": "✅ Пришёл", "en": "✅ Came"},
    "out_button": {"uz": "🏁 Ketdim", "ru": "🏁 Ушёл", "en": "🏁 Left"},
    "came": {"uz": "✅ {name}: keldi {time}", "ru": "✅ {name}: пришёл в {time}", "en": "✅ {name}: came at {time}"},
    "came_late": {"uz": "⏰ {name}: keldi {time} — {late} kechikdi", "ru": "⏰ {name}: пришёл в {time} — опоздание {late}",
                  "en": "⏰ {name}: came at {time} — {late} late"},
    "came_off": {"uz": "✅ {name}: keldi {time} (bugun dam olish kuni)", "ru": "✅ {name}: пришёл в {time} (сегодня выходной)",
                 "en": "✅ {name}: came at {time} (a day off)"},
    "came_again": {"uz": "✅ {name}: qaytdi {time}", "ru": "✅ {name}: вернулся в {time}", "en": "✅ {name}: back at {time}"},
    "left": {"uz": "🏁 {name}: ketdi {time} · bugun {hours}", "ru": "🏁 {name}: ушёл в {time} · сегодня {hours}",
             "en": "🏁 {name}: left at {time} · today {hours}"},
    "already_in": {"uz": "{name}, siz {time} da kelgansiz. Ketayotganingizda 🏁 Ketdim ni bosing.",
                   "ru": "{name}, вы уже отметили приход в {time}. Уходя, нажмите 🏁 Ушёл.",
                   "en": "{name}, you checked in at {time} already. Press 🏁 Left when you go."},
    "already_out": {"uz": "{name}, siz {time} da ketgansiz.", "ru": "{name}, вы уже отметили уход в {time}.",
                    "en": "{name}, you checked out at {time} already."},
    "not_in": {"uz": "{name}, bugun kelganingiz belgilanmagan: avval ✅ Keldim ni bosing.",
               "ru": "{name}, приход сегодня не отмечен: сначала нажмите ✅ Пришёл.",
               "en": "{name}, your arrival is not marked today: press ✅ Came first."},
    "private_off": {"uz": "Davomat shaxsiy chatda yoqilmagan: uni guruhda belgilang.",
                    "ru": "Отмечаться в личном чате нельзя: отмечайтесь в группе.",
                    "en": "Checking in in a private chat is off: check in in the group."},
    "other_bot": {"uz": "Davomat boshqa botda: xodimlar botida (oʻqish boti) belgilang.",
                  "ru": "Отметки — в другом боте: в боте сотрудников (боте обучения).",
                  "en": "Attendance is in the other bot: check in in the employees' (onboarding) bot."},
    "minutes": {"uz": "{m} daq", "ru": "{m} мин", "en": "{m} min"},
    "hours": {"uz": "{h} soat {m} daq", "ru": "{h} ч {m} мин", "en": "{h} h {m} min"},
    "report_head": {"uz": "📋 Davomat · {day}", "ru": "📋 Учёт времени · {day}", "en": "📋 Attendance · {day}"},
    "report_counts": {"uz": "Keldi: {present} · kechikdi: {late} · kelmadi: {absent} · dam olishda: {off}",
                      "ru": "Пришли: {present} · опоздали: {late} · не пришли: {absent} · выходной: {off}",
                      "en": "Came: {present} · late: {late} · absent: {absent} · off: {off}"},
    "report_late": {"uz": "⏰ Kechikdi", "ru": "⏰ Опоздали", "en": "⏰ Late"},
    "report_absent": {"uz": "❌ Kelmadi", "ru": "❌ Не пришли", "en": "❌ Absent"},
    "report_present": {"uz": "✅ Vaqtida keldi", "ru": "✅ Вовремя", "en": "✅ On time"},
    "report_waiting": {"uz": "⏳ Ishi hali boshlanmagan", "ru": "⏳ Смена ещё не началась", "en": "⏳ Shift not started yet"},
    "report_off": {"uz": "🌴 Dam olishda", "ru": "🌴 Выходной", "en": "🌴 Off"},
    "late_by": {"uz": "{late} kechikdi", "ru": "опоздание {late}", "en": "{late} late"},
    "still_in": {"uz": "hali ishda", "ru": "ещё на работе", "en": "still at work"},
    "no_out": {"uz": "ketishi belgilanmagan", "ru": "уход не отмечен", "en": "no check-out"},
    "starts": {"uz": "{time} dan", "ru": "с {time}", "en": "from {time}"},
    "on_day_off": {"uz": "dam olish kuni", "ru": "в выходной", "en": "on a day off"},
    "off_holiday": {"uz": "bayram", "ru": "праздник", "en": "holiday"},
    "off_leave": {"uz": "ta'til", "ru": "отпуск", "en": "leave"},
    "unlisted": {"uz": "ro'yxatda yo'q", "ru": "нет в списке", "en": "not on the staff list"},
}


def bot_front(app: Any, raw: Optional[Dict[str, Any]] = None) -> str:
    """The bot that talks to employees privately (the owner, 2026-11-20: employees use the onboarding bot, the main bot
    is for the owner and managers): the setting `front` when that front exists, else `onboarding` when the company has
    it, else `main`."""
    fronts = (getattr(getattr(app, "engine", None), "org", None) or {}).get("fronts") or {}
    want = str((raw or {}).get("front") or "").strip()
    if want and want in fronts:
        return want
    return "onboarding" if "onboarding" in fronts else "main"


def say(key: str, lang: str, **kw: Any) -> str:
    words = T[key]
    return (words.get(lang) or words["en"]).format(**kw)


def duration(minutes: int, lang: str) -> str:
    minutes = max(0, int(minutes))
    return say("hours", lang, h=minutes // 60, m=minutes % 60) if minutes >= 60 else say("minutes", lang, m=minutes)


# ------------------------------------------------------------------ settings
def _clock_time(value: Any) -> Optional[Tuple[int, int]]:
    """"09:00" → (9, 0). YAML reads an unquoted 9:00 as 540 (base 60): that is understood too."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        h, m = divmod(value, 60)
    else:
        found = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(value))
        if not found:
            return None
        h, m = int(found.group(1)), int(found.group(2))
    return (h, m) if 0 <= h <= 23 and 0 <= m <= 59 else None


def _date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def _days_off(value: Any, problems: List[str], who: str) -> Optional[set]:
    if value is None:
        return None
    out = set()
    for d in value if isinstance(value, (list, tuple)) else [value]:
        i = DAY_NAMES.get(str(d).strip().lower())
        if i is None:
            problems.append(f"{who}: days_off '{d}' is not a weekday (mon … sun)")
        else:
            out.add(i)
    return out


def _ranges(value: Any, problems: List[str], who: str) -> List[Tuple[date, date]]:
    """leave / holidays: "2026-10-20" or "2026-11-01..2026-11-14"."""
    out = []
    for item in value if isinstance(value, (list, tuple)) else ([value] if value else []):
        first, _, last = str(item).partition("..")
        a, b = _date(first), _date(last) if last else _date(first)
        if isinstance(item, date):
            a = b = _date(item)
        if a is None or b is None or b < a:
            problems.append(f"{who}: '{item}' is not a date (YYYY-MM-DD) or a range (YYYY-MM-DD..YYYY-MM-DD)")
        else:
            out.append((a, b))
    return out


def _clean_name(text: Any) -> str:
    return " ".join(str(text or "").split())[:80]


class Settings:
    """The package's settings, checked: the default schedule, the staff, the grace, holidays; `problems` says what
    could not be read (it is skipped, never a reason to stop). `registry`: the staff list's people expected at work
    (Book._registry), read instead of `staff:` when the company gives attendance through roles (None: it does not),
    each with their hours over time ("history"). `defaults`: the default schedule over time ([(from, {start, end,
    days_off})], oldest first, Book._defaults); without it the setting as it is now holds for every day."""

    def __init__(self, raw: Dict[str, Any], people: List[Dict[str, Any]],
                 registry: Optional[List[Dict[str, Any]]] = None, places: Optional[List[Dict[str, Any]]] = None,
                 defaults: Optional[List[Tuple[date, Dict[str, Any]]]] = None):
        self.problems: List[str] = []
        self.raw = raw
        self.report_time = _clock_time(raw.get("report_time")) if raw.get("report_time") else None
        if raw.get("report_time") and self.report_time is None:
            self.problems.append(f"report_time '{raw.get('report_time')}' is not a time like \"19:00\"")
        try:
            self.grace = max(0, int(raw.get("grace_minutes") or 0))
        except (TypeError, ValueError):
            self.grace = 0
            self.problems.append("grace_minutes is not a number")
        self.private = raw.get("private", True) is not False
        self.verify = str(raw.get("verify") or "location").strip().lower()
        if self.verify not in ("location", "none"):
            self.problems.append(f"verify '{raw.get('verify')}' is location or none: location is used")
            self.verify = "location"
        self.verify_checkout = raw.get("verify_checkout") is True
        self.button_only = {_clean_name(b).casefold() for b in _listed(raw.get("button_only")) if _clean_name(b)}
        self.session = timedelta(minutes=_number(raw.get("session_minutes"), 20, 5, 60, "session_minutes", self.problems))
        self.remind_before = sorted({_number(m, 0, 1, 720, "remind_before", self.problems)
                                     for m in _listed(raw.get("remind_before", [60, 5]))} - {0}, reverse=True)
        self.remind_checkout = raw.get("remind_checkout", True) is not False
        self.daily_summary = raw.get("daily_summary") is True
        self.places = [b for b in places or [] if b.get("active") and b.get("lat") is not None and b.get("lon") is not None]
        try:
            self.keep_days = max(0, int(raw.get("keep_days") or 0))
        except (TypeError, ValueError):
            self.keep_days = 0
        base = raw.get("default") if isinstance(raw.get("default"), dict) else {}
        self.default = {"start": _clock_time(base.get("start", "09:00")) or (9, 0),
                        "end": _clock_time(base.get("end", "18:00")) or (18, 0),
                        "days_off": _days_off(base.get("days_off", ["sun"]), self.problems, "default") or set(),
                        "leave": [], "branch": None}
        if self.default["start"] == self.default["end"]:
            self.problems.append("default: start and end are the same time: 09:00–18:00 is used")
            self.default.update(start=(9, 0), end=(18, 0))
        self.defaults = [{"from": d, "hours": h} for d, h in sorted(defaults or [], key=lambda x: x[0])] \
            or [{"from": SINCE_ALWAYS, "hours": self.default}]
        self.holidays = _ranges(raw.get("holidays"), self.problems, "holidays")
        by_name = {str(p.get("name") or "").strip().casefold(): p for p in people if isinstance(p, dict)}
        self.names: Dict[int, str] = {}                 # Telegram id → the name company.yaml gives it
        self.langs: Dict[int, str] = {}                 # Telegram id → the bot's language for them (/til, the Staff page)
        for p in people:
            tid = _telegram_id(p.get("telegram_id")) if isinstance(p, dict) else None
            if tid is not None and p.get("name"):
                self.names[tid] = _clean_name(p["name"])
            if tid is not None and p.get("language") in LANGS:
                self.langs[tid] = p["language"]
        self.staff: List[Dict[str, Any]] = []
        self.registry = registry is not None
        if registry is not None and raw.get("staff"):
            self.problems.append("staff: in the package's settings is not read: the people expected at work are those on "
                                 "the Staff page who hold a role with attendance")
        for i, entry in enumerate((registry if registry is not None else raw.get("staff")) or []):
            if not isinstance(entry, dict) or not _clean_name(entry.get("name")):
                self.problems.append(f"staff #{i + 1}: needs a name")
                continue
            name = _clean_name(entry["name"])
            tid = _telegram_id(entry.get("telegram_id"))
            if tid is None and entry.get("telegram_id") not in (None, ""):
                self.problems.append(f"{name}: telegram_id '{entry.get('telegram_id')}' is not a Telegram id")
            if tid is None and registry is None:         # someone in `people:` by the same name: their account (the
                                                         # staff list binds accounts itself: never by name)
                tid = _telegram_id((by_name.get(name.casefold()) or {}).get("telegram_id"))
            if "history" in entry:                       # the staff list: their hours over time
                history = [{"from": row["from"], "hours": self._own(row.get("hours"), name)}
                           for row in sorted(entry["history"] or [], key=lambda r: r["from"])]
            else:                                         # the deprecated `staff:`: one set of hours, no history
                history = [{"from": SINCE_ALWAYS, "hours": self._own(entry, name)}]
            self.staff.append({"name": name, "telegram_id": tid, "branch": _clean_name(entry.get("branch")) or None,
                               "branch_id": entry.get("branch_id"), "history": history, "id": entry.get("id"),
                               "leave": _ranges(entry.get("leave"), self.problems, name)})
            if tid is not None:
                self.names[tid] = name
                if entry.get("language") in LANGS:
                    self.langs.setdefault(tid, entry["language"])      # `people:`'s own choice comes first
        self.by_account = {s["telegram_id"]: s for s in self.staff if s["telegram_id"] is not None}

    def by_location(self, who: Optional[Dict[str, Any]], kind: str = "in") -> bool:
        """Whether this person's check-in (`in`) or check-out (`out`) needs a live location: `verify: location`, private
        chats on, a branch with a position to check against, `verify_checkout` for a check-out, and their branch not
        one of `button_only`."""
        if self.verify != "location" or not self.private or not self.places:
            return False
        if kind == "out" and not self.verify_checkout:
            return False
        if who and self.button_only and {str(who.get("branch") or "").casefold(),
                                         str(who.get("branch_id") or "").casefold()} & self.button_only:
            return False
        return True

    def _own(self, value: Any, name: str) -> Optional[Dict[str, Any]]:
        """A person's own hours ({start, end, days_off}: any of them may be missing — the default's then), checked;
        None: the default's altogether."""
        if not isinstance(value, dict) or not any(value.get(k) is not None for k in ("start", "end", "days_off")):
            return None
        start, end = (_clock_time(value[k]) if value.get(k) is not None else None for k in ("start", "end"))
        if (value.get("start") is not None and start is None) or (value.get("end") is not None and end is None):
            self.problems.append(f"{name}: start and end are times like \"09:00\"")
        return {"start": start, "end": end, "days_off": _days_off(value.get("days_off"), self.problems, name)}

    def default_on(self, day: date) -> Dict[str, Any]:
        """The company's default schedule in force on `day` (the one recorded then; the first covers earlier days)."""
        row = in_force(self.defaults, day) or self.defaults[0]
        return row["hours"]

    def hours_on(self, who: Optional[Dict[str, Any]], day: date) -> Dict[str, Any]:
        """{start, end, days_off, own} of a person (None = the default) on `day`: their own hours in force that day,
        the default's for what they do not set themselves (`own`: they have hours of their own then)."""
        base = self.default_on(day)
        row = in_force((who or {}).get("history") or [], day)
        own = row["hours"] if row else None
        pick = (lambda k: own[k] if own and own.get(k) is not None else base[k])
        return {"start": pick("start"), "end": pick("end"), "days_off": pick("days_off"), "own": own is not None}

    def schedule(self, who: Optional[Dict[str, Any]], day: date) -> Dict[str, Any]:
        """One person's working day (`who`: a staff entry, None = the default) by the hours in force THAT day: its
        start and end (the end on the next day when it is not after the start: a night shift), or `off` with the
        reason."""
        s = self.hours_on(who, day)
        off = None
        if any(a <= day <= b for a, b in self.holidays):
            off = "holiday"
        elif any(a <= day <= b for a, b in (who or {}).get("leave") or []):
            off = "leave"
        elif day.weekday() in s["days_off"]:
            off = "day_off"
        start = datetime.combine(day, datetime.min.time()).replace(hour=s["start"][0], minute=s["start"][1])
        end = start.replace(hour=s["end"][0], minute=s["end"][1])
        if end <= start:
            end += timedelta(days=1)
        return {"start": start, "end": end, "off": off}


def _listed(value: Any) -> List[Any]:
    if value in (None, ""):
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _number(value: Any, default: int, low: int, high: int, name: str, problems: List[str]) -> int:
    """A whole number setting within [low, high]; the default when it is missing or cannot be read (noted)."""
    if value in (None, ""):
        return default
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = None
    if n is None or isinstance(value, bool) or not low <= n <= high:
        problems.append(f"{name}: '{value}' is not a number from {low} to {high}")
        return default
    return n


def _telegram_id(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value in (None, ""):
        return None
    text = str(value).strip()
    return int(text) if re.fullmatch(r"\d{1,20}", text) else None


def hm(minutes_of_day: Tuple[int, int]) -> str:
    return f"{minutes_of_day[0]:02d}:{minutes_of_day[1]:02d}"


# ------------------------------------------------------------------ the book
class Book:
    def __init__(self, store, company_dir: Any = None, defaults: Optional[Dict[str, Any]] = None):
        self.store = store
        self.company_dir = Path(company_dir) if company_dir else None
        self.defaults = dict(defaults or {})
        self._cache: Tuple[Optional[tuple], Optional[Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]]] = (None, None)
        self._default_rows: Optional[Tuple[Any, List[Tuple[date, Dict[str, Any]]]]] = None   # ((file, setting), history)

    # -------------------------------------------------------------- settings, as company.yaml says now
    def _company(self) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
        """(the package's settings, `people:`, the whole of company.yaml), read again when the file changes."""
        path = self.company_dir / "company.yaml" if self.company_dir else None
        stamp = companyfile.mtime(path) if path is not None else None      # people and branches: the private file
        cached_stamp, cached = self._cache
        if cached is not None and cached_stamp == stamp:
            return cached
        raw, people, data = dict(self.defaults), [], {}
        if stamp is not None:
            try:
                data = companyfile.load(path)
            except (OSError, yaml.YAMLError):
                data = {}
            if isinstance(data, dict):
                own = (data.get("packages") or {}).get(PACKAGE)
                shipped = yaml.safe_load(Path(__file__).with_name("package.yaml").read_text(encoding="utf-8")) or {}
                raw = {**(shipped.get("config") or {}), **((own.get("config") or {}) if isinstance(own, dict) else {})}
                people = [p for p in data.get("people") or [] if isinstance(p, dict)]
            else:
                data = {}
        self._cache = (stamp, (raw, people, data))
        return raw, people, data

    def settings(self) -> Settings:
        """The settings now: company.yaml's (cached while the file is unchanged), the default schedule over time, and —
        when the company gives attendance through roles — the staff list as it is now with each person's hours over
        time (read every time: HR changes it on the Staff page)."""
        from hrapp.branches import listed as branches
        raw, people, data = self._company()
        now = Settings(raw, people, None, None)
        return Settings(raw, people, self._registry(data), branches(data), self._defaults(now.default))

    # -------------------------------------------------------------- the default schedule over time
    @staticmethod
    def _key(hours: Dict[str, Any]) -> Tuple[str, str, Tuple[int, ...]]:
        return hm(hours["start"]), hm(hours["end"]), tuple(sorted(hours["days_off"]))

    def _defaults(self, current: Dict[str, Any]) -> List[Tuple[date, Dict[str, Any]]]:
        """The default schedule over time (checkin_default_hours), with the setting as it is now recorded first when
        it differs from the latest row: from today on the company's clock (the very first row: from SINCE_ALWAYS, every
        earlier day); back to what the day before had on the day it changed, today's row goes. Kept in memory while
        company.yaml is unchanged (another book of the same company — the connector's — may have recorded a change it
        never saw, but only after the file changed). The table out of reach: the setting holds for every day, as before
        0.3.0."""
        key = self._key(current)
        cached = self._default_rows
        if cached is not None and cached[0] == (self._cache[0], key):
            return cached[1]
        try:
            rows = self._default_history()
            latest = rows[-1][1] if rows else None
            if latest is None or self._key(latest) != key:
                today = clock.company_date()
                before = [h for d, h in rows if d < today]
                start, end, days = key
                with self.store.transaction() as conn:
                    conn.execute("SELECT pg_advisory_xact_lock(%s, 0)", (LOCK,))
                    if not rows:
                        conn.execute("INSERT INTO checkin_default_hours (valid_from, start_time, end_time, days_off, "
                                     "recorded_at) VALUES (%s, %s, %s, %s::jsonb, now()) ON CONFLICT DO NOTHING",
                                     (SINCE_ALWAYS, start, end, _days_json(days)))
                    elif before and self._key(before[-1]) == key:
                        conn.execute("DELETE FROM checkin_default_hours WHERE valid_from = %s", (today,))
                    else:
                        conn.execute("INSERT INTO checkin_default_hours (valid_from, start_time, end_time, days_off, "
                                     "recorded_at) VALUES (%s, %s, %s, %s::jsonb, now()) ON CONFLICT (valid_from) DO "
                                     "UPDATE SET start_time = excluded.start_time, end_time = excluded.end_time, "
                                     "days_off = excluded.days_off, recorded_at = excluded.recorded_at",
                                     (today, start, end, _days_json(days)))
                rows = self._default_history()
        except Exception:  # noqa: BLE001 — the package's table not made yet (a check outside the company), or away
            return [(SINCE_ALWAYS, current)]
        self._default_rows = ((self._cache[0], key), rows)
        return rows

    def _default_history(self) -> List[Tuple[date, Dict[str, Any]]]:
        out = []
        for r in self.store.query("SELECT valid_from, start_time, end_time, days_off FROM checkin_default_hours "
                                  "ORDER BY valid_from"):
            out.append((r["valid_from"], {"start": (r["start_time"].hour, r["start_time"].minute),
                                          "end": (r["end_time"].hour, r["end_time"].minute),
                                          "days_off": {WEEKDAYS.index(d) for d in r["days_off"] or [] if d in WEEKDAYS},
                                          "leave": [], "branch": None}))
        return out

    def _registry(self, data: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
        """The people expected at work from the staff list: those working here who hold a role with the feature
        `attendance` ({id, name, telegram_id, branch (its name), branch_id, language, history: their hours over time,
        [{from, hours (None = the default)}]}); None when no role gives attendance (the deprecated `staff:` is read
        then). The database out of reach: nobody (and the report says nobody is absent rather than the wrong people)."""
        from hrapp import roles
        from hrapp.branches import listed as branches
        wanted = roles.with_feature(roles.listed(data), FEATURE)
        if not wanted:
            return None
        try:
            from hrapp.apps.staff.models import Employee, EmployeeHours
            with self.store.using():
                rows = self.store.manager(Employee).holding(wanted)
                hours = self.store.manager(EmployeeHours).history([r["id"] for r in rows])
        except Exception:  # noqa: BLE001 — a database from before the staff list, or away
            return []
        names = {b["id"]: b["name"] for b in branches(data)}
        return [{"id": r["id"], "name": r["full_name"], "telegram_id": r["telegram_id"],
                 "branch": names.get(r["branch"] or "", r["branch"]), "branch_id": r["branch"],
                 "language": r.get("language"), "history": hours.get(r["id"], [])} for r in rows]

    # -------------------------------------------------------------- marks
    @staticmethod
    def _moment(now: Optional[datetime] = None) -> Tuple[datetime, datetime]:
        """(the company's local time, the same moment with its offset) — the one clock every mark is made with."""
        local = now or clock.company_now()
        zone = clock.company_tz()
        return local, (local.replace(tzinfo=zone) if zone else local.astimezone())

    def last(self, account: int) -> Optional[Dict[str, Any]]:
        """A person's last mark that can still be open (within OPEN_HOURS): {kind, at (company time), day}, or None."""
        _, at = self._moment()
        rows = self.store.query("SELECT kind, at, day FROM checkin_marks WHERE telegram_user = %s AND at > %s "
                                "ORDER BY at DESC, id DESC LIMIT 1", (int(account), at - timedelta(hours=OPEN_HOURS)))
        return {**rows[0], "at": clock.local(rows[0]["at"])} if rows else None

    def record(self, kind: str, account: int, display: str = "", person: Optional[str] = None, chat: str = "",
               front: str = "main", branch: Optional[str] = None, source: str = "button",
               distance_m: Optional[int] = None, accuracy_m: Optional[int] = None,
               when: Optional[datetime] = None) -> Dict[str, Any]:
        """One person's check-in (`in`) or check-out (`out`), now (or `when`, the company time of the position that
        proved it). {"done": True, "at", "day", "first", "minutes"} or {"done": False, "why": already_in | already_out
        | not_in, "at"}: a second check-in while one is open, a check-out with none open, or a second check-out, are
        refused (the earlier mark's time is given back). `distance_m`/`accuracy_m`: a live location's proof (metres
        from the branch, the phone's accuracy) — the position itself is never given here, so never kept."""
        if kind not in ("in", "out"):
            raise ValueError("kind is in or out")
        local, at = self._moment(when)
        with self.store.transaction() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (LOCK, int(account) % 2147483647))
            last = conn.execute("SELECT kind, at, day FROM checkin_marks WHERE telegram_user = %s AND at > %s "
                                "ORDER BY at DESC, id DESC LIMIT 1", (account, at - timedelta(hours=OPEN_HOURS))).fetchone()
            if kind == "in" and last and last["kind"] == "in":
                return {"done": False, "why": "already_in", "at": clock.local(last["at"])}
            if kind == "out" and last is None:
                return {"done": False, "why": "not_in"}
            if kind == "out" and last["kind"] == "out":
                return {"done": False, "why": "already_out", "at": clock.local(last["at"])}
            day = local.date() if kind == "in" else last["day"]
            conn.execute("INSERT INTO checkin_marks (at, day, kind, telegram_user, person, display, chat, front, branch, "
                         "source, distance_m, accuracy_m) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                         (at, day, kind, account, person, _clean_name(display), str(chat), front or "main", branch, source,
                          None if distance_m is None else max(0, int(round(distance_m))),
                          None if accuracy_m is None else max(0, int(round(accuracy_m)))))
            marks = conn.execute("SELECT kind, at FROM checkin_marks WHERE telegram_user = %s AND day = %s ORDER BY at, id",
                                 (account, day)).fetchall()
        first = [m for m in marks if m["kind"] == "in"]
        return {"done": True, "kind": kind, "at": local, "day": day, "first": len(first) == 1 and kind == "in",
                "minutes": _worked(marks)[0]}

    def press(self, ctx: Dict[str, Any], kind: str) -> str:
        """A press on ✅ / 🏁 (or /keldim, /ketdim) by the person who pressed it — nobody else — answered in a line."""
        s = self.settings()
        lang = ctx.get("lang") or "en"
        if ctx.get("chat_kind") == "private" and not s.private:
            return say("private_off", lang)
        account = _telegram_id(ctx.get("telegram_id"))
        if account is None:
            return ""
        entry = s.by_account.get(account)
        name = entry["name"] if entry else s.names.get(account) or _clean_name(ctx.get("name")) or str(account)
        branch = _clean_name((ctx.get("settings") or {}).get("branch")) or (entry or {}).get("branch") or None
        done = self.record(kind, account, display=ctx.get("telegram_name") or "", person=(ctx.get("person") or {}).get("name"),
                           chat=str(ctx.get("chat") or ""), front=ctx.get("front") or "main", branch=branch,
                           source="button" if ctx.get("button") else "command")
        if not done["done"]:
            return say(done["why"], lang, name=name, time=done["at"].strftime("%H:%M") if done.get("at") else "")
        time = done["at"].strftime("%H:%M")
        if kind == "out":
            return say("left", lang, name=name, time=time, hours=duration(done["minutes"], lang))
        how = self.arrival(s, entry, done)
        if how == "again":
            return say("came_again", lang, name=name, time=time)
        if how == "off":
            return say("came_off", lang, name=name, time=time)
        if isinstance(how, int):
            return say("came_late", lang, name=name, time=time, late=duration(how, lang))
        return say("came", lang, name=name, time=time)

    @staticmethod
    def arrival(s: Settings, entry: Optional[Dict[str, Any]], done: Dict[str, Any]) -> Any:
        """What a check-in just recorded was: "again" (not the day's first), "off" (on a day off), the minutes late (an
        int, past the grace), or "on_time"."""
        if not done["first"]:
            return "again"
        day = s.schedule(entry, done["day"])
        if day["off"]:
            return "off"
        late = int((done["at"] - day["start"]).total_seconds() // 60)
        return late if late > s.grace else "on_time"

    # -------------------------------------------------------------- days
    def _marks(self, first: date, last: date) -> Dict[date, Dict[int, List[Dict[str, Any]]]]:
        rows = self.store.query("SELECT day, kind, at, telegram_user, display, branch FROM checkin_marks "
                                "WHERE day BETWEEN %s AND %s ORDER BY day, at, id", (first, last))
        out: Dict[date, Dict[int, List[Dict[str, Any]]]] = {}
        for r in rows:
            out.setdefault(r["day"], {}).setdefault(int(r["telegram_user"]), []).append(r)
        return out

    def _day(self, s: Settings, day: date, marks: Dict[int, List[Dict[str, Any]]], now: datetime) -> List[Dict[str, Any]]:
        """Everyone of one day: the staff (expected or off), then anyone else who marked (by the default schedule)."""
        people = []
        left = dict(marks)
        for entry in s.staff:
            mine = left.pop(entry["telegram_id"], []) if entry["telegram_id"] is not None else []
            people.append(self._person(s, entry, entry["name"], entry["branch"], day, mine, now, listed=True))
        for account, mine in left.items():
            name = s.names.get(account) or _clean_name(mine[-1].get("display")) or str(account)
            branch = next((m["branch"] for m in mine if m.get("branch")), None)
            people.append(self._person(s, None, name, branch, day, mine, now, listed=False, account=account))
        return people

    def _person(self, s: Settings, entry: Optional[Dict[str, Any]], name: str, branch: Optional[str], day: date,
                marks: List[Dict[str, Any]], now: datetime, listed: bool, account: Optional[int] = None) -> Dict[str, Any]:
        sched = s.schedule(entry, day)
        ins = [m for m in marks if m["kind"] == "in"]
        minutes, open_in = _worked(marks)
        p: Dict[str, Any] = {"employee": name, "branch": branch or (next((m["branch"] for m in marks if m.get("branch")), None)),
                             "branch_id": (entry or {}).get("branch_id"), "listed": listed, "account": (entry or {}).get("telegram_id") or account,
                             "check_in": clock.local(ins[0]["at"]) if ins else None,
                             "check_out": clock.local(marks[-1]["at"]) if marks and marks[-1]["kind"] == "out" else None,
                             "minutes": minutes, "still_in": bool(open_in) and day == now.date(),
                             "no_check_out": bool(open_in) and day != now.date(),
                             "shift_start": None if sched["off"] else sched["start"],
                             "shift_end": None if sched["off"] else sched["end"],
                             "reason": sched["off"], "late_minutes": None, "shift_started": True}
        if ins:
            if sched["off"]:
                p["status"] = "present"
            else:
                late = int((p["check_in"] - sched["start"]).total_seconds() // 60)
                p["status"], p["late_minutes"] = ("late", late) if late > s.grace else ("present", 0)
        elif sched["off"]:
            p["status"] = "off"
        else:
            p["status"] = "absent"
            if now < sched["start"] + timedelta(minutes=s.grace):
                p["shift_started"] = False                    # not late yet: their day begins later
        return p

    @staticmethod
    def _in_branch(people: List[Dict[str, Any]], branch: Optional[str]) -> List[Dict[str, Any]]:
        """The people of one branch, named as people write it (its name, part of it, or its id on the staff list)."""
        wanted = _clean_name(branch).casefold()
        return [p for p in people if not wanted or wanted in (p["branch"] or "").casefold()
                or wanted == str(p.get("branch_id") or "").casefold()]

    def _today(self) -> Tuple[datetime, date]:
        now = clock.company_now()
        return now, now.date()

    def day(self, asked: Optional[str] = None, branch: Optional[str] = None) -> Dict[str, Any]:
        """attendance_day: each person's day (the contract's answer, with shift_start/shift_end, hours and reason)."""
        now, today = self._today()
        day = _date(asked) if asked else today
        if day is None:
            raise ValueError(f"date is YYYY-MM-DD, not {asked!r}")
        if day > today:
            raise ValueError(f"{day.isoformat()} has not come yet (today is {today.isoformat()} in the company's time)")
        s = self.settings()
        people = self._in_branch(self._day(s, day, self._marks(day, day).get(day, {}), now), branch)
        order = {"late": 0, "absent": 1, "present": 2, "off": 3}
        people.sort(key=lambda p: (order[p["status"]], p["employee"].casefold()))
        waiting = sum(1 for p in people if p["status"] == "absent" and not p["shift_started"])
        count = {k: sum(1 for p in people if p["status"] == k) for k in order}
        out = {"date": day.isoformat(), "people": [_shown(p, day) for p in people],
               "summary": {"present": count["present"], "late": count["late"], "absent": count["absent"], "off": count["off"],
                           **({"absent_shift_not_started": waiting} if waiting else {})},
               "note": ("From the company's check-in bot: check_in = the day's first check-in (✅ proved by a live location "
                        "within the branch's radius, or the button where the company checks no location), check_out = the "
                        f"last check-out; late_minutes = minutes after the person's own start (late only after {s.grace} minutes); "
                        "off = a day off, a holiday or leave by the company's schedules; listed false = a Telegram account "
                        "not on the staff list yet (the default schedule applies)"
                        + ("; shift_started false = their day begins later today" if waiting else ""))}
        return out

    def period(self, date_from: Optional[str] = None, date_to: Optional[str] = None, branch: Optional[str] = None,
               employee: Optional[str] = None) -> Dict[str, Any]:
        """attendance_period: per person over the days asked (default this month so far)."""
        now, today = self._today()
        last = _date(date_to) if date_to else today
        if last is None:
            raise ValueError(f"date_to is YYYY-MM-DD, not {date_to!r}")
        first = _date(date_from) if date_from else last.replace(day=1)
        if first is None:
            raise ValueError(f"date_from is YYYY-MM-DD, not {date_from!r}")
        last = min(last, today)
        if first > last:
            raise ValueError("date_from is after date_to (or after today)")
        if (last - first).days + 1 > MAX_DAYS:
            raise ValueError(f"at most {MAX_DAYS} days in one question: ask month by month")
        s = self.settings()
        marks = self._marks(first, last)
        wanted = _clean_name(employee).casefold()
        totals: Dict[Any, Dict[str, Any]] = {}
        day = first
        while day <= last:
            for p in self._in_branch(self._day(s, day, marks.get(day, {}), now), branch):
                if wanted and wanted not in p["employee"].casefold():
                    continue
                key = p["account"] or p["employee"]
                t = totals.setdefault(key, {"employee": p["employee"], "branch": p["branch"], "listed": p["listed"],
                                            "days_scheduled": 0 if p["listed"] else None, "days_worked": 0, "late_days": 0,
                                            "late_minutes": 0, "absent_days": 0, "off_days": 0 if p["listed"] else None,
                                            "minutes": 0, "no_check_out_days": 0})
                t["branch"] = t["branch"] or p["branch"]
                if p["listed"] and p["status"] != "off":
                    t["days_scheduled"] += 1
                if p["status"] in ("present", "late"):
                    t["days_worked"] += 1
                if p["status"] == "late":
                    t["late_days"] += 1
                    t["late_minutes"] += p["late_minutes"] or 0
                if p["status"] == "absent" and p["shift_started"]:
                    t["absent_days"] += 1
                if p["status"] == "off" and p["listed"]:
                    t["off_days"] += 1
                t["minutes"] += p["minutes"]
                t["no_check_out_days"] += 1 if p["no_check_out"] else 0
            day += timedelta(days=1)
        people = []
        for t in sorted(totals.values(), key=lambda t: (-t["late_minutes"], -t["absent_days"], t["employee"].casefold())):
            minutes = t.pop("minutes")
            people.append({**{k: v for k, v in t.items() if k != "listed" or not v}, "hours": round(minutes / 60, 2)})
        summary = {"days_worked": sum(p["days_worked"] for p in people), "late_days": sum(p["late_days"] for p in people),
                   "late_minutes": sum(p["late_minutes"] for p in people), "absent_days": sum(p["absent_days"] for p in people),
                   "hours": round(sum(p["hours"] for p in people), 2)}
        return {"date_from": first.isoformat(), "date_to": last.isoformat(), "people": people, "summary": summary,
                "note": "Computed from the check-in bot's marks and each person's own schedule; hours = time between each "
                        "check-in and the following check-out (a day without a check-out counts no hours: no_check_out_days)"}

    @staticmethod
    def _shown_hours(h: Dict[str, Any]) -> Dict[str, Any]:
        return {"start": hm(h["start"]), "end": hm(h["end"]), "days_off": [WEEKDAYS[i] for i in sorted(h["days_off"])]}

    def schedules(self, employee: Optional[str] = None, branch: Optional[str] = None) -> Dict[str, Any]:
        """work_schedules: everyone's schedule today (own_hours false: the default's), since when (`since`, when it
        changed), the changes ahead (`changes`: from a date, the new hours), the default, the holidays; the Telegram
        accounts that checked in in the last 30 days but are not on the staff list (with their ids, to add them); what
        could not be read."""
        s = self.settings()
        _, today = self._today()
        wanted, place = _clean_name(employee).casefold(), _clean_name(branch).casefold()
        people = []
        for e in s.staff:
            if (wanted and wanted not in e["name"].casefold()) or (place and place not in (e["branch"] or "").casefold()
                                                                   and place != str(e.get("branch_id") or "").casefold()):
                continue
            leave = [a.isoformat() if a == b else f"{a.isoformat()}..{b.isoformat()}" for a, b in e["leave"] if b >= today]
            now = s.hours_on(e, today)
            person = {"employee": e["name"], "branch": e["branch"], **self._shown_hours(now), "own_hours": now["own"],
                      "leave": leave[:20], "linked": e["telegram_id"] is not None}
            row = in_force(e["history"], today)
            if row and row["from"] != SINCE_ALWAYS:
                person["since"] = row["from"].isoformat()
            changes = []
            for later in (r for r in e["history"] if r["from"] > today):
                then = s.hours_on(e, later["from"])
                changes.append({"from": later["from"].isoformat(), **self._shown_hours(then), "own_hours": then["own"]})
            if changes:
                person["changes"] = changes[:5]
            people.append(person)
        out: Dict[str, Any] = {
            "people": people,
            "default": {**self._shown_hours(s.default_on(today)), "grace_minutes": s.grace},
            "holidays": [a.isoformat() if a == b else f"{a.isoformat()}..{b.isoformat()}" for a, b in s.holidays if b >= today],
            "report_time": hm(s.report_time) if s.report_time else None,
            "unlisted": self.unlisted(30)}
        if s.problems:
            out["problems"] = s.problems[:30]
        if s.registry:
            out["note"] = ("The people expected at work are those on the Staff page who hold a role with attendance; each "
                           "one's working hours and branch are on their record there (own_hours false = the default), "
                           "start/end/days_off are today's; hours are kept with the date they apply from, so past days "
                           "are counted with the hours in force then (since = the date today's hours began; changes = "
                           "new hours from a later date); holidays and the default are the attendance-checkin package's "
                           "settings in company.yaml; linked false = no Telegram account bound to them yet, so their "
                           "presses cannot be counted; unlisted = accounts that checked in but are not expected (HR binds "
                           "them on the Staff page and gives them a role)")
        else:
            out["note"] = ("Schedules are the attendance-checkin package's settings in company.yaml (staff, default, "
                           "holidays): the owner or HR changes them there; linked false = no Telegram account matched yet, "
                           "so their presses cannot be counted; unlisted = accounts that checked in but are not on the staff "
                           "list (add them under staff with their telegram_id)")
        return out

    def unlisted(self, days: int = 30) -> List[Dict[str, Any]]:
        s = self.settings()
        since = self._moment()[1] - timedelta(days=days)
        rows = self.store.query("SELECT DISTINCT ON (telegram_user) telegram_user, display, at FROM checkin_marks "
                                "WHERE at > %s ORDER BY telegram_user, at DESC", (since,))
        return [{"name": _clean_name(r["display"]) or str(r["telegram_user"]), "telegram_id": int(r["telegram_user"]),
                 "last_mark": clock.local(r["at"]).strftime("%Y-%m-%d %H:%M")}
                for r in rows if int(r["telegram_user"]) not in s.by_account][:50]

    # -------------------------------------------------------------- the daily report
    def report(self, day: Optional[date] = None, branch: Optional[str] = None, lang: str = "uz") -> Optional[str]:
        """The day as a group reads it, in `lang`: counts, then who was late (by how much), who did not come, who came
        on time (with hours), whose shift has not started, who is off. None when nobody was expected and nobody came."""
        now, today = self._today()
        day = day or today
        s = self.settings()
        people = self._in_branch(self._day(s, day, self._marks(day, day).get(day, {}), now), branch)
        if not any(p["status"] != "off" for p in people):
            return None
        by = lambda status: sorted((p for p in people if p["status"] == status), key=lambda p: p["employee"].casefold())  # noqa: E731
        late, absent, present, off = by("late"), by("absent"), by("present"), by("off")
        waiting = [p for p in absent if not p["shift_started"]]
        absent = [p for p in absent if p["shift_started"]]
        lines = [say("report_head", lang, day=day.strftime("%d.%m.%Y")) + (f" · {_clean_name(branch)}" if branch else ""),
                 say("report_counts", lang, present=len(present) + len(late), late=len(late), absent=len(absent), off=len(off))]

        def worked(p: Dict[str, Any]) -> str:
            span = _when(p["check_in"], day) + (f"–{_when(p['check_out'], day)}" if p["check_out"] else "")
            if p["still_in"]:
                return f"{span} · {say('still_in', lang)}"
            if p["no_check_out"]:
                return f"{span} · {say('no_out', lang)}"
            return f"{span} · {duration(p['minutes'], lang)}"

        def mark(p: Dict[str, Any]) -> str:
            return p["employee"] + ("" if p["listed"] else f" ({say('unlisted', lang)})")

        if late:
            lines += ["", say("report_late", lang)]
            lines += [f"• {mark(p)} — {say('late_by', lang, late=duration(p['late_minutes'], lang))} · {worked(p)}" for p in late]
        if absent:
            lines += ["", say("report_absent", lang)] + [f"• {mark(p)}" for p in absent]
        if present:
            lines += ["", say("report_present", lang)]
            lines += [f"• {mark(p)} — {worked(p)}" + (f" ({say('on_day_off', lang)})" if p["reason"] else "") for p in present]
        if waiting:
            lines += ["", say("report_waiting", lang)]
            lines += [f"• {mark(p)} — {say('starts', lang, time=p['shift_start'].strftime('%H:%M'))}" for p in waiting]
        if off:
            names = ", ".join(p["employee"] + (f" ({say('off_' + p['reason'], lang)})" if p["reason"] in ("holiday", "leave") else "")
                              for p in off)
            lines += ["", f"{say('report_off', lang)}: {names}"]
        return "\n".join(lines)

    def forget(self, today: Optional[date] = None) -> int:
        """Marks older than keep_days, deleted (personal data is not kept for ever unless the company says so)."""
        keep = self.settings().keep_days
        if keep <= 0:
            return 0
        today = today or clock.company_date()
        return self.store.execute("DELETE FROM checkin_marks WHERE day < %s", (today - timedelta(days=keep),)).rowcount

    def forget_notices(self, today: Optional[date] = None) -> int:
        """The record of reminders and summaries sent, older than NOTICE_DAYS: it only stops a message going twice."""
        today = today or clock.company_date()
        return self.store.execute("DELETE FROM checkin_notices WHERE day < %s",
                                  (today - timedelta(days=NOTICE_DAYS),)).rowcount


def _days_json(days: Iterable[int]) -> str:
    import json
    return json.dumps([WEEKDAYS[i] for i in sorted(days)])


def _worked(marks: Iterable[Dict[str, Any]]) -> Tuple[int, Optional[datetime]]:
    """(whole minutes between each check-in and the check-out after it, the check-in still open or None)."""
    minutes, opened = 0.0, None
    for m in marks:
        if m["kind"] == "in":
            opened = opened or m["at"]
        elif opened is not None:
            minutes += (m["at"] - opened).total_seconds() / 60
            opened = None
    return int(minutes), opened


def _when(moment: Optional[datetime], day: date) -> str:
    if moment is None:
        return "—"
    return moment.strftime("%H:%M") if moment.date() == day else moment.strftime("%d.%m %H:%M")


def _shown(p: Dict[str, Any], day: date) -> Dict[str, Any]:
    """One person as the attendance contract answers: names, branch and times only (never a Telegram id)."""
    def stamp(moment: Optional[datetime]) -> Optional[str]:
        if moment is None:
            return None
        return moment.strftime("%H:%M") if moment.date() == day else moment.strftime("%Y-%m-%d %H:%M")

    out: Dict[str, Any] = {"employee": p["employee"], "branch": p["branch"], "check_in": stamp(p["check_in"]),
                           "check_out": stamp(p["check_out"]), "status": p["status"], "late_minutes": p["late_minutes"],
                           "shift_start": stamp(p["shift_start"]), "shift_end": stamp(p["shift_end"]),
                           "hours": round(p["minutes"] / 60, 2)}
    if p["reason"]:
        out["reason"] = REASONS[p["reason"]]
    if p["still_in"]:
        out["still_in"] = True
    if p["no_check_out"]:
        out["no_check_out"] = True
    if not p["shift_started"]:
        out["shift_started"] = False
    if not p["listed"]:
        out["listed"] = False
    return out
