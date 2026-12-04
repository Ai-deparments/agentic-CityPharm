"""Another day for the interview, asked by the candidate (the owner's words, 01.12, after a live chat on the recruiter
account: «ertaga borsam boʻladimi indinga vaqtim yoʻqdi» was answered «…vaqtni suhbatda kelishamiz», «Ertaga qulay»
with «xop,» — and HR never knew. «Не должен говорить, что передаст, а вести диалог: „ой, а никак не получится
послезавтра?“, и если он ответил, что ему удобно завтра, написать HR в HR-бот и попросить назначить новый день»).

The conversation, step by step, kept on the chat (`BotChat.data["move"]`), each turn read by code (understand.when /
moving / can_come / refusing: days and times on the company's clock, never a model's guess):

    invited for a time (a SENT invitation)                    not invited yet (the summary waits for HR)
    «indinga vaqtim yoʻq, ertaga boʻladimi?»                   «men faqat payshanba boʻshman»
      → "sure": «Voy, 3-dekabr soat 11:30 umuman boʻlmaydimi?»   → the day is known: HR is asked at once
      ← «yoʻq, qulaymas» / «ertaga qulay» → the day is known     → no day: "day": «Qaysi kun sizga qulay?»
      ← «boʻladi, kelaman» → the old time stands («…kutamiz»)
    the day known → taklif.ask_move: the invitation is MOVE with that day (and the time, when they said one); the hr-desk
    minute job tells the HR person who sent it (else everyone who may decide) with «Nomzod aytgan vaqtga qoʻyish»,
    «Boshqa kun tanlash», «Onlayn oʻtkazish» → "asked": until HR's new invitation reaches them (deliver_invites, marked
    «Suhbat vaqti oʻzgardi»), what they write gets a short answer, never the same one twice.

`turn` returns what to say (a texts.py key with its values) and, for a talking model, what the step needs in English;
the bot sends the model's reply only when the code's checks pass it and it promises nothing of the kind the owner
refused (`HANDS_OFF`). Nothing here reaches a model by itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, time
from typing import Any, Dict, Optional

from ..yollash_models import OPEN_INVITE, InterviewInvite, InviteStatus
from . import understand
from .privacy import clean

KEY = "move"
WAITS = ("move.wait.1", "move.wait.2", "move.wait.3")
# What the owner refused in this conversation (01.12): handing it over, «you will be told», «we agree at the interview».
HANDS_OFF = re.compile(r"(?i)(suhbatda\s+(?:kelish|gaplash|hal\s+qil)|suhbatda\s+aniq|hr\s*(?:ga|га)\s+(?:yetkaz|ayt|"
                       r"xabar|yoz)|xabar\s+(?:beramiz|beriladi|qilamiz)|sizga\s+(?:yozishadi|aytishadi|xabar)|"
                       r"передам|переда[её]м|сообщ(?:им|ат)|вам\s+(?:напишут|сообщ)|на\s+собеседовании\s+(?:обсуд|договор)|"
                       r"договоримся\s+на\s+собесед|ҳрга|hr\s+(?:bilan|siz\s+bilan)\s+bog)")


@dataclass
class Turn:
    key: str                                        # texts.py key of the fixed reply
    kw: Dict[str, str] = field(default_factory=dict)
    needs: str = ""                                 # for the talking model, in English
    asked: bool = False                             # HR was asked just now (the invitation is MOVE)


def _today() -> date:
    from . import taklif
    return taklif._now().date()


def state(chat: Any) -> Dict[str, Any]:
    data = chat.data if isinstance(chat.data, dict) else {}
    mv = data.get(KEY)
    return dict(mv) if isinstance(mv, dict) else {}


def _keep(chat: Any, mv: Optional[Dict[str, Any]]) -> None:
    data = dict(chat.data if isinstance(chat.data, dict) else {})
    if mv:
        data[KEY] = mv
    else:
        data.pop(KEY, None)
    chat.data = data
    chat.save(update_fields=["data", "updated_at"])


def _iso(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


def _day(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _at(value: Any) -> Optional[time]:
    try:
        return time.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def waiting_on(candidate_id: int) -> Optional[InterviewInvite]:
    """The invitation HR is choosing a new time for (MOVE, being picked or on its way) with the day the person asked."""
    return (InterviewInvite.objects.filter(candidate_id=candidate_id, wish_day__isnull=False,
                                           status__in=[InviteStatus.MOVE, InviteStatus.PICKING, InviteStatus.SENDING])
            .order_by("-id").first())


def turn(chat: Any, said: str, lang: str, intent: str = "") -> Optional[Turn]:
    """This message's step in the conversation about another day, or None when it is not about that (the bot answers
    as before). `intent` is the talking model's reading ("reschedule" when it saw one the code did not)."""
    from . import taklif
    if not chat.candidate_id:
        return None
    today = _today()
    mv = state(chat)
    cid = chat.candidate_id
    if mv.get("step") == "asked":
        row = InterviewInvite.objects.filter(id=mv.get("invite")).first()
        if row is None or row.status not in (InviteStatus.MOVE, InviteStatus.PICKING, InviteStatus.SENDING):
            _keep(chat, None)                       # HR's new invitation went (or it was closed): a new talk
            mv = {}
    invited = taklif.sent_last(cid) is not None
    if not mv and not (understand.moving(said, today, strict=not invited) or intent == "reschedule"):
        return None
    open_ = InterviewInvite.objects.filter(candidate_id=cid, status__in=OPEN_INVITE).first()
    if open_ is not None and open_.status == InviteStatus.SENDING and not mv:
        return None                                 # it is reaching them right now: the next message is read again
    sent = taklif.sent_last(cid)
    orig = sent if sent is not None and (open_ is None or open_.status == InviteStatus.MOVE) else None
    w = understand.when(said, today)
    wish = next((d for d in w.wanted if orig is None or d != orig.day), None)
    words = clean(said, 300)
    orig_kw = {"orig": taklif.when_words(orig.day, orig.at, lang)} if orig is not None and orig.day and orig.at else {}
    step = mv.get("step")

    if step == "asked":
        day, at = _day(mv.get("day")), _at(mv.get("at"))
        row = InterviewInvite.objects.filter(id=mv.get("invite")).first()
        if wish is not None and wish != day and row is not None and row.status == InviteStatus.MOVE:
            return _ask(chat, mv, wish, w.at, words, lang)          # another day, while nobody has taken it yet
        shown = taklif.short_day(day, lang) if day else ""
        n = int(mv.get("waits") or 0)
        mv["waits"] = n + 1
        _keep(chat, mv)
        return Turn(WAITS[n % len(WAITS)], {"day": shown},
                    needs=f"nothing: they asked to move the interview to {shown}; HR is choosing the new time and it will "
                          f"be written here. Answer what they wrote in one short, warm line; never name a time, never "
                          f"say again what you already said.")
    if step in ("sure", "day"):
        notes = list(mv.get("said") or []) + [words]
        if wish is not None:
            return _ask(chat, mv, wish, w.at or _at(mv.get("at")), " / ".join(notes), lang)
        if step == "sure" and understand.can_come(said):
            _keep(chat, None)
            return Turn("move.keep", orig_kw, needs="nothing: they will come at the time they were invited after all; "
                                                    "say you are glad and that you expect them then, in a few words.")
        if w.at is not None:
            mv["at"] = w.at.strftime("%H:%M")
        if step == "sure" and (understand.refusing(said) or understand.yes(said) or w.at is not None):
            day = _day(mv.get("day"))
            if day is not None:
                return _ask(chat, mv, day, _at(mv.get("at")), " / ".join(notes), lang)
            mv.update(step="day", said=notes[-3:])
            _keep(chat, mv)
            return Turn("move.day", needs="the day that suits them for the interview: ask it in one short line.")
        mv["said"] = notes[-3:]
        _keep(chat, mv)
        return Turn("move.day.again" if step == "day" else ("move.sure" if orig_kw else "move.day"), orig_kw,
                    needs="the day that suits them for the interview (they did not name one yet): answer what they "
                          "wrote and ask it again softly, in other words than before.")
    # a fresh ask
    mv = {"said": [words], "day": _iso(wish), "at": w.at.strftime("%H:%M") if w.at else None}
    if orig is not None and orig_kw:
        mv["step"] = "sure"
        _keep(chat, mv)
        key = "move.sure" if wish is not None else "move.sure.day"
        old = orig_kw["orig"]
        return Turn(key, orig_kw,
                    needs=f"they were invited to the interview on {old} and say it does not suit them"
                          + (f"; they ask for {taklif.short_day(wish, 'en')}" if wish else "")
                          + f". Ask kindly, like a person, in one short line whether {old} really does not work for them"
                          + ("" if wish else ", and which day would suit them") + ".")
    if wish is not None:
        return _ask(chat, mv, wish, w.at, words, lang)
    mv["step"] = "day"
    _keep(chat, mv)
    return Turn("move.day", needs="the day that suits them for the interview: ask it in one short line.")


def _ask(chat: Any, mv: Dict[str, Any], day: date, at: Optional[time], note: str, lang: str) -> Turn:
    """The day is known: the invitation waits for HR as MOVE with it (taklif.ask_move)."""
    from . import taklif
    invite = taklif.ask_move(chat.candidate_id, day, at, note)
    _keep(chat, {"step": "asked", "invite": invite.id, "day": _iso(day), "at": at.strftime("%H:%M") if at else None})
    shown = taklif.short_day(day, lang)
    kw = {"day": shown, **({"time": at.strftime("%H:%M")} if at else {})}
    return Turn("move.asked.at" if at else "move.asked", kw, asked=True,
                needs=f"nothing more: they asked for {taklif.short_day(day, 'en')}"
                      + (f" at {at.strftime('%H:%M')}" if at else "")
                      + "; you will look at that day and write the new time here. Say so in one short line, warmly; "
                        "never promise that day, never name another time.")
