"""The outbound recruiter's own conversation: when a person answers the company account's first message with interest,
the account itself takes them through the same steps as the candidate bot, in that private chat (the owner's words,
2026-11-18: «он должен проводить опрос и довести его до онбоардинг бота»).

Nothing is written twice: `AccountRecruiter` IS the candidate bot (bot.CandidateBot) on another door. The consent in
words, the vacancy, the name, the phone (typed: an account has no "share my number" button), the interview, the grades,
the card's score, the dialog kept on the chat, the talking model's replies and every check on them are the bot's own
code; only these differ:
- it speaks through the company's Telegram account (`AccountTransport`: account.send; "typing…" and the read mark only
  at a recruiter's pace, human.py, when the account can show them);
- the card is the one the company wrote from (the reserve card of this person, outreach's contact rows), filled and put
  on the vacancy instead of a new one (`_reserve_of`); a new card only when there is none;
- it owns the cards outreach made (origin TELEGRAM / HH / MANUAL): their notices and /stop;
- a reply is read once (`seen`): the account is read by time, and one beat's window overlaps the last.

HR decides, never the code: a hire on the web makes the card's notice (cards.on_stage), and `deliver_notices` sends it
from the account with the onboarding bot's one-time `/start emp_…` link (onboarding.invite_link: the Staff page's own
invite flow). "yoʻq" before the conversation and /stop at any time stop everything (outreach.replies_tick).
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from ..models import Candidate
from ..yollash_models import BotChat, Origin
from . import dialog, human
from . import live            # the cabinet's «Rekruter jonli»
from .bot import MAX_VOICE_BYTES, MAX_VOICE_SECONDS, CandidateBot
from .texts import say

SEEN_MAX = 5000


class AccountTransport:
    """The company account as the bot's Transport: a message goes from the account to the person's private chat."""

    def __init__(self, account: Any) -> None:
        self.account = account

    def call(self, method: str, **params: Any) -> Any:
        if method == "sendMessage":
            return {"message_id": self.account.send(int(params["chat_id"]), str(params.get("text") or ""))}
        if method == "sendChatAction":
            typing = getattr(self.account, "typing", None)  # only at a recruiter's pace (human.py)
            if typing is not None and human.enabled():
                typing(int(params["chat_id"]))
            return {}
        if method == "getMe":
            return {}
        if method == "getFile":                            # a voice message on the account: "acct:<user>:<message>"
            return {"file_path": str(params.get("file_id") or ""), "file_size": 0}
        if method == "sendVenue" and hasattr(self.account, "send_place"):       # the interview's place (taklif.py)
            return {"message_id": self.account.send_place(int(params["chat_id"]), float(params["latitude"]),
                                                          float(params["longitude"]), str(params.get("title") or ""),
                                                          str(params.get("address") or ""))}
        if method in ("sendPhoto", "sendVideo") and params.get("local_file") and hasattr(self.account, "send_media"):
            return {"message_id": self.account.send_media(int(params["chat_id"]), str(params["local_file"]),
                                                          str(params.get("caption") or ""), video=method == "sendVideo")}
        raise RuntimeError(f"{method} is not available on an account")

    def mark_read(self, chat_id: int) -> None:
        """The person's messages marked read (a recruiter's pace: bot._read_mark), when the account can."""
        read = getattr(self.account, "read", None)
        if read is not None:
            read(int(chat_id))

    def fetch_file(self, file_path: str) -> bytes:
        """A voice message's audio, from the account, into memory (the bot writes it to a private temp file it deletes
        right after hearing it)."""
        _, user, message = file_path.split(":", 2)
        return self.account.download(int(user), int(message))


class AccountRecruiter(CandidateBot):
    ORIGINS = (Origin.TELEGRAM, Origin.HH, Origin.MANUAL)
    NEW_ORIGIN = Origin.TELEGRAM
    BUTTONS = False
    CHANNEL = "Telegram (kompaniya akkaunti)"
    DM_LINK = False                                  # this IS the recruiter's chat
    KEEP_SCRIPT = True                               # a person's account: their alphabet, no lists (Jasur 28.11)

    def __init__(self, account: Any, **kw: Any) -> None:
        from . import records
        self.SOURCE = records.OUTBOUND
        super().__init__(AccountTransport(account), **kw)
        self._reserve: Dict[int, List[int]] = {}
        self._seen: Dict[str, None] = {}

    # ------------------------------------------------------------------ one reply from the account
    def _key(self, uid: int, reply: Dict[str, Any]) -> str:
        stamp = reply.get("date")
        stamp = stamp.isoformat() if isinstance(stamp, datetime) else str(stamp or "")
        text = str(reply.get("text") or "")
        if not text and isinstance(reply.get("voice"), dict):           # a voice message: its message id
            text = f"[voice:{reply['voice'].get('message_id')}]"
        return hashlib.sha256(f"{uid}|{stamp}|{text}".encode()).hexdigest()

    def _old(self, uid: int, reply: Dict[str, Any]) -> bool:
        """Read already: this process saw it, or the chat's kept dialog has a word of theirs written at or after it (a
        restart reads the last hour again)."""
        if self._key(uid, reply) in self._seen:
            return True
        when = reply.get("date")
        if not isinstance(when, datetime):
            return False
        row = BotChat.objects.filter(telegram_user_id=uid).only("data").first()
        for turn in dialog.of_chat(row.data) if row is not None else []:
            try:
                if turn.get("heard") and datetime.fromisoformat(str(turn["heard"])) >= when:
                    return True
            except (TypeError, ValueError):
                continue
        return False

    def hear_reply(self, reply: Dict[str, Any], candidates: Sequence[int] = (), language: str = "uz") -> bool:
        """A person the company wrote to answered: the conversation goes on from where they are. Returns whether it was
        answered (False: read already, or nothing to read)."""
        uid = reply.get("user_id")
        text = str(reply.get("text") or "").strip()
        voice = reply.get("voice") if isinstance(reply.get("voice"), dict) else None
        if not uid or not (text or voice) or self._old(int(uid), reply):
            return False
        uid = int(uid)
        live.emit("heard", chat=uid)
        self._seen[self._key(uid, reply)] = None
        while len(self._seen) > SEEN_MAX:
            self._seen.pop(next(iter(self._seen)))
        if candidates:
            self._reserve[uid] = [int(c) for c in candidates]
        if self.pacer is not None:                          # answered after a recruiter's pause (human.py), with the rest
            self.pacer.add(uid, {"reply": dict(reply, user_id=uid), "language": language})
            return True
        self._hear(uid, reply, language, locked=False)
        return True

    # ------------------------------------------------------------------ paced replies (bot._paced)
    def _text_of(self, item: Dict[str, Any]) -> Optional[str]:
        reply = item.get("reply") or {}
        text = str(reply.get("text") or "").strip()
        return text if text and not isinstance(reply.get("voice"), dict) else None

    def _joined(self, last: Dict[str, Any], text: str) -> Dict[str, Any]:
        return {**last, "reply": {**last["reply"], "text": text}}

    def _unit(self, item: Dict[str, Any]) -> None:
        if "reply" not in item:
            super()._unit(item)
            return
        self._hear(int(item["reply"]["user_id"]), item["reply"], str(item.get("language") or "uz"), locked=True)

    def _hear(self, uid: int, reply: Dict[str, Any], language: str, locked: bool) -> None:
        """One reply (or the replies of one pause, joined) answered: a voice message heard first. `locked`: the turn
        lock is held already (a paced answer)."""
        text = str(reply.get("text") or "").strip()
        voice = reply.get("voice") if isinstance(reply.get("voice"), dict) else None
        # the conversation's language holds (the chat's, else the consent's): a voice message has no text to read a
        # language from, and «Ovozli xabarni…» to someone talking Russian was the owner's chat (2026-11-19)
        self._said_text = text
        language = self._known_language(uid, language if text else "")
        user = {"id": uid, "username": str(reply.get("username") or ""), "language_code": "ru" if language == "ru" else "uz"}
        voiced = False
        if voice is not None and not text:
            # a voice message, a round video or an audio file: heard through the company's speech connector (the bot's
            # own _transcribe: a private temp file, deleted at once), then answered as if typed
            lang = "ru" if language == "ru" else "uz"
            seconds = float(voice.get("duration") or 0)
            if seconds > MAX_VOICE_SECONDS or int(voice.get("file_size") or 0) > MAX_VOICE_BYTES:
                self.send(uid, say("voice.long", lang, s=MAX_VOICE_SECONDS))
                return
            text = self._transcribe({"file_id": f"acct:{uid}:{int(voice.get('message_id') or 0)}"}, seconds)
            if not text:
                self.send(uid, say("voice.off", lang))
                return
            voiced = True
        when = reply.get("date")
        update = {"update_id": 0, "message": {"message_id": 0, "chat": {"id": uid, "type": "private"},
                                              "from": user, "text": text, "voiced": voiced,
                                              "heard": when.isoformat() if isinstance(when, datetime) else ""}}
        if locked:
            self.handle(update)
        else:
            with self.turn:
                self.handle(update)

    def _known_language(self, uid: int, said: str) -> str:
        """The language of this conversation: the chat's (after the "yes"), else the one the consent was shown in,
        else what the reply itself reads as (`said`: outreach.language_of), else Uzbek."""
        from .outreach import clear_language
        from . import understand
        from .bot import PHONE_IN
        said_text = getattr(self, "_said_text", "")
        # whole sentences only: a name and a number in Latin letters («Ismim Jasur, 90…», «Jasur 90…») never
        # turn a Russian conversation Uzbek
        row = BotChat.objects.filter(telegram_user_id=int(uid)).first()
        pending = self._pending.get(int(uid))
        script = ((row.data or {}).get("script", "") if row is not None and isinstance(row.data, dict)
                  else (pending or {}).get("script", ""))
        clear = (clear_language(said_text, script) if said_text and not PHONE_IN.search(said_text)
                 and not understand.NAME_LEAD.match(said_text.strip()) else None)
        if row is not None and row.language in ("uz", "ru"):
            if clear and clear != row.language:             # whole words in the other language: follow them (19.11:
                row.language = clear                        # «ha qiziq» after a lone «ю» was answered in Russian)
                row.save(update_fields=["language", "updated_at"])
            return row.language
        if pending and pending.get("lang") in ("uz", "ru"):
            if clear and clear != pending["lang"]:
                pending["lang"] = clear
            return pending["lang"]
        return said if said in ("uz", "ru") else "uz"

    def talking(self, uid: int) -> bool:
        """Whether a conversation with this person is on (the consent shown, or a chat after their "yes")."""
        if int(uid) in self._pending or (self.pacer is not None and self.pacer.busy(int(uid))):
            return True
        return BotChat.objects.filter(telegram_user_id=int(uid)).exists()

    def seen_before(self, uid: int, reply: Dict[str, Any]) -> bool:
        return self._key(int(uid), reply) in self._seen

    def mark_seen(self, uid: int, reply: Dict[str, Any]) -> None:
        """A reply left unanswered on purpose: a later beat's overlapping window does not read it as an answer."""
        self._seen[self._key(int(uid), reply)] = None

    def forget_quiet(self, uid: int, reply: Optional[Dict[str, Any]] = None) -> None:
        """A "no" outreach already acted on (its own stop, nothing more is sent): the conversation goes too, and an
        application this account made that was not decided (a hire stays)."""
        from ..models import StageKind
        from ..yollash_models import Decision
        if reply is not None:
            self._seen[self._key(int(uid), reply)] = None
        self._pending.pop(int(uid), None)
        BotChat.objects.filter(telegram_user_id=int(uid)).delete()
        Candidate.objects.filter(card__origin__in=self.ORIGINS, card__telegram_user_id=int(uid),
                                 job__isnull=False).exclude(card__decision=Decision.HIRED).exclude(
            stage__kind=StageKind.HIRED).delete()

    def _declined(self, uid: int, chat_id: int, lang: str) -> None:
        """A «yoʻq» to the consent: the card made when they wrote first about a vacancy goes too (nothing of theirs is
        kept without their «ha»)."""
        Candidate.objects.filter(job__isnull=True, card__origin__in=self.ORIGINS, card__telegram_user_id=int(uid),
                                 card__consent_at__isnull=True, card__external_ref=f"dm:{int(uid)}").delete()
        super()._declined(uid, chat_id, lang)

    # ------------------------------------------------------------------ the card the company wrote from
    def _reserve_of(self, chat: BotChat) -> Optional[Candidate]:
        """The card the company wrote from: a reserve card, or one HR had put on a vacancy before the first message
        went (reserve → vacancy → «Hozir yubor»; Jasur 28.11: card 1 on «IT texnik yordam» was missed, so the chat
        never saw the first message, offered the sellers' vacancies and made a second card on «Sotuvchi — Sergeli»).
        A card whose interview ran already is not it: a new application in this chat is a new card."""
        from django.db.models import Q

        from ..yollash_models import Decision, OutreachStatus
        ids = self._reserve.get(int(chat.telegram_user_id)) or []
        mine = Candidate.objects.filter(card__origin__in=self.ORIGINS).filter(
            Q(job__isnull=True) | Q(outreach__status=OutreachStatus.SENT, interviews__isnull=True)).exclude(
            card__decision__in=(Decision.HIRED, Decision.REJECTED)).distinct()
        return (mine.filter(id__in=ids).order_by("-id").first() if ids else None) or \
            mine.filter(card__telegram_user_id=chat.telegram_user_id).order_by("-id").first()


def remember_username(account: Any) -> str:
    """The account's own @username, read from the account and kept (RecruitingSettings.recruiter_username): the link
    every text gives candidates to write to (`link`). Never typed by hand; "" when the account has none."""
    from ..yollash_models import RecruitingSettings
    from . import records
    read = getattr(account, "username", None)
    name = str(read() or "").lstrip("@") if callable(read) else ""
    if name and not re.fullmatch(r"[A-Za-z0-9_]{4,64}", name):
        name = ""
    row = records.settings()
    if name and row.recruiter_username != name:
        RecruitingSettings.objects.filter(id=row.id).update(recruiter_username=name)
    return name


def link() -> str:
    """t.me/<the recruiter account> — where candidates write (the owner, 2026-11-19: incoming to the recruiter's own
    chat, not the bot) — or "" while the account has not been read yet."""
    from . import records
    name = str(records.settings().recruiter_username or "")
    return f"https://t.me/{name}" if re.fullmatch(r"[A-Za-z0-9_]{4,64}", name) else ""


def make(account: Any, *, model: Any = None, talk: Any = None, company: str = "", invite: Any = None,
         hear: Any = None, about: str = "") -> AccountRecruiter:
    return AccountRecruiter(account, model=model, talk=talk, company=company, invite=invite, hear=hear, about=about)
