"""Check-in with Telegram's live location (docs/attendance.md): staff never type a command. Each person expected at work
gets a private message before their own start with one button (✅ Keldim); pressing it opens a short check-in session
and the bot says how to share a LIVE location (Telegram cannot start one for them). A live location's position — first
the message, then each update Telegram sends as an edit — counts when it is within a branch's radius; the mark keeps
the branch, the distance and the phone's accuracy, never the position. At the end of the day a 🏁 button (and, with
`daily_summary`, the day as it was). Plain code, no model calls.

The rule for a position (one rule, in code): it counts at a branch when its distance from the branch's point is within
the branch's radius AND the phone's own accuracy (Telegram's horizontal_accuracy, metres) is within that radius too.
Without an accuracy, or with one larger than the radius, it never counts: the bot waits for a better fix. Every active
branch with a position is checked (the person's own branch first); within several, the nearest — and when two are
within CLOSE_M of the same distance, the person's own branch, else a one-tap question which branch. A one-time
location (it can be any point on the map) and a forwarded one are refused. Nothing is recorded outside, and nothing of
a position is kept anywhere: the front never journals it (runtime/telegram.py), this module keeps only, in memory, who
is in a session and when it last answered them.

Sessions live in this process's memory (a restart forgets them: pressing ✅ again opens a new one). One person's
updates come one at a time (their private chat), the scheduler's reminders in another thread: a lock keeps the two
apart. Reminders and summaries are sent once (checkin_notices), with the company's clock, by the package's job that
runs every minute.
"""

from __future__ import annotations

import math
import threading
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from hrapp.runtime import clock

EARTH_M = 6371008.8          # the mean radius of the Earth, metres
WINDOW = timedelta(hours=2)  # a live location opens a session by itself from this long before a person's start
SAY_EVERY = timedelta(minutes=1)      # "outside", "not precise yet", "which branch?": at most once a minute
HINT_EVERY = timedelta(minutes=10)    # a live location with nothing to do with it: the hint at most this often
CLOSE_M = 10                 # two branches whose distances differ by this much or less: which one is not certain
STALE = timedelta(minutes=3)          # a position older than this (Telegram delivering it late) is not used
OUT_REMIND_FOR = timedelta(hours=2)   # the 🏁 reminder is sent from a person's end time until this long after it
SUMMARY_WAIT = timedelta(hours=4)     # the day's summary waits for the check-out until this long after the end
SUMMARY_FOR = timedelta(hours=12)     # after that the summary of a day is not sent any more

T: Dict[str, Dict[str, str]] = {
    "ask_in": {"uz": "📍 Kelganingizni tasdiqlash uchun jonli joylashuvni ulashing:\n📎 → Joylashuv → Jonli joylashuvni "
                     "ulashish → 15 daqiqa.\nOddiy (bir martalik) joylashuv qabul qilinmaydi.",
               "ru": "📍 Чтобы подтвердить приход, поделитесь геопозицией в реальном времени:\n📎 → Геопозиция → "
                     "Транслировать геопозицию → 15 минут.\nОбычная (разовая) геопозиция не принимается.",
               "en": "📍 To confirm you're here, share your live location:\n📎 → Location → Share My Live Location → "
                     "15 minutes.\nA one-time location is not accepted."},
    "ask_out": {"uz": "📍 Ketayotganingizni tasdiqlash uchun jonli joylashuvni ulashing:\n📎 → Joylashuv → Jonli "
                      "joylashuvni ulashish → 15 daqiqa.",
                "ru": "📍 Чтобы подтвердить уход, поделитесь геопозицией в реальном времени:\n📎 → Геопозиция → "
                      "Транслировать геопозицию → 15 минут.",
                "en": "📍 To confirm you're leaving, share your live location:\n📎 → Location → Share My Live Location "
                      "→ 15 minutes."},
    "in_done": {"uz": "✅ {time} · {branch}", "ru": "✅ {time} · {branch}", "en": "✅ {time} · {branch}"},
    "in_late": {"uz": " · {late} kechikish", "ru": " · опоздание {late}", "en": " · {late} late"},
    "out_done": {"uz": "🏁 {time} · {branch} · bugun {hours}", "ru": "🏁 {time} · {branch} · сегодня {hours}",
                 "en": "🏁 {time} · {branch} · today {hours}"},
    "stop": {"uz": "Joylashuvni ulashishni to'xtatishingiz mumkin.", "ru": "Трансляцию геопозиции можно остановить.",
             "en": "You can stop sharing your location now."},
    "outside": {"uz": "Siz {branch} filialidan {far} uzoqdasiz — belgilanmadi.",
                "ru": "Вы в {far} от филиала «{branch}» — не отмечено.",
                "en": "You are {far} from {branch} — not marked."},
    "fuzzy": {"uz": "📡 Joylashuv hali aniq emas (±{accuracy} m) — belgilanmadi. Biroz kuting: telefon aniqroq joyni "
                    "topadi (deraza yoki eshik oldida tezroq).",
              "ru": "📡 Геопозиция пока неточная (±{accuracy} м) — не отмечено. Подождите немного: телефон уточнит место "
                    "(у окна или двери быстрее).",
              "en": "📡 Your location isn't precise yet (±{accuracy} m) — not marked. Wait a moment: the phone will find "
                    "a better fix (faster near a window or door)."},
    "fuzzy_unknown": {"uz": "📡 Telefon joylashuv aniqligini yubormadi — belgilanmadi. Biroz kuting.",
                      "ru": "📡 Телефон не сообщил точность геопозиции — не отмечено. Подождите немного.",
                      "en": "📡 The phone sent no accuracy with your location — not marked. Wait a moment."},
    "static": {"uz": "Bu bir martalik joylashuv — u xaritadagi istalgan nuqta bo'lishi mumkin, shuning uchun "
                     "belgilanmadi. Jonli joylashuvni ulashing: 📎 → Joylashuv → Jonli joylashuvni ulashish.",
               "ru": "Это разовая геопозиция — её можно поставить в любой точке карты, поэтому не отмечено. Поделитесь "
                     "геопозицией в реальном времени: 📎 → Геопозиция → Транслировать геопозицию.",
               "en": "That is a one-time location — it can be any point on the map — so it is not marked. Share your "
                     "live location: 📎 → Location → Share My Live Location."},
    "which": {"uz": "Siz bir nechta filial yonidasiz. Qaysi birida ishlayapsiz?",
              "ru": "Рядом несколько филиалов. В каком вы сейчас?", "en": "You are near more than one branch. Which one are you at?"},
    "no_time": {"uz": "Hozir ish vaqtingiz emas. Kelganingizni belgilash uchun ✅ Keldim ni bosing.",
                "ru": "Сейчас не ваше рабочее время. Чтобы отметить приход, нажмите ✅ Пришёл.",
                "en": "It isn't your working time now. To check in, press ✅ Came."},
    "no_need": {"uz": "Joylashuv kerak emas: tugmani bosing.", "ru": "Геопозиция не нужна: нажмите кнопку.",
                "en": "No location is needed: press a button."},
    "group_told": {"uz": "📍 {name}, shaxsiy chatga qarang: kelganingizni o'sha yerda joylashuv bilan tasdiqlang.",
                   "ru": "📍 {name}, загляните в личный чат с ботом: подтвердите там приход геопозицией.",
                   "en": "📍 {name}, see your private chat with the bot: confirm there with your location."},
    "group_told_out": {"uz": "📍 {name}, shaxsiy chatga qarang: ketishingizni o'sha yerda joylashuv bilan tasdiqlang.",
                       "ru": "📍 {name}, загляните в личный чат с ботом: подтвердите там уход геопозицией.",
                       "en": "📍 {name}, see your private chat with the bot: confirm there with your location."},
    "group_private": {"uz": "📍 {name}, guruhda joylashuvni tekshirib bo'lmaydi: bot bilan shaxsiy chatni oching va "
                            "/keldim yozing.",
                      "ru": "📍 {name}, в группе геопозицию не проверить: откройте личный чат с ботом и напишите /keldim.",
                      "en": "📍 {name}, a group cannot check a location: open a private chat with the bot and send /keldim."},
    "remind_in": {"uz": "⏰ Ish boshlanishiga {minutes} daqiqa ({time}).\nKelganingizda ✅ Keldim ni bosing.",
                  "ru": "⏰ До начала работы {minutes} мин ({time}).\nКогда придёте, нажмите ✅ Пришёл.",
                  "en": "⏰ Work starts in {minutes} min ({time}).\nPress ✅ Came when you arrive."},
    "remind_out": {"uz": "🏁 Ish vaqti tugadi ({time}). Ketayotganingizda 🏁 Ketdim ni bosing.",
                   "ru": "🏁 Рабочее время закончилось ({time}). Уходя, нажмите 🏁 Ушёл.",
                   "en": "🏁 Your working day ended at {time}. Press 🏁 Left when you go."},
    "summary": {"uz": "📋 {day}: {span}, {hours}", "ru": "📋 {day}: {span}, {hours}", "en": "📋 {day}: {span}, {hours}"},
    "summary_late": {"uz": " ({late} kechikish)", "ru": " (опоздание {late})", "en": " ({late} late)"},
    "today": {"uz": "Bugun", "ru": "Сегодня", "en": "Today"},
}


def say(key: str, lang: str, **kw: Any) -> str:
    words = T[key]
    return (words.get(lang) or words["en"]).format(**kw)


def metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """The distance between two points on the Earth (haversine), in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(h)))


def far(distance: float, lang: str) -> str:
    """A distance as people read it: "350 m" (tens of metres), "1,2 km", "12 km" (a decimal comma in uz and ru)."""
    unit_m, unit_km = ("м", "км") if lang == "ru" else ("m", "km")
    if distance < 1000:
        return f"{max(10, int(round(distance / 10.0)) * 10)} {unit_m}"
    km = distance / 1000
    text = f"{km:.1f}" if km < 10 else f"{int(round(km))}"
    return f"{text.replace('.', ',') if lang in ('uz', 'ru') else text} {unit_km}"


class Presence:
    """The live-location check-in of one running company: the sessions, the presses that need a location, the
    positions, the reminders and the summaries. `book`: the package's Book; `app`: its kernel App (tell)."""

    def __init__(self, book_module: Any, book: Any, app: Any):
        self.b, self.book, self.app = book_module, book, app
        self.front = book_module.bot_front(app, getattr(app, "config", None))   # employees' bot: reminders, asks
        self.lock = threading.Lock()
        self.sessions: Dict[int, Dict[str, Any]] = {}     # account → {kind, until, done, choices, said}
        self.hinted: Dict[int, datetime] = {}             # account → when the "nothing to do with it" hint went

    # -------------------------------------------------------------- the people
    def _lang(self, s: Any, account: int, ctx_lang: Optional[str] = None) -> str:
        own = s.langs.get(account)
        if own:
            return own
        if ctx_lang in self.b.LANGS:
            return ctx_lang
        lang = getattr(self.app.engine, "lang", "uz")
        return lang if lang in self.b.LANGS else "en"

    @staticmethod
    def _name(s: Any, account: int, ctx: Dict[str, Any]) -> str:
        entry = s.by_account.get(account)
        return entry["name"] if entry else s.names.get(account) or ctx.get("name") or str(account)

    def _window(self, s: Any, entry: Optional[Dict[str, Any]], now: datetime) -> Optional[Dict[str, Any]]:
        """The shift whose check-in window `now` is in (from WINDOW before its start to its end): today's, or
        yesterday's night shift still running; None on a day off or outside both."""
        for day in (now.date() - timedelta(days=1), now.date()):
            shift = s.schedule(entry, day)
            if not shift["off"] and shift["start"] - WINDOW <= now <= shift["end"]:
                return shift
        return None

    # -------------------------------------------------------------- ✅ / 🏁 (and /keldim, /ketdim)
    def press(self, ctx: Dict[str, Any], kind: str) -> Any:
        """A press that may need a location. Where it does not (verify: none, the person's branch is button_only, a
        check-out without verify_checkout, no branch with a position) the book records it at once, as before. In a
        group the bot cannot see anyone's location: it asks the person privately. In a private chat it opens a session
        and says how to share a live location; `/keldim 2` (a branch button) answers the question which branch."""
        s = self.book.settings()
        account = self.b._telegram_id(ctx.get("telegram_id"))
        if account is None:
            return ""
        entry = s.by_account.get(account)
        if not s.by_location(entry, kind):
            return self.book.press(ctx, kind)
        now = clock.company_now()
        name, lang = self._name(s, account, ctx), ctx["lang"]
        private = ctx.get("chat_kind") == "private"
        if private:
            with self.lock:
                session = self.sessions.get(account)
                choice = None
                if session and session["kind"] == kind and session["until"] >= now and session.get("choices") \
                        and str(ctx.get("arg") or "").isdigit():
                    n = int(ctx["arg"]) - 1
                    choice = session["choices"][n] if 0 <= n < len(session["choices"]) else None
            if choice is not None:
                return self._record(ctx, s, kind, choice)
        last = self.book.last(account)
        if kind == "in" and last and last["kind"] == "in":
            return self.b.say("already_in", lang, name=name, time=last["at"].strftime("%H:%M"))
        if kind == "out" and (last is None or last["kind"] == "out"):
            why = "already_out" if last else "not_in"
            return self.b.say(why, lang, name=name, time=last["at"].strftime("%H:%M") if last else "")
        if not private:                                     # a group cannot see where anyone is: privately, then
            told = self.app.tell(account, say("ask_" + kind, self._lang(s, account)), front=self.front,
                                 feature=self.b.FEATURE)
            if told:
                self._open(account, kind, now, s)
            return say(("group_told" if kind == "in" else "group_told_out") if told else "group_private", lang, name=name)
        self._open(account, kind, now, s)
        return say("ask_" + kind, lang)

    def _open(self, account: int, kind: str, now: datetime, s: Any) -> Dict[str, Any]:
        with self.lock:
            session = {"kind": kind, "until": now + s.session, "done": False, "choices": None, "said": None}
            self.sessions[account] = session
            return session

    # -------------------------------------------------------------- a position
    def located(self, ctx: Dict[str, Any]) -> Any:
        """A location shared in the private chat (App.location): checked, and a mark recorded when it proves the
        person is at a branch. Returns what to say (or None: nothing — an update after the check-in, a stale one)."""
        place = ctx.get("location") or {}
        s = self.book.settings()
        account = self.b._telegram_id(ctx.get("telegram_id"))
        lat, lon = place.get("latitude"), place.get("longitude")
        if account is None or lat is None or lon is None or not s.private:
            return None
        now = clock.company_now()
        sent = place.get("at")
        if isinstance(sent, datetime) and now - sent > STALE:
            return None                                     # delivered late (the bot was away): not where they are now
        lang = ctx.get("lang") or self._lang(s, account)
        edited = bool(place.get("edited"))
        entry = s.by_account.get(account)
        if not (s.by_location(entry, "in") or s.by_location(entry, "out")):
            if edited or not self._hint(account, now):
                return None
            return {"text": say("no_need", lang), "buttons": [[{"text": self.b.say("in_button", lang), "command": "keldim"},
                                                              {"text": self.b.say("out_button", lang), "command": "ketdim"}]]}
        if place.get("forwarded") or not place.get("live"):
            # an edit without live_period is a live location that just ended: Telegram's last position, not a new one
            return None if edited else say("static", lang)
        session = self._session(s, account, entry, now)
        if session is None:
            last = self.book.last(account)
            if (last and last["kind"] == "in") or edited or not self._hint(account, now):
                return None                                 # checked in already, or told a moment ago: quiet
            return {"text": say("no_time", lang), "buttons": [[{"text": self.b.say("in_button", lang), "command": "keldim"}]]}
        if session["done"]:
            return None                                     # marked: the rest of this live location is not needed
        accuracy = place.get("accuracy")
        own = {str((entry or {}).get("branch") or "").casefold(), str((entry or {}).get("branch_id") or "").casefold()} - {""}
        measured = sorted(((metres(float(lat), float(lon), b["lat"], b["lon"]), b) for b in s.places),
                          key=lambda x: (x[0], x[1]["id"].casefold() not in own and x[1]["name"].casefold() not in own))
        inside = [(d, b) for d, b in measured if accuracy is not None and d <= b["radius_m"] and accuracy <= b["radius_m"]]
        if inside:
            close = [(d, b) for d, b in inside if d - inside[0][0] <= CLOSE_M]
            mine = [(d, b) for d, b in close if b["id"].casefold() in own or b["name"].casefold() in own]
            if len(close) == 1 or mine:
                d, b = (mine or close)[0]
                return self._record(ctx, s, session["kind"], (b["name"], d, accuracy, now))
            with self.lock:
                session["choices"] = [(b["name"], d, accuracy, now) for d, b in close[:3]]
            if not self._may_say(session, now):
                return None
            return {"text": say("which", lang),
                    "buttons": [[{"text": "📍 " + b["name"][:40], "command": "keldim" if session["kind"] == "in" else "ketdim",
                                  "arg": str(i + 1)}] for i, (d, b) in enumerate(close[:3])]}
        if not self._may_say(session, now):
            return None
        d, b = measured[0]
        if accuracy is None:
            return say("fuzzy_unknown", lang)
        if accuracy > b["radius_m"] and d <= b["radius_m"] + accuracy:
            return say("fuzzy", lang, accuracy=int(round(accuracy)))
        return say("outside", lang, branch=b["name"], far=far(d, lang))

    def _session(self, s: Any, account: int, entry: Optional[Dict[str, Any]], now: datetime) -> Optional[Dict[str, Any]]:
        """The person's open session — or, without one, a new check-in session when this is their check-in window and
        they are not checked in (a live location sent without pressing ✅)."""
        with self.lock:
            session = self.sessions.get(account)
            if session and session["until"] >= now:
                return session
            self.sessions.pop(account, None)
        if not s.by_location(entry, "in") or self._window(s, entry, now) is None:
            return None
        last = self.book.last(account)
        if last and last["kind"] == "in":
            return None
        return self._open(account, "in", now, s)

    def _may_say(self, session: Dict[str, Any], now: datetime) -> bool:
        with self.lock:
            if session["said"] is not None and now - session["said"] < SAY_EVERY:
                return False
            session["said"] = now
            return True

    def _hint(self, account: int, now: datetime) -> bool:
        with self.lock:
            last = self.hinted.get(account)
            if last is not None and now - last < HINT_EVERY:
                return False
            self.hinted[account] = now
            return True

    def _record(self, ctx: Dict[str, Any], s: Any, kind: str, proof: Tuple[str, float, float, datetime]) -> str:
        """The mark a live location proved: its branch, how far and how sure (never the position), at the moment of the
        position. The session is done: further updates of the same live location are not needed."""
        branch, distance, accuracy, when = proof
        account = self.b._telegram_id(ctx.get("telegram_id"))
        lang = ctx.get("lang") or self._lang(s, account)
        entry = s.by_account.get(account)
        done = self.book.record(kind, account, display=ctx.get("telegram_name") or "",
                                person=(ctx.get("person") or {}).get("name"), chat=str(ctx.get("chat") or ""),
                                front=ctx.get("front") or "main", branch=branch, source="location",
                                distance_m=distance, accuracy_m=accuracy, when=when)
        with self.lock:                                     # recorded (or refused: in already): nothing more to wait for
            session = self.sessions.get(account)
            if session is not None:
                session["done"], session["choices"] = True, None
        name = self._name(s, account, ctx)
        if not done["done"]:
            return self.b.say(done["why"], lang, name=name, time=done["at"].strftime("%H:%M") if done.get("at") else "")
        time = done["at"].strftime("%H:%M")
        if kind == "out":
            text = say("out_done", lang, time=time, branch=branch, hours=self.b.duration(done["minutes"], lang))
        else:
            how = self.book.arrival(s, entry, done)
            text = say("in_done", lang, time=time, branch=branch)
            if isinstance(how, int):
                text += say("in_late", lang, late=self.b.duration(how, lang))
        return text + "\n" + say("stop", lang)

    # -------------------------------------------------------------- reminders and summaries (every minute)
    def tick(self, now: Optional[datetime] = None) -> Optional[str]:
        """Due private messages, each sent once: before each person's start (`remind_before`, unless they checked in;
        after a restart only the latest one that is due, with the minutes really left), at their end while they are
        checked in (`remind_checkout`), and their day's summary once it is over (`daily_summary`: after their check-out
        from their end time on, or SUMMARY_WAIT after the end without one). Only the staff list's people (roles with
        attendance), only with private chats on. None when nothing was due."""
        s = self.book.settings()
        if not s.registry or not s.private or not (s.remind_before or s.remind_checkout or s.daily_summary):
            return None
        now = now or clock.company_now()
        due: List[Tuple[str, int, Dict[str, Any], date, Dict[str, Any], List[int]]] = []
        first = max(s.remind_before) if s.remind_before else 0
        for entry in s.staff:
            account = entry["telegram_id"]
            if account is None:
                continue
            for day in (now.date() - timedelta(days=1), now.date(), now.date() + timedelta(days=1)):
                shift = s.schedule(entry, day)
                if shift["off"]:
                    continue
                if s.remind_before and shift["start"] - timedelta(minutes=first) <= now < shift["start"]:
                    minutes = [m for m in s.remind_before if now >= shift["start"] - timedelta(minutes=m)]
                    if minutes:
                        due.append(("in", account, entry, day, shift, minutes))
                if s.remind_checkout and shift["end"] <= now < shift["end"] + OUT_REMIND_FOR:
                    due.append(("out", account, entry, day, shift, []))
                if s.daily_summary and shift["end"] <= now < shift["end"] + SUMMARY_FOR:
                    due.append(("summary", account, entry, day, shift, []))
        if not due:
            return None
        accounts = sorted({d[1] for d in due})
        days = (now.date() - timedelta(days=1), now.date() + timedelta(days=1))
        store = self.book.store
        sent = {(int(r["telegram_user"]), r["day"], r["what"]) for r in store.query(
            "SELECT telegram_user, day, what FROM checkin_notices WHERE telegram_user = ANY(%s) AND day BETWEEN %s AND %s",
            (accounts, days[0], days[1]))}
        _, since = self.book._moment(now - timedelta(hours=40))
        marks: Dict[int, List[Dict[str, Any]]] = {}
        for r in store.query("SELECT telegram_user, day, kind, at FROM checkin_marks WHERE telegram_user = ANY(%s) "
                             "AND at > %s ORDER BY at, id", (accounts, since)):
            marks.setdefault(int(r["telegram_user"]), []).append({**r, "local": clock.local(r["at"])})
        told = failed = 0
        for what, account, entry, day, shift, minutes in due:
            mine = marks.get(account, [])
            last = mine[-1] if mine else None
            open_in = bool(last and last["kind"] == "in" and now - last["local"] < timedelta(hours=self.b.OPEN_HOURS))
            came = [m for m in mine if m["kind"] == "in" and m["local"] >= shift["start"] - WINDOW]
            lang = self._lang(s, account)
            if what == "in":
                key = f"in{min(minutes)}"
                if (account, day, key) in sent or came or open_in:
                    continue
                if not self._claim(account, day, [key] + [f"in{m}" for m in minutes if m != min(minutes)], now):
                    continue
                left = max(1, int(math.ceil((shift["start"] - now).total_seconds() / 60)))
                text = say("remind_in", lang, minutes=left, time=shift["start"].strftime("%H:%M"))
                buttons = [[{"text": self.b.say("in_button", lang), "command": "keldim"}]]
            elif what == "out":
                if (account, day, "out") in sent or not came or not open_in:      # in since this shift's window
                    continue
                if not self._claim(account, day, ["out"], now):
                    continue
                text = say("remind_out", lang, time=shift["end"].strftime("%H:%M"))
                buttons = [[{"text": self.b.say("out_button", lang), "command": "ketdim"}]]
            else:
                today = [m for m in mine if m["day"] == day]
                if (account, day, "summary") in sent or not today:
                    continue
                if today[-1]["kind"] == "in" and now < shift["end"] + SUMMARY_WAIT:
                    continue                                # still at work: the summary waits for the check-out
                if not self._claim(account, day, ["summary"], now):
                    continue
                text, buttons = self._summary(s, entry, day, today, now, lang), None
            if self.app.tell(account, text, buttons, front=self.front, feature=self.b.FEATURE):
                told += 1
            else:
                failed += 1
        if not told and not failed:
            return None
        if failed:
            self.app.log("reminders_unsent", {"sent": told, "failed": failed})
        return f"{told} private message(s) sent" + (f", {failed} not delivered" if failed else "")

    def _claim(self, account: int, day: date, what: List[str], now: datetime) -> bool:
        """Mark these messages of the day as sent; True when the first was not sent yet (it goes now, once)."""
        _, at = self.book._moment(now)
        with self.book.store.transaction() as conn:
            got = conn.execute("INSERT INTO checkin_notices (telegram_user, day, what, at) VALUES (%s, %s, %s, %s) "
                               "ON CONFLICT DO NOTHING RETURNING what", (account, day, what[0], at)).fetchall()
            for other in what[1:]:
                conn.execute("INSERT INTO checkin_notices (telegram_user, day, what, at) VALUES (%s, %s, %s, %s) "
                             "ON CONFLICT DO NOTHING", (account, day, other, at))
        return bool(got)

    def _summary(self, s: Any, entry: Dict[str, Any], day: date, marks: List[Dict[str, Any]], now: datetime,
                 lang: str) -> str:
        """"📋 Bugun: 08:57–18:04, 9 soat 7 daq (12 daq kechikish)": the first arrival, the last leaving, the hours
        between each ✅ and its 🏁, and the minutes late by their own schedule."""
        p = self.book._person(s, entry, entry["name"], entry["branch"], day, marks, now, listed=True)
        start = p["check_in"].strftime("%H:%M") if p["check_in"] else "—"
        out = p["check_out"]
        span = f"{start}–{self.b._when(out, day)}" if out else start
        hours = self.b.duration(p["minutes"], lang) if out else self.b.say("no_out", lang)
        label = say("today", lang) if day == now.date() else day.strftime("%d.%m")
        text = say("summary", lang, day=label, span=span, hours=hours)
        if p["status"] == "late" and p["late_minutes"]:
            text += say("summary_late", lang, late=self.b.duration(p["late_minutes"], lang))
        return text

    def forget(self) -> None:
        """Sessions and hints that ended (the nightly cleanup): nothing of them is needed after."""
        now = clock.company_now()
        with self.lock:
            for account in [a for a, x in self.sessions.items() if x["until"] < now]:
                self.sessions.pop(account, None)
            for account in [a for a, t in self.hinted.items() if now - t >= HINT_EVERY]:
                self.hinted.pop(account, None)
