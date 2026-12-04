"""The seller desk in the runtime (docs/seller-desk.md): customers write to the company's seller on Telegram (its own
bot, long polling), Instagram Direct (Meta's webhook, through the seller's API front) and any chat amoCRM connects
(WhatsApp, Telegram, Instagram… amoCRM's account webhook brings the line; the answer is written into the lead's answer
field and the lead's Salesbot sends it); the AI seller answers them
through CompanyAPI, so a customer reaches the seller alone (the front's reach) and every rule of the engine holds
(people's details masked before the model, the answer checked against the seller's sources, the daily budget).

  receiving  — every customer line is journaled in the company's database (the Inbox, front "<seller>:desk") before
               Telegram's offset moves or Meta's webhook is answered, so a restart or a crash loses none: lines never
               started are answered after the restart (recover), lines cut off while being answered are not answered
               twice (a saved order could be saved again): the customer is told a manager will answer. Quick messages
               are answered together after SELLER_REPLY_DELAY seconds; a voice message is heard when voice is on.
  workers    — SELLER_WORKERS customers are answered at once (default: the seller front's concurrency, 16 on the API,
               4 on the subscription); one customer's lines go in order, to one worker at a time, and a worker never
               waits for another customer: a slow answer keeps nobody else waiting while a worker is free. While it
               writes, the customer sees "typing…" on Telegram. Every line is kept, so it is all PostgreSQL: no Redis
               or Celery (docs/seller-desk.md → Load).
  silent     — the seller does not answer a customer staff has taken (the page's "I'll take it", a staff answer from
               the page, a staff answer typed in the Instagram app: SELLER_PAUSE_MINUTES), nor anyone on a channel
               whose AI is switched off; what is written meanwhile is kept for it. Once staff give the customer back,
               the pause ends or the AI is on again, a customer whose last line still has no answer is answered at
               once (wake_waiting, every WAKE_EVERY seconds), never left waiting for their next message.
  held       — an answer the seller was writing when staff took the customer is kept, not sent.
  merged     — lines the customer writes while the seller writes wait in order (one customer, one worker); the answer
               then written is not sent but given back to the seller with them (DRAFT_NOTE), which answers both at
               once: one message when they are about the same thing, its own message for each unrelated one (a line
               of --- between them, `parts`). At most HOLD_MAX answers in a row wait so; a hand-over's always goes.
  test mode  — SELLER_LIVE=false: only SELLER_TESTERS (Telegram ids, Instagram-scoped ids or @usernames) get answers;
               on Instagram the others' answers are kept, not sent.
  comments   — comments under a brand's posts are kept for the pages; the seller does not answer them.
  memory     — each customer is one conversation with the seller, which sees its recent lines: up to
               SELLER_MEMORY_TOKENS (15 000) of them, SELLER_MEMORY_MESSAGES (60), from the last SELLER_MEMORY_DAYS (30);
               /new (Telegram or Direct) starts a new conversation — the old lines stay on the page and searchable.
The seller's own tools (the seller-desk package: orders, leads, handoffs, demand) know the customer from `serving`."""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Mapping, Optional

from agentco.setup_text import MESSAGES

from . import channels as ch
from .channels import SendError
from .managers import SILENT_UNTIL_ON
from .models import SellerChannel, SellerCustomer, SellerMessage, SellerOrder, SellerSeen, SellerSetting



class _Log:
    """The runtime's log is its standard output, on the company's clock (as runtime/__main__.py prints); never what a
    customer wrote."""

    def line(self, msg: str, *args: Any) -> None:
        try:
            from agentco.runtime.clock import company_now
            stamp = f"{company_now():%H:%M:%S}"
        except Exception:  # noqa: BLE001
            stamp = time.strftime("%H:%M:%S")
        print(f"[{stamp}] " + (msg % args if args else msg), flush=True)

    info = warning = error = line


logger = _Log()
AGENT = "marketing.seller"
POLL_WAIT = 50                         # Telegram long polling, seconds
PUBLIC_TTL = 15 * 60                   # seconds a made picture waits at the seller front's /made/<name> for Instagram
PROFILE_DAYS = 30                      # Instagram customers without a name looked up at each start, this far back
TEST_EVERY = 3.0                       # seconds the page's test mode and testers are kept read
PUBLIC_KEEP = 20                       # made pictures kept there at once, the oldest dropped first
PUBLIC_NAME = re.compile(r"[A-Za-z0-9_-]{32}\.(jpg|png|webp)")
PUBLIC_TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
HOOKED_RECHECK = 600.0                 # a bot another program reads (its webhook) is looked at again every 10 minutes
ECHO_CHECK = 5.0                       # our send call returns the message id a moment after Meta sends its echo
ECHO_WORDS = 120                       # seconds: an echo with the words we sent this customer lately is ours (its id
                                       # differs from the send call's on Instagram with Facebook login)
TYPING_EVERY = 4.5                     # Telegram shows "typing…" for 5 seconds after each sendChatAction
DEFAULT_WORKERS = 4                    # when the seller's front is missing (no AI answers then anyway)
MAX_WORKERS = 64
BUSY_NOTE = 60.0                       # seconds between two "every worker is busy" lines in the log
WAKE_EVERY = 5.0                       # how often customers left waiting after a silence are looked for
TG_NOTES = (("photo", "[rasm]"), ("video", "[video]"), ("video_note", "[dumaloq video]"), ("voice", "[ovozli xabar]"),
            ("audio", "[audio]"), ("document", "[fayl]"), ("sticker", "[stiker]"), ("animation", "[gif]"))
TG_MEDIA = ("photo", "voice", "audio", "video", "video_note", "document", "sticker", "animation")
AMO_NOTES = {"voice": "[ovozli xabar]", "audio": "[ovozli xabar]", "picture": "[rasm]", "video": "[video]",
             "file": "[fayl]", "sticker": "[stiker]"}
IG_NOTES = {"image": "[rasm]", "audio": "[ovozli xabar]", "video": "[video]", "file": "[fayl]",
            "share": "[post ulashildi]", "ig_reel": "[reels ulashildi]", "reel": "[reels ulashildi]",
            "story_mention": "[hikoyada belgiladi]"}
# A customer's story that tags the brand, as amoCRM («Mentioned you in their story») or Instagram (the note above) brings
# it: kept on the page, never answered (the owner, 2026-11-14: «mention qilsa mention yozish shart emas»).
MENTION = re.compile(r"(?i)\s*(?:mentioned you in (?:their|his|her) story|упомянул\S*\s+вас\s+в\s+(?:сво\S+\s+)?истори\S*"
                     r"|\[hikoyada belgiladi[^\]]*\])\s*")
# A post, reel or story shared in Direct, as amoCRM brings it (Instagram gives no program what it is; docs/seller-desk.md).
RESTRICTED = re.compile(r"(?is)\s*(?:the message could not be displayed due to api restrictions"
                        r"|сообщение не\s+(?:может быть|удалось)\s+отобра\S*.{0,40}?ограничени\S*\s+api)\s*\.?\s*")
AD_CARD_SECONDS = 180                  # a chat opened from an ad: Instagram puts the ad's post first, as the lead is made
POST_LINK = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,40})", re.I)
PHONE_ASK = re.compile(r"telefon|raqam|телефон|номер|рақам|phone number", re.I)
PHONE_TYPED = re.compile(r"(?:\d[\s()-]?){9,}")
# A phone a customer wrote (phone_lead): an Uzbek number (+998, the operator's two digits, 3-2-2), or any other written
# with its +country; never a sum ("1 500 000 so'm", "150 000 000"), whose groups do not fall so.
PHONE_FOUND = re.compile(r"(?<![\d+])(?:\+?998[\s()-]*)?\(?[2-9]\d\)?[\s-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)"
                         r"|(?<![\d+])\+\d[\d\s()-]{8,16}\d(?!\d)")
PICTURE_SEEN = re.compile(r"\[(?:rasm|video|dumaloq video)(?::\s*«[^»]*»)?\]")   # what a picture shows is not their phone
COMMAND = re.compile(r"^/(start|help|new)(?:@\w+)?(?:\s+(\S.*))?$", re.S)
MISSED_PREFACE = ("While you were not answering, the company's staff talked to this customer by hand. Lines since your "
                  "last answer (already handled: do not repeat or contradict what staff said):\n")
WAKE_NOTE = ("\n\nStaff have given this customer back to you, and their last message(s) above have no answer yet: answer "
             "the customer now, picking up where the conversation is.")
DRAFT_NOTE = ("The customer wrote again while you were writing your answer, so it was not sent.\nYour unsent answer:\n"
              "{draft}\n\nThe customer's new message(s):\n{body}\n\nWrite now ONE message that answers all of it, short "
              "(the owner, 2026-11-21: «bittada qilib jo'natgani yaxshi»). Only when they asked about clearly unrelated "
              "things and one message would be long: the unsent answer (shorter) first, a line with only ---, then a "
              "short answer to the new message. Never say that a message was not sent.")
# What a line written by hand from the company's Telegram account shows when it was not words (2026-11-21).
STAFF_NOTES = {"photo": "[rasm]", "voice": "[ovozli xabar]", "audio": "[audio]", "video": "[video]",
               "video_note": "[dumaloq video]", "document": "[fayl]", "sticker": "[stiker]", "animation": "[video]"}
PICTURES_KEPT = 4                      # a customer's latest pictures the seller may look at (look_at_picture)
PICTURE_BYTES = 4 * 1024 * 1024        # a bigger picture is not shown to the model
HOLD_MAX = 2                           # answers held in a row for one customer before one goes out anyway
ECHO_SECONDS = 7200.0                  # the seller's own words coming back within this long are never answered
ECHO_CHARS = 40                        # ...when this long at least (a "Rahmat" may well be the customer's own)
MAX_PARTS = 3                          # messages one answer may be sent as
PART_LINE = re.compile(r"^[ \t]*-{3,}[ \t]*$", re.M)   # the seller's line between two separate messages


_CURRENT: ContextVar[Optional[Dict[str, Any]]] = ContextVar("agentco_seller_customer", default=None)
HANDED_OVER_DAYS = 3650                # a hand-over lasts until staff give the customer back on the page
EVENING_LOOK = 30.0                    # how often the desk looks whether SELLER_EVENING has come
AD_LEADS_BACK_HOURS = 48                # at a start, a lead for each who came from an ad this long ago and
                                       # has none (made before the desk made them itself, 2026-11-16)
EVENING_SILENT_HOURS = 20.0            # asked at least this long ago and silent since: their lead is closed (the evening
                                       # before: the next evening run comes 24 h after the question)
EVENING_NOTE = ("(Not the customer's words: the customer went silent after your last answer today. Write them one short "
                "follow-up question now: one sentence, in their language and alphabet, about what they were interested "
                "in, easy to answer (which one, for whom, whether they still want it). No greeting, no thanks, no new "
                "product, no price, nothing you already said. If nothing is worth asking — they said no or goodbye, "
                "they will come to the shop, it is a partnership offer, their matter is with a manager, or your last "
                "message already asked the same — write exactly: NONE)")
DESK: Optional["Desk"] = None          # the runtime's desk (start); the Instagram and amoCRM webhooks reach it here


def current_customer() -> Optional[Dict[str, Any]]:
    """The customer the seller is answering in this thread: {id, channel, brand, ref, name, username, source}, or
    None outside the desk (the board, a staff member asking the seller)."""
    return _CURRENT.get()


def crm_stage(customer: Mapping[str, Any], stage: str) -> Dict[str, Any]:
    """The seller-desk package's door to the customer's amoCRM lead: move it forward to `stage` (channels.amo_move_lead).
    Only an amoCRM customer's lead, only while the desk runs; never an error for the seller."""
    desk = DESK
    if desk is None or str(customer.get("channel") or "") != "amo" or not str(customer.get("id") or "").isdigit():
        return {"moved": False, "why": "not_amo"}
    return desk.amo_stage(int(customer["id"]), stage)


def crm_task(customer: Mapping[str, Any], key: str, responsible: Any = 0, force: bool = False,
             **kw: Any) -> Dict[str, Any]:
    """The seller-desk package's door to a task in amoCRM for this customer's people (MESSAGES[key], in the company's
    language): a handoff, a lead or an order that a person must act on; `responsible`: whose turn it is
    (crm_task_users). Only an amoCRM customer, only while the desk runs; never an error for the seller."""
    desk = DESK
    if desk is None or str(customer.get("channel") or "") != "amo" or not str(customer.get("id") or "").isdigit():
        return {"made": False, "why": "not_amo"}
    return desk.amo_task(int(customer["id"]), key, responsible=responsible, force=force, **kw)


def crm_contact(customer: Mapping[str, Any], phone: Any = "", name: Any = "") -> Dict[str, Any]:
    """The seller-desk package's door to the customer's amoCRM contact card: the phone and the name they gave written
    on it (channels.amo_contact_fill). Only an amoCRM customer, only while the desk runs; never an error for the seller."""
    desk = DESK
    if desk is None or str(customer.get("channel") or "") != "amo" or not str(customer.get("id") or "").isdigit():
        return {"filled": False, "why": "not_amo"}
    return desk.amo_contact(int(customer["id"]), phone, name)


def at_work(customer: Mapping[str, Any]) -> bool:
    """An amoCRM customer writing in the company's working hours (SELLER_WORK_HOURS): the seller asks the name, the
    phone and the problem and hands them to an operator (the owner, 2026-11-14). False outside an amoCRM chat."""
    desk = DESK
    if desk is None or str(customer.get("channel") or "") != "amo":
        return False
    return ch.at_work(desk.env)


def after_hours(customer: Mapping[str, Any]) -> str:
    """Outside SELLER_WORK_HOURS: when a manager is at work again ("ertaga soat 09:00 da"), for what the seller promises
    (the owner, 2026-11-14: never «ertaga 09:00 da menejer bog'lanadi» to a customer nobody was given); "" at work, when
    the hours are not set, or outside the desk."""
    desk = DESK
    if desk is None or not customer:
        return ""
    return ch.work_when(desk.env)


def crm_task_users(customer: Mapping[str, Any]) -> List[int]:
    """The amoCRM users this customer's tasks go to in turn (AMOCRM_TASK_USERS); [] outside an amoCRM chat."""
    desk = DESK
    if desk is None or str(customer.get("channel") or "") != "amo":
        return []
    return ch.amo_task_users(desk.env)


def crm_hand_over(customer: Mapping[str, Any], assignee: Any = None) -> bool:
    """The seller-desk package's door to handing an amoCRM customer over to staff (the owner's rule, 2026-11-10): the
    seller sends the answer it is writing, then stays silent for this customer. False outside an amoCRM chat."""
    desk = DESK
    if desk is None or str(customer.get("channel") or "") != "amo" or not str(customer.get("id") or "").isdigit():
        return False
    desk.hand_over(int(customer["id"]), assignee)
    return True


def tell_lead_watcher(text: str, picture: Optional[bytes] = None) -> Optional[bool]:
    """The seller-desk package's door to the Telegram account the page chose for new leads (Marketing → Messages →
    Leads; seller_settings `lead_notify`), through the company's main bot: None when none is chosen (the package's own
    `notify` then), else whether it went. The account was checked when it was chosen: the bot reached it then. With
    `picture` (the design the customer liked) a card: the picture with the text under it (else the text alone)."""
    desk = DESK
    if desk is None:
        return None
    try:
        chat = (desk.db(SellerSetting, "text", "lead_notify") or "").split(" ", 1)[0]
    except Exception as exc:  # noqa: BLE001 — the setting not read: the package's own notify
        logger.warning("seller: the leads' account not read: %s", type(exc).__name__)
        return None
    if not chat:
        return None
    token = str(desk.env.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if picture and token and len(text) <= 1000:
        try:
            from agentco.runtime.telegram import tg_html, tg_upload
            tg_upload(token, "sendPhoto", {"chat_id": chat, "caption": tg_html(text)[:1024], "parse_mode": "HTML"},
                      {"photo": ("dizayn.jpg", picture)})
            return True
        except Exception as exc:  # noqa: BLE001 — the text alone next
            logger.warning("seller: the lead's card not sent with its picture: %s", type(exc).__name__)
    sender = (getattr(getattr(desk.engine, "hub", None), "senders", None) or {}).get("main")
    if sender is None:
        return False
    try:
        sender(chat, text, None)
        return True
    except Exception as exc:  # noqa: BLE001 — they blocked the bot, say: the owner is told instead
        logger.warning("seller: a new lead not told to the page's account: %s", type(exc).__name__)
        return False


@contextmanager
def serving(customer: Dict[str, Any]) -> Iterator[None]:
    token = _CURRENT.set(customer)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def now() -> datetime:
    return datetime.now(timezone.utc)


def plain(text: str) -> str:
    """The seller's answer as a customer's chat shows it: no Markdown marks."""
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", text or "")
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text, flags=re.S)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.M)
    text = text.replace("`", "")
    return text.strip()


def picture_type(data: bytes) -> str:
    """A picture's media type by its first bytes (what the model is shown), "" for anything else."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"GIF8":
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def customer_pictures(customer: Mapping[str, Any], last: int = 1) -> List[Dict[str, str]]:
    """The seller-desk package's door to what a customer sent: their latest pictures as a tool gives the model
    pictures (`_images`), newest last; [] outside the runtime's desk."""
    if DESK is None or not customer or not customer.get("id"):
        return []
    return DESK.pictures(int(customer["id"]), last)


def parts(text: str) -> List[str]:
    """The messages an answer is sent as: the seller puts a line of only --- between answers to unrelated questions
    (the seller-desk package's CUSTOMER_RULES); at most MAX_PARTS, the rest kept together in the last."""
    pieces = [p.strip() for p in PART_LINE.split(text or "") if p.strip()]
    if len(pieces) > MAX_PARTS:
        pieces = pieces[:MAX_PARTS - 1] + ["\n\n".join(pieces[MAX_PARTS - 1:])]
    return pieces


def display_name(c: Mapping[str, Any]) -> str:
    if c.get("name"):
        return str(c["name"])
    if c.get("username"):
        return f"@{c['username']}"
    return {"tg": "Telegram customer", "tga": "Telegram customer",
            "amo": "amoCRM customer"}.get(str(c.get("channel")), "Instagram customer")


def tg_source(param: str) -> str:
    return f"tg:{param.strip()[:100]}" if param and param.strip() else "organic"


def ig_source(message: Mapping[str, Any], event: Optional[Mapping[str, Any]] = None) -> str:
    """Where an Instagram customer came from: an ad, an ig.me link, a story, else organic."""
    ref = message.get("referral") or (event or {}).get("referral") or {}
    if ref.get("source") == "ADS" or ref.get("ad_id"):
        title = (ref.get("ads_context_data") or {}).get("ad_title")
        return f"ad:{ref.get('ad_id', '')}" + (f" · {title}" if title else "")
    if ref.get("ref"):
        return f"link:{ref['ref']}"
    story = (message.get("reply_to") or {}).get("story")
    if story:
        return f"story:{story.get('id', '')}"
    return "organic"


def shared_note(kind: str, payload: Mapping[str, Any]) -> str:
    """An Instagram attachment as the seller reads it: a shared post or reel keeps its caption (Meta's `title`) and its
    instagram.com link or media id, so the seller can answer what it is about (seller-desk:look_at_post)."""
    note = IG_NOTES.get(kind, "[ilova]")
    if kind not in ("share", "ig_reel", "reel", "story_mention"):
        return note
    extra = []
    title = " ".join(str(payload.get("title") or "").split())[:500]
    if title:
        extra.append(f"matni: «{title}»")
    url = str(payload.get("url") or "")
    if "instagram.com/" in url:
        extra.append(url[:300])
    elif str(payload.get("reel_video_id") or "").isdigit():
        extra.append(f"id: {payload['reel_video_id']}")
    return f"{note[:-1]}: {'; '.join(extra)}]" if extra else note


def tg_media(message: Mapping[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """What the pages need to show a customer's photo, voice or file: the Bot API file id (the token stays here)."""
    for key in TG_MEDIA:
        item = message.get(key)
        if not item:
            continue
        if key == "photo":
            item = item[-1]                                          # the largest size
        return [{"kind": key, "file_id": item.get("file_id", ""), "name": item.get("file_name", ""),
                 "mime": item.get("mime_type", "")}]
    return None


def ig_media(message: Mapping[str, Any]) -> Optional[List[Dict[str, Any]]]:
    media = [{"kind": a.get("type", ""), "url": (a.get("payload") or {}).get("url", "")}
             for a in message.get("attachments") or []]
    return media or None


def kept(message: Mapping[str, Any]) -> Dict[str, Any]:
    """A message as the journal keeps it: never a position (a shared location or venue says only that it was shared)."""
    out = dict(message)
    for key in ("location", "venue"):
        if out.get(key):
            out[key] = {"shared": True}
    return out


def database_error(exc: BaseException) -> bool:
    """The database could not keep it for now (down, restarting, a lost connection): the caller must not confirm the
    delivery, so it comes again. A refusal of the data itself (a constraint, bad data) is not: retrying it would hold
    up every line after it for ever, so it is logged and passed."""
    try:
        from django.db import InterfaceError, OperationalError
    except Exception:  # noqa: BLE001
        return False
    return isinstance(exc, (OperationalError, InterfaceError))


class Desk:
    """One per runtime: the Telegram poller, the Instagram webhook's events, the journal they write to, and the pool of
    workers that answers customers."""

    def __init__(self, engine: Any, api: Any, env: Optional[Mapping[str, str]] = None):
        self.engine, self.api, self.store = engine, api, engine.store
        self.env: Mapping[str, str] = env if env is not None else os.environ
        self.fid = ch.front_id(self.env)
        self.front = f"{self.fid}:desk"                             # the Inbox journal's front for the desk's lines
        self.agent = str(self.env.get("SELLER_AGENT") or AGENT)
        self._qlock = threading.Lock()
        self._queued: Dict[int, List[Dict[str, Any]]] = {}          # customer → lines inside the quick-messages wait
        self._timers: Dict[int, threading.Timer] = {}
        self._waiting: Dict[int, List[Dict[str, Any]]] = {}         # customer → lines ready, waiting for a worker
        self._answering: set = set()                                # customers a worker is answering right now
        self._idle = threading.Condition(self._qlock)               # told whenever a worker lets a customer go
        self._keyboard: set = set()                                # Telegram chats shown the phone button
        self._gave_phone: set = set()                              # Telegram chats whose customer sent a number
        self._stop = threading.Event()
        self.workers = self._workers()
        self._pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="seller")
        self._warned: set = set()
        self._busy_said = 0.0
        self._inbox: Any = None
        self._amo_lead: Dict[int, str] = {}                         # amoCRM customer → the lead their answer goes to
        self._amo_ad_seen: set = set()                              # amoCRM customers whose lead's ad was looked at
        self._amo_talk: Dict[int, str] = {}                         # amoCRM customer → their chat (talk) id
        self._amo_brand: Dict[int, str] = {}                        # amoCRM customer → the brand of their chat's source
        self._handing: set = set()                                  # handed over in this answer: it still goes out
        self._drafts: Dict[int, tuple] = {}                         # customer → (an answer not sent, its message ref)
        self._lead_source: Dict[str, str] = {}                      # amoCRM lead → the source it came through
        self._lead_ad: Dict[str, str] = {}                          # amoCRM lead → the ad it came from ("ad:<id>" or "")
        self._pictures: Dict[int, List[tuple]] = {}                 # customer → their latest pictures (channel, ref)
        self._plock = threading.Lock()
        self._said: Dict[str, float] = {}                           # the seller's recent answers (flat) → when sent
        self._held: Dict[int, int] = {}                             # customer → answers held in a row
        self._media: Dict[int, List[Dict[str, Any]]] = {}           # customer → pictures made, sent after the words
        self._public: Dict[str, tuple] = {}                         # name → (bytes, type, until): Instagram fetches it
        self._testing: Any = None                                   # (when read, live, testers by scope)
        self._delay: Any = None                                     # (when read, the page's reply delay)

    def _workers(self) -> int:
        """SELLER_WORKERS, else the seller front's concurrency (company.yaml fronts: seller: concurrency, else 16 on
        the API and 4 on the subscription)."""
        try:
            n = int(float(str(self.env.get("SELLER_WORKERS") or "").strip() or 0))
        except ValueError:
            n = 0
        if n <= 0:
            try:
                n = int(self.api.concurrency(self.fid))
            except Exception:  # noqa: BLE001 — no seller front yet
                n = DEFAULT_WORKERS
        return max(1, min(n, MAX_WORKERS))

    @property
    def inbox(self) -> Any:
        if self._inbox is None:
            from agentco.runtime.conversations import Inbox
            self._inbox = Inbox(self.store)
        return self._inbox

    # ------------------------------------------------------------------ database
    def m(self, model: Any) -> Any:
        return self.store.manager(model)

    def db(self, model: Any, method: str, *args: Any, **kwargs: Any) -> Any:
        with self.store.using():
            return getattr(self.m(model), method)(*args, **kwargs)

    def customer(self, cid: int) -> Dict[str, Any]:
        return self.db(SellerCustomer, "row", cid)

    def log(self, cid: int, direction: str, author: str, text: str, at: Optional[datetime] = None,
            **kwargs: Any) -> Optional[int]:
        try:
            return self.db(SellerMessage, "log", cid, direction, author, text, at or now(), **kwargs)
        except Exception as exc:                                   # a reply never stops because its record failed
            logger.warning("seller: message record for %s failed: %s", cid, repr(exc)[:200])
            return None

    def paused(self, c: Mapping[str, Any]) -> bool:
        until = c.get("paused_until")
        return bool(until and until > now())

    def ai_off(self, channel: str) -> bool:
        """The channel's switch; amoCRM's starts off and stays so until staff switch it on (SILENT_UNTIL_ON)."""
        try:
            return bool(self.db(SellerChannel, "ai_off", channel))
        except Exception:
            return channel in SILENT_UNTIL_ON

    def silent(self, c: Mapping[str, Any]) -> bool:
        """The seller says nothing to this customer: their channel's AI is off, staff have them, or their brand is quiet.
        In test mode a tester is answered even where the channel's AI is off (switching test mode on switches every
        channel off and locks the switches, the owner, 2026-11-21): the switches are for everyone else."""
        return self.channel_off(c) or self.paused(c) or self.brand_quiet(c)

    def channel_off(self, c: Mapping[str, Any]) -> bool:
        """The customer's channel has its AI off for them: in test mode a tester is answered all the same."""
        return self.ai_off(c["channel"]) and (self.live() or not self.tester(c))

    def brand_of(self, c: Mapping[str, Any]) -> str:
        """The brand the customer wrote to: kept with them (Instagram, lead forms), else for an amoCRM chat the brand
        its source belongs to (found in the worker: _amo_brand_of; kept as amo_brand, so known after a restart too); ""
        when not known (Telegram's one bot)."""
        if c.get("brand"):
            return str(c["brand"])
        if c.get("channel") != "amo":
            return ""
        return self._amo_brand.get(int(c["id"]), "") or str(c.get("amo_brand") or "")

    def brand_quiet(self, c: Mapping[str, Any]) -> bool:
        """The AI does not answer this brand's customers (META_BRANDS seller_ai: false): their lines wait for staff."""
        brand = self.brand_of(c)
        return bool(brand) and brand in ch.quiet_brands(self.env)

    def _amo_brand_of(self, cid: int) -> None:
        """Off the webhook's two seconds: which brand's Instagram an amoCRM chat came through, by its source: a brand's
        `amo_sources`, else the Instagram account amoCRM named the source after (channels.amo_learn_sources, matched to
        a brand's ig_user_id). Kept once found; not found yet, asked again with the next message."""
        if cid in self._amo_brand or not ch.brand_rules(self.env):
            return
        try:
            source = ch.amo_source(self.env, self._amo_talk.get(cid, ""), self._amo_lead.get(cid, ""))
            key = self._amo_talk.get(cid) or self._amo_lead.get(cid)
            if source and key:
                self._lead_source[key] = source                     # read once: is_comment() needs it too
            brand = ch.amo_brand(self.env, source) if source else ""
            if source and not brand:
                ch.amo_learn_sources(self.env)
                brand = ch.amo_brand(self.env, source)
        except Exception as exc:  # noqa: BLE001 — never holds up the answer; asked again with the next message
            logger.warning("seller: the source of amoCRM customer %s not read: %s", cid, type(exc).__name__)
            return
        if brand:
            self._amo_brand[cid] = brand
            logger.info("seller: amoCRM customer %s writes to %s (source %s)", cid, brand, source)
            try:                                                    # kept: the pages show and filter leads by it
                self.db(SellerCustomer, "set_amo_brand", cid, brand)
            except Exception as exc:  # noqa: BLE001
                logger.warning("seller: the brand of amoCRM customer %s not kept: %s", cid, type(exc).__name__)

    def fill_amo_brands(self, limit: int = 1000, pause: float = 0.3) -> int:
        """The brand of amoCRM customers from before it was kept (seller 0006), or not found then: read from each one's
        lead's source, a few a second (amoCRM allows 7). Returns how many were found."""
        if not ch.brand_rules(self.env):
            return 0
        found, learned = 0, False
        for row in self.db(SellerCustomer, "amo_without_brand", limit):
            if self._stop.is_set():
                break
            cid = int(row["id"])
            try:
                brand = self._amo_brand.get(cid, "")
                if not brand:
                    source = ch.amo_source(self.env, "", str(row["lead"] or ""))
                    brand = ch.amo_brand(self.env, source) if source else ""
                    if source and not brand and not learned:
                        learned = True
                        ch.amo_learn_sources(self.env)
                        brand = ch.amo_brand(self.env, source)
                    if pause:
                        self._stop.wait(pause)
                if brand:
                    self._amo_brand[cid] = brand
                    self.db(SellerCustomer, "set_amo_brand", cid, brand)
                    found += 1
            except Exception as exc:  # noqa: BLE001 — the next customer; this one is tried again at the next start
                logger.warning("seller: the brand of amoCRM customer %s not read: %s", cid, type(exc).__name__)
        return found

    def fill_profile(self, c: Mapping[str, Any]) -> bool:
        """An Instagram customer's name and @username from Meta (the page then shows them, never «Instagram mijoz»)."""
        try:
            profile = ch.ig_profile(self.env, str(c.get("brand") or ""), str(c["ref"]))
        except Exception:  # noqa: BLE001 — never a reason not to go on
            profile = {}
        if profile and (profile.get("name") or profile.get("username")):
            self.db(SellerCustomer, "set_profile", int(c["id"]), profile.get("name", ""), profile.get("username", ""))
            return True
        return False

    def _fill_profiles(self) -> None:
        """At each start, after its own work: the Instagram customers of the last PROFILE_DAYS days known by neither name
        nor username (they wrote while the AI was off, say) get theirs, a few a second."""
        if self._stop.wait(45):
            return
        try:
            rows = self.db(SellerCustomer, "nameless", "ig", now() - timedelta(days=PROFILE_DAYS))
            found = 0
            for c in rows:
                if self._stop.wait(0.3):
                    return
                found += self.fill_profile(c)
            if rows:
                logger.info("seller: %d of %d Instagram customer(s) without a name found", found, len(rows))
        except Exception as exc:  # noqa: BLE001
            logger.warning("seller: Instagram names not filled: %s", type(exc).__name__)

    def _fill_brands(self) -> None:
        if self._stop.wait(60):                                     # after the start's own work
            return
        try:
            logger.info("seller: the brand of %d amoCRM customer(s) found from their lead's source",
                        self.fill_amo_brands())
        except Exception as exc:  # noqa: BLE001
            logger.warning("seller: amoCRM brands: %s", type(exc).__name__)

    def lang(self, cid: int) -> str:
        """The language of the desk's own words (the greeting, "a new conversation", the evening question): the
        company's (company.yaml `language`), never the language of a customer's Telegram app, which is often English or
        Russian for people who write in Uzbek (the owner, 2026-11-21). The seller's answers follow what they write."""
        return self.engine.lang if getattr(self.engine, "lang", "") in ("uz", "ru", "en") else "uz"

    def say(self, key: str, cid: int, **kw: Any) -> str:
        company = self.engine.org.get("company", {}).get("name", "")
        return MESSAGES[key][self.lang(cid)].format(company=company, **kw)

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        try:
            resumed = self.recover()
            if resumed:
                logger.info("seller: %d line(s) from before the restart answered now", resumed)
        except Exception as exc:  # noqa: BLE001 — the desk still starts; the lines stay in the journal
            logger.error("seller: journal not read: %s", repr(exc)[:200])
        try:
            made = self.db(SellerCustomer, "leads_for_ads", now() - timedelta(hours=AD_LEADS_BACK_HOURS))
            if made:
                logger.info("seller: %d customer(s) who came from an ad listed as leads", made)
        except Exception as exc:  # noqa: BLE001 — a lead row is only a listing: the desk still starts
            logger.warning("seller: leads for ads: %s", repr(exc)[:200])
        logger.info("seller: %d worker(s)", self.workers)
        token = ch.bot_token(self.env)
        if token:
            clash = [fid for fid, f in self.api.fronts.items()
                     if f.get("type") == "telegram" and f.get("token_env") and os.environ.get(f["token_env"]) == token]
            if clash:
                logger.error("seller: SELLER_BOT_TOKEN is the bot of the front %s: the seller needs a bot of its own",
                             clash[0])
            else:
                threading.Thread(target=self._poll_forever, name="seller-telegram", daemon=True).start()
        threading.Thread(target=self._upkeep, name="seller-upkeep", daemon=True).start()
        threading.Thread(target=self._wake_forever, name="seller-wake", daemon=True).start()
        if ch.evening_at(self.env) is not None:
            threading.Thread(target=self._evening_forever, name="seller-evening", daemon=True).start()
        if ch.brand_rules(self.env) and ch.amo_host(self.env):
            threading.Thread(target=self._fill_brands, name="seller-brands", daemon=True).start()
        if ch.ig_accounts(self.env):
            threading.Thread(target=self._fill_profiles, name="seller-profiles", daemon=True).start()

    def stop(self) -> None:
        """Stop taking lines; lines still inside the quick-messages wait stay in the journal for the next start."""
        self._stop.set()
        with self._qlock:
            for timer in self._timers.values():
                timer.cancel()
            self._timers.clear()

    def _wake_forever(self) -> None:
        while not self._stop.wait(WAKE_EVERY):
            try:
                self.wake_waiting()
            except Exception as exc:  # noqa: BLE001 — the next look tries again
                logger.warning("seller: waiting customers: %s", type(exc).__name__)

    def wake_waiting(self) -> int:
        """Answer the customers left waiting after a silence (SellerCustomerManager.left_waiting): each goes to a
        worker as any customer does, unless their lines are already on their way. Returns how many. Not amoCRM's: an
        answer there goes only through a waiting Salesbot request, so theirs comes with their next message."""
        if not self.seller_ready():
            return 0
        woken = 0
        for cid in self.db(SellerCustomer, "left_waiting", now(), skip=("amo",), quiet=ch.quiet_brands(self.env)):
            with self._qlock:
                busy = cid in self._queued or cid in self._waiting or cid in self._answering
            if busy:
                continue
            self._ready(cid, [{"channel": "tg", "wake": True, "mid": f"wake:{cid}:{int(time.time())}", "at": now(),
                               "message": {}}])
            woken += 1
        return woken

    # ------------------------------------------------------------------ the evening question (amoCRM)
    def _evening_forever(self) -> None:
        """Once a day at SELLER_EVENING (the company's clock), or as soon as the runtime runs after it: desk.evening."""
        from agentco.runtime.clock import company_now
        done = None
        while not self._stop.wait(EVENING_LOOK):
            at, moment = ch.evening_at(self.env), company_now()
            if at is None or moment.hour * 60 + moment.minute < at or done == moment.date():
                continue
            done = moment.date()
            try:
                closed, asked = self.evening(moment)
                logger.info("seller: evening: %d lead(s) closed as not sold, %d customer(s) asked again", closed, asked)
            except Exception as exc:  # noqa: BLE001 — tomorrow's evening tries again
                logger.warning("seller: evening: %s", repr(exc)[:200])

    def evening(self, moment: datetime) -> "tuple":
        """The evening rule (the owner, 2026-11-14), amoCRM chats only: the customers asked the evening question the
        evening before who have not written since get their lead closed as not sold; then each customer who wrote
        today and went silent after the seller's answer gets one short question, written by the seller from the
        conversation (or none, when nothing is worth asking). (closed, asked)."""
        if not self.seller_ready() or self.ai_off("amo"):
            return 0, 0
        quiet, at = ch.quiet_brands(self.env), now()
        closed = 0
        for cid in self.db(SellerCustomer, "to_close", at - timedelta(hours=EVENING_SILENT_HOURS), at, quiet=quiet):
            c = self.customer(cid) or {}
            lead = str(c.get("lead") or self._amo_lead.get(cid, ""))
            try:
                done = ch.amo_close_lead(self.env, lead)
            except SendError as exc:
                logger.warning("seller: the lead %s of customer %s not closed: %s", lead or "?", cid, exc.code)
                continue
            self.db(SellerCustomer, "closed", cid, at)
            closed += done == "closed"
            logger.info("seller: customer %s silent since the evening question: lead %s %s", cid, lead or "-", done)
        day = moment.replace(hour=0, minute=0, second=0, microsecond=0)
        if day.tzinfo is None:                     # the company's midnight, never read as UTC's (company_now is local)
            from agentco.runtime import clock
            zone = clock.company_tz()
            day = day.replace(tzinfo=zone) if zone else day.astimezone()
        asked = 0
        for cid in self.db(SellerCustomer, "to_nudge", day, at, quiet=quiet):
            with self._qlock:
                busy = cid in self._queued or cid in self._waiting or cid in self._answering
            c = self.customer(cid)
            if busy or not c or self.own_account(c):
                continue
            asked += self.nudge(c)
        return closed, asked

    def nudge(self, c: Dict[str, Any]) -> bool:
        """One evening question to a customer who went silent (desk.evening): written by the seller from the
        conversation, sent as its answer is; True when it went out (then the customer counts as asked)."""
        cid = int(c["id"])
        from agentco.runtime.conversations import SenderRef
        brand = self.brand_of(c)
        via = str(c.get("source") or "")[4:] if str(c.get("source") or "").startswith("amo:") else ""
        where = ("a customer writing to the company's seller on a chat in amoCRM" + (f" ({via})" if via else "")
                 + (f" (brand: {brand})" if brand else "") + "; the seller's evening question")
        sender = SenderRef("api", f"seller:{c['channel']}:{c.get('brand') or '-'}:{c['ref']}"[:200],
                           display_name(c)[:200], (c.get("username") or None) and str(c["username"])[:64])
        try:
            with serving({**{k: c.get(k) for k in ("id", "channel", "ref", "name", "username", "source")},
                          "brand": brand}):
                turn = self.api.ask(self.fid, EVENING_NOTE, anonymous=True, agent=self.agent, where=where,
                                    display=display_name(c)[:200], chat=self.chat(c), sender=sender,
                                    message_id=f"evening:{cid}:{int(time.time())}", memory=self.memory())
            text = plain(turn.text)
        except Exception as exc:  # noqa: BLE001 — no question tonight for this customer
            logger.warning("seller: no evening question for %s: %s", cid, type(exc).__name__)
            return False
        finally:
            try:
                self.engine.take_media()
            except Exception:
                pass
            ref = self.api.take_answer()
        if not text or text.strip().strip(".").upper() == "NONE" or text.strip().upper().startswith("NONE"):
            self.api.undelivered(ref, "nothing to ask")
            return False
        fresh = self.customer(cid)
        if self.paused(fresh) or self.channel_off(fresh):
            self.api.undelivered(ref, "held")
            return False
        sent = False
        for part in parts(text):
            self.said(part)
            if not self.reply(fresh, part, ref=ref):
                break
            sent = True
        if sent:
            self.db(SellerCustomer, "nudged", cid, now())
            logger.info("seller: customer %s asked the evening question", cid)
        return sent

    def _upkeep(self) -> None:
        while not self._stop.wait(6 * 3600):
            try:
                self.db(SellerSeen, "drop_before", now() - timedelta(days=7))
            except Exception as exc:
                logger.warning("seller: upkeep: %s", repr(exc)[:200])

    # ------------------------------------------------------------------ Telegram
    def _setup_bot(self, token: str) -> None:
        """Only /start, /new and /help in the bot's menu, in private chats."""
        menus = {"": [("start", "Start"), ("new", "New conversation"), ("help", "Help")],
                 "uz": [("start", "Boshlash"), ("new", "Yangi suhbat"), ("help", "Yordam")],
                 "ru": [("start", "Начать"), ("new", "Новый разговор"), ("help", "Помощь")]}
        try:
            for lang, items in menus.items():
                ch.tg_call(token, "setMyCommands", commands=[{"command": c, "description": d} for c, d in items],
                           scope={"type": "all_private_chats"}, **({"language_code": lang} if lang else {}))
        except SendError as exc:
            logger.warning("seller: the bot's menu: %s", exc.code)

    def _poll_forever(self) -> None:
        token, delay = ch.bot_token(self.env), 1.0
        try:
            me = ch.tg_call(token, "getMe")
            logger.info("seller: @%s polling (live: %s)", me.get("username", "?"), self.live())
        except SendError as exc:
            logger.error("seller: the seller's bot: %s %s", exc.code, exc.detail)
        self._setup_bot(token)
        hooked = False                                              # the bot is read by another program (its webhook)
        while not self._stop.is_set():
            try:
                offset = self.db(SellerChannel, "offset", "tg")
                updates = ch.tg_call(token, "getUpdates", http_timeout=POLL_WAIT + 20, offset=offset,
                                     timeout=POLL_WAIT, allowed_updates=["message"])
                if hooked:
                    hooked = False
                    logger.info("seller: the bot's webhook is gone: polling it again")
                for update in updates or []:
                    try:
                        self.telegram(update.get("message") or {})
                    except Exception as exc:
                        if database_error(exc):                    # not kept: the offset stays, Telegram sends it again
                            raise
                        logger.error("seller: bad update %s: %s", update.get("update_id"), repr(exc)[:300])
                    self.db(SellerChannel, "set_offset", "tg", int(update["update_id"]) + 1)
                delay = 1.0
            except Exception as exc:                               # 409: another program polls this bot
                if ch.webhook_active(exc):                         # connected elsewhere, e.g. as amoCRM's Telegram source:
                    if not hooked:                                 # never take it back (that would cut that program off)
                        hooked = True
                        logger.warning("seller: the seller's bot has a webhook (another program reads it, e.g. amoCRM's "
                                       "Telegram source): not polled; its customers come through that program; looked at "
                                       "again every %d min", int(HOOKED_RECHECK // 60))
                    self._stop.wait(HOOKED_RECHECK)
                    continue
                code = getattr(exc, "code", type(exc).__name__)
                logger.warning("seller: polling: %s %s, again in %.0fs", code, getattr(exc, "detail", "")[:120], delay)
                self._stop.wait(delay)
                delay = min(delay * 2, 60.0)

    def telegram(self, message: Mapping[str, Any], channel: str = "tg") -> None:
        """A customer's private message to the seller's bot ("tg"), or to the company's own Telegram account ("tga":
        services/telegram-account sends it in the Bot API's shape, its files named "<chat>:<message id>")."""
        chat, sender = message.get("chat") or {}, message.get("from") or {}
        if chat.get("type") != "private" or sender.get("is_bot") or not chat.get("id"):
            return
        chat_id = str(chat["id"])
        name = " ".join(x for x in (sender.get("first_name"), sender.get("last_name")) if x)
        c = self.db(SellerCustomer, "touch", channel, chat_id, now(), name=name, username=sender.get("username") or "")
        cid = c["id"]
        at = datetime.fromtimestamp(int(message.get("date") or time.time()), timezone.utc)
        mid = f"{channel}:{chat_id}:{message.get('message_id', '')}"
        item = {"channel": channel, "message": dict(message), "mid": mid, "at": at}
        if not self.journal(cid, item):
            return                                                  # delivered before: answered once
        text = (message.get("text") or "").strip()
        command = COMMAND.match(text)
        if command:
            self.log(cid, "in", "customer", text, at, kind="command", mid=mid)
            if command.group(1) == "start":
                self.db(SellerCustomer, "set_source_once", cid, tg_source(command.group(2) or ""))
            if command.group(1) == "new":
                self.new_conversation(c)
            if self.may_answer(c):
                said = {"start": "seller_greeting", "new": "seller_new"}.get(command.group(1), "seller_help")
                self.reply(c, self.say(said, cid))
            self._journal("finish", [mid], "done")
            return
        if (message.get("contact") or {}).get("phone_number") or PHONE_TYPED.search(text or message.get("caption") or ""):
            self._gave_phone.add(chat_id)
        self.queue(c, item)

    def tg_line(self, cid: int, message: Mapping[str, Any], channel: str = "tg") -> str:
        """The text the seller sees: the message's text plus notes for what it cannot see; a voice message heard."""
        parts = []
        heard = ""
        sound = message.get("voice") or message.get("audio") or message.get("video_note")
        if sound and sound.get("file_id"):
            heard = self.hear(cid, lambda path: self._tg_download(sound["file_id"], path, channel), sound.get("duration"))
        seen = ""
        if message.get("photo"):
            ref = str((message["photo"][-1] or {}).get("file_id") or "")
            self.remember_picture(cid, channel, ref)
            seen = self.seen(cid, channel, ref)
        for key, note in TG_NOTES:
            if message.get(key):
                if key == "photo" and seen:
                    parts.append(f"[rasm: «{seen}»]")
                    continue
                parts.append(f"[ovozli xabar: «{heard}»]" if heard and message.get(key) is sound else note)
        contact = message.get("contact") or {}
        if contact.get("phone_number"):
            phone = str(contact["phone_number"])
            parts.append(f"[telefon: {phone if phone.startswith('+') else '+' + phone}]")
        if message.get("location"):
            parts.append("[joylashuv yubordi]")
        text = message.get("text") or message.get("caption") or ""
        if text:
            parts.append(text)
        return " ".join(parts).strip()

    def _tg_download(self, file_id: str, path: str, channel: str = "tg") -> None:
        body, _ = (ch.tga_file if channel == "tga" else ch.tg_file)(self.env, file_id)
        with open(path, "wb") as f:
            f.write(body)

    # ------------------------------------------------------------------ the company's Telegram account ("tga")
    def account(self, body: Mapping[str, Any]) -> int:
        """What services/telegram-account hands over (webhook.telegram_account, its secret checked there): a
        customer's private message in the Bot API's shape ({"message": …}), or a message someone wrote from the account
        by hand ({"outgoing": {"chat", "message_id", "text"}}). 200 once kept; 400 for what is not one of these; a
        database error is raised (503: the bridge sends it again)."""
        message, outgoing = body.get("message"), body.get("outgoing")
        if isinstance(message, Mapping) and isinstance(message.get("chat"), Mapping):
            self.telegram(message, "tga")
            return 200
        if isinstance(outgoing, Mapping) and str(outgoing.get("chat") or "").lstrip("-").isdigit():
            media = outgoing.get("media")
            self.account_echo(str(outgoing["chat"]), str(outgoing.get("message_id") or ""),
                              str(outgoing.get("text") or "")[:4000], media if isinstance(media, Mapping) else None)
            return 200
        return 400

    def account_echo(self, chat: str, message_id: str, text: str, media: Optional[Mapping[str, Any]] = None) -> None:
        """A message someone wrote from the company's account by hand (the owner's phone): never one the desk sent.
        The seller is then silent for that customer for SELLER_PAUSE_MINUTES and later sees what staff wrote. A voice
        message, picture, sticker or file sent so is kept with its file (the page plays or shows it; 2026-11-21)."""
        mid = f"tga:{chat}:{message_id}"
        if self.db(SellerSeen, "has", f"sent:{mid}") or self.db(SellerMessage, "ours", mid):
            return
        c = self.db(SellerCustomer, "touch", "tga", chat, now())
        until = now() + timedelta(minutes=ch.number(self.env, "SELLER_PAUSE_MINUTES"))
        self.db(SellerCustomer, "pause", c["id"], max(until, c.get("paused_until") or until), c.get("taken_by"), now())
        files = tg_media(dict(media)) if media else None
        note = STAFF_NOTES.get(files[0]["kind"], "[ilova]") if files else ""
        line = " ".join(x for x in (note, text) if x) or "[ilova]"
        self.db(SellerCustomer, "add_missed", c["id"], f"Shop staff: {line}")
        self.log(c["id"], "out", "staff_app", line, mid=mid, media=files)

    # ------------------------------------------------------------------ Instagram (the webhook)
    def instagram(self, body: bytes, signature: str) -> int:
        """One webhook delivery from Meta; the HTTP status to answer."""
        if not ch.verify_signature(self.env, body, signature):
            return 403
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            return 400
        if payload.get("object") != "instagram":
            return 200
        for entry in payload.get("entry") or []:
            account = ch.ig_account_for(self.env, str(entry.get("id") or ""))
            if not account:
                logger.warning("seller: a webhook for an Instagram account not in META_BRANDS / META_IG_USER_ID")
                continue
            for event in entry.get("messaging") or []:
                try:
                    self.ig_event(account, event)
                except Exception as exc:
                    if database_error(exc):                        # not kept: Meta sends the delivery again
                        logger.error("seller: an Instagram message not kept, Meta will send it again: %s",
                                     type(exc).__name__)
                        return 500
                    logger.error("seller: bad Instagram event: %s", repr(exc)[:300])
            for change in entry.get("changes") or []:
                try:
                    if change.get("field") == "comments":
                        self.ig_comment(account, change.get("value") or {})
                except Exception as exc:
                    logger.error("seller: bad Instagram comment: %s", repr(exc)[:300])
        return 200

    def ig_event(self, account: Dict[str, str], event: Mapping[str, Any]) -> None:
        message = event.get("message") or {}
        sender = str((event.get("sender") or {}).get("id") or "")
        me = account["ig_user_id"]
        if not message.get("mid"):
            if event.get("referral") and sender and sender != me:     # opened the chat from an ad or a link
                c = self.db(SellerCustomer, "touch", "ig", sender, now(), brand=account["brand"])
                self.db(SellerCustomer, "set_source_once", c["id"], ig_source({}, event))
            return
        mid = str(message["mid"])
        if message.get("is_deleted"):
            return
        if message.get("is_echo"):
            if not self.db(SellerSeen, "first_time", f"ig:{mid}", now()):
                return
            customer = str((event.get("recipient") or {}).get("id") or "")
            timer = threading.Timer(ECHO_CHECK, self.ig_echo, (account, customer, mid, message.get("text") or ""))
            timer.daemon = True
            timer.start()
            return
        if not sender or sender == me:
            return
        c = self.db(SellerCustomer, "touch", "ig", sender, now(), brand=account["brand"])
        self.db(SellerCustomer, "set_source_once", c["id"], ig_source(message, event))
        at = datetime.fromtimestamp(int(event.get("timestamp") or time.time() * 1000) / 1000, timezone.utc)
        item = {"channel": "ig", "message": dict(message), "mid": mid, "at": at}
        if not self.journal(c["id"], item):                         # delivered before: answered once
            return
        if str(message.get("text") or "").strip().lower() == "/new":   # a new conversation, as on Telegram
            self.log(c["id"], "in", "customer", "/new", at, kind="command", mid=mid)
            self.new_conversation(c)
            if not self.silent(c):
                self.reply(c, self.say("seller_new", c["id"]))
            self._journal("finish", [self.key(item)], "done")
            return
        self.queue(c, item)

    def ig_echo(self, account: Dict[str, str], customer: str, mid: str, text: str) -> None:
        """A message the brand's account sent: ours, or typed by staff in the Instagram app (then the seller is silent
        for that customer for SELLER_PAUSE_MINUTES and later sees what staff wrote)."""
        try:
            if not customer or self.db(SellerSeen, "has", f"sent:{mid}") or self.db(SellerMessage, "ours", mid):
                return
            c = self.db(SellerCustomer, "touch", "ig", customer, now(), brand=account["brand"])
            if self.db(SellerMessage, "sent_like", c["id"], text, now() - timedelta(seconds=ECHO_WORDS)):
                return                                              # our own words: Meta's echo has another id
            until = now() + timedelta(minutes=ch.number(self.env, "SELLER_PAUSE_MINUTES"))
            self.db(SellerCustomer, "pause", c["id"], max(until, c.get("paused_until") or until), c.get("taken_by"),
                    now())
            if text:
                self.db(SellerCustomer, "add_missed", c["id"], f"Shop staff: {text}")
            self.log(c["id"], "out", "staff_app", text or "[ilova]", mid=mid)
        except Exception as exc:
            logger.error("seller: echo check: %s", repr(exc)[:300])

    def ig_comment(self, account: Dict[str, str], value: Mapping[str, Any]) -> None:
        """A comment under a brand's post: kept (the pages show it), not answered by the seller."""
        sender = str((value.get("from") or {}).get("id") or "")
        if not value.get("id") or value.get("parent_id") or not sender or sender == account["ig_user_id"]:
            return
        if not self.db(SellerSeen, "first_time", f"comment:{value['id']}", now()):
            return
        media = value.get("media") or {}
        c = self.db(SellerCustomer, "touch", "ig", sender, now(), brand=account["brand"],
                    username=str((value.get("from") or {}).get("username") or ""))
        self.db(SellerCustomer, "set_source_once", c["id"], f"post:{media.get('id', '')}")
        self.log(c["id"], "in", "customer", str(value.get("text") or ""), kind="comment", mid=f"comment:{value['id']}",
                 media=[{"kind": "comment", "media_id": str(media.get("id") or ""),
                         "media_type": str(media.get("media_product_type") or "")}])

    def ig_line(self, cid: int, c: Mapping[str, Any], message: Mapping[str, Any]) -> str:
        parts = []
        if (message.get("reply_to") or {}).get("story"):
            parts.append("[hikoyangizga javob]")
        heard_once = False
        for att in message.get("attachments") or []:
            kind = att.get("type", "")
            url = (att.get("payload") or {}).get("url", "")
            if kind == "audio" and url and not heard_once:
                heard_once = True
                heard = self.hear(cid, lambda path: self._ig_download(url, path), None)
                parts.append(f"[ovozli xabar: «{heard}»]" if heard else IG_NOTES["audio"])
            else:
                if kind == "image" and url:
                    self.remember_picture(cid, "ig", url)
                    seen = self.seen(cid, "ig", url)
                    if seen:
                        parts.append(f"[rasm: «{seen}»]")
                        continue
                parts.append(shared_note(kind, att.get("payload") or {}))
        if message.get("text"):
            parts.append(str(message["text"]))
        return " ".join(parts).strip()

    @staticmethod
    def _ig_download(url: str, path: str) -> None:
        body, _ = ch.ig_file(url)
        with open(path, "wb") as f:
            f.write(body)

    # ------------------------------------------------------------------ amoCRM (its webhook; the answer via a lead field)
    def amocrm(self, form: Mapping[str, str], key: str) -> int:
        """One account webhook from amoCRM (docs/seller-desk.md → amoCRM): incoming chat messages; the HTTP status to
        answer. Read only when the address carried the company's key and the account is this one; each line kept in
        the journal before the 200, answered later through the lead's answer field and its Salesbot."""
        if not ch.amo_hook_ok(self.env, key):
            logger.warning("seller: an amoCRM webhook without the right key: refused")
            return 403
        sub, messages = ch.amo_messages(form)
        host = ch.amo_host(self.env)
        if sub and host and host.split(".")[0] != sub:
            logger.warning("seller: a webhook of another amoCRM account: refused")
            return 403
        for m in messages:
            try:
                self._amo_line(m)
            except Exception as exc:
                if database_error(exc):                             # not kept: amoCRM sends it again
                    logger.error("seller: an amoCRM message not kept: %s", type(exc).__name__)
                    return 500
                logger.error("seller: bad amoCRM message: %s", repr(exc)[:300])
        return 200

    def _amo_line(self, m: Mapping[str, str]) -> None:
        contact, lead = ch.amo_id(m.get("contact_id")), ch.amo_id(m.get("lead_id"))
        ref = str(contact) if contact else f"lead:{lead}" if lead else ""
        if not ref or not m.get("id"):
            logger.warning("seller: an amoCRM message names no contact or lead: kept out")
            return
        origin = re.sub(r"[^\w.-]", "", str(m.get("origin") or ""))[:40]
        c = self.db(SellerCustomer, "touch", "amo", ref, now(), name=str(m.get("name") or "")[:200])
        self.db(SellerCustomer, "set_source_once", c["id"], f"amo:{origin}" if origin else "amo")
        text = str(m.get("text") or "").strip()[:4000]
        item = {"channel": "amo", "message": {"text": text, "lead": str(lead or ""), "origin": origin,
                                              "talk": str(m.get("talk_id") or "")[:30],
                                              "kind": str(m.get("kind") or ""), "link": str(m.get("link") or "")},
                "mid": f"amo:{m['id']}"[:200], "at": now()}
        if not self.journal(c["id"], item):
            return                                                  # delivered before: answered once
        if lead:
            self._amo_lead[int(c["id"])] = str(lead)
        if text.lower() == "/new":                                 # a new conversation, as on Telegram and Direct
            self.log(c["id"], "in", "customer", "/new", item["at"], kind="command", mid=item["mid"])
            self.new_conversation(c)
            if not self.silent(c):
                self.reply(c, self.say("seller_new", int(c["id"])))
            self._journal("finish", [self.key(item)], "done")
            return
        self.queue(c, item)

    def amo_line(self, cid: int, message: Mapping[str, Any], at: Any = None) -> str:
        """The text the seller sees for an amoCRM chat line: its text, a voice message heard (the company's speech
        system; the answer is written, never spoken), a note for what it cannot see (a picture, a file), and the ad's
        own post for the share a chat opened from an ad starts with (ad_share)."""
        text = str(message.get("text") or "").strip()
        kind, link = str(message.get("kind") or ""), str(message.get("link") or "")
        if text and RESTRICTED.fullmatch(text):
            return self.ad_share(cid, message, at) or text
        if not kind or kind == "text":
            return text
        note = AMO_NOTES.get(kind, "[fayl]")
        if kind == "picture" and link:
            self.remember_picture(cid, "amo", link)
            seen = self.seen(cid, "amo", link)
            note = f"[rasm: «{seen}»]" if seen else note
        if kind in ("voice", "audio") and link:
            heard = self.hear(cid, lambda path: ch.amo_download(self.env, link, path), None)
            note = f"[ovozli xabar: «{heard}»]" if heard else note
        return f"{text}\n{note}" if text else note

    def lead_ad(self, lead: str) -> str:
        """The ad an amoCRM lead came from ("ad:<id>", or ""; channels.amo_lead_ad): an ad found is kept for the
        process, none is read again next time (amoCRM's Meta integration may write it a moment after the lead)."""
        if lead not in self._lead_ad:
            found = ch.amo_lead_ad(self.env, lead)
            if not found:
                return ""
            self._lead_ad[lead] = found
        return self._lead_ad[lead]

    def ad_share(self, cid: int, message: Mapping[str, Any], at: Any = None) -> str:
        """What amoCRM shows only as «…API restrictions» (a post or reel shared in Direct), when this chat's lead came
        from an ad and the line came as the lead was made (within AD_CARD_SECONDS): Instagram puts the ad's own post
        at the top of a chat opened from it, so that is the post (the owner, 2026-11-17: «qaysi reklamadan kelganini
        bilamizku ana o'shandan ham ko'rib ketsak»). The ad's post as the seller reads a shared reel: its caption (our
        kept post, else the ad's own text), its link, the ad and its campaign. "" when it is not that (a chat not from
        an ad, a share later on): the line stays as amoCRM wrote it, and the seller asks which product."""
        lead = str(message.get("lead") or "")
        if not lead.isdigit():
            return ""
        try:
            source = self.lead_ad(lead)
            ad = source[3:].split(" · ")[0].strip() if source.startswith("ad:") else ""
            if not re.fullmatch(r"\d{1,30}", ad):
                return ""
            made = ch.amo_lead_created(self.env, lead)
            when = at if isinstance(at, datetime) else now()
            if not made or abs(when.timestamp() - made) > AD_CARD_SECONDS:
                return ""
            return self.ad_post_note(cid, ad)
        except Exception as exc:  # noqa: BLE001 — the line stays as it came; the seller asks
            logger.warning("seller: the ad post of amoCRM customer %s not read: %s", cid, type(exc).__name__)
            return ""

    def ad_post_note(self, cid: int, ad: str) -> str:
        """The ad's post for the seller: «[reklamadagi post ulashildi: matni: «…»; <link>; media id: <id>; reklama
        #<id>: <name> · <campaign>]», from the ads connector's ad_links (the brand's ad account; never a demo answer)
        and our kept posts (marketing_posts) for its caption, else the ad's own words. The media id is what
        video:watch_video opens an ad-only post by (it is in no list of the account's posts)."""
        from agentco.apps.marketing.models import MarketingPost
        c = self.customer(cid) or {}
        brand = self.brand_of(c)
        info: Dict[str, Any] = {}
        tool = self.engine._impl("ads").get("ad_links")
        if tool is not None:
            try:
                got = tool(ad_ids=[ad], **({"brand": brand} if brand else {}))
            except Exception as exc:  # noqa: BLE001
                got = {"error": type(exc).__name__}
            if isinstance(got, dict) and not got.get("demo") and not got.get("error"):
                info = (got.get("ads") or {}).get(ad) or {}
        link = str(info.get("link") or "")
        link = link if link.startswith("https://") else ""
        media = str(info.get("media") or "")
        media = media if re.fullmatch(r"\d{6,30}", media) else ""
        found = POST_LINK.search(link)
        post = self.db(MarketingPost, "find", found.group(1) if found else "", media) if (found or media) else None
        caption = " ".join(str((post or {}).get("caption") or info.get("text") or "").split())[:500]
        named = " · ".join(" ".join(str(info.get(k) or "").split())[:120] for k in ("name", "campaign") if info.get(k))
        parts = ([f"matni: «{caption}»"] if caption else []) + ([link[:300]] if link else []) + \
            ([f"media id: {media}"] if media else []) + [f"reklama #{ad}" + (f": {named}" if named else "")]
        return f"[reklamadagi post ulashildi: {'; '.join(parts)}]"

    def is_comment(self, message: Mapping[str, Any]) -> bool:
        """An amoCRM line that is a comment under a brand's post or ad, not a Direct message: its own chat's source is
        the account's comments (channels.amo_comments). The seller answers Direct only (the owner, 2026-11-13: «Faqat
        direct habarlarga javob bersin»). False when amoCRM cannot be read."""
        lead, talk = str(message.get("lead") or ""), str(message.get("talk") or "")
        if not (lead.isdigit() or talk.isdigit()) or not ch.brand_rules(self.env):
            return False                                            # comments come from the brands' Instagram
        try:                                                        # the line's own chat says where it was written
            key = talk if talk.isdigit() else lead                  # (a lead's source may be another chat's or none)
            source = self._lead_source.get(key) or ch.amo_source(self.env, talk, lead)
            if source:
                self._lead_source[key] = source
            return bool(source) and ch.amo_comments(self.env, source)
        except Exception as exc:  # noqa: BLE001 — taken for Direct then
            logger.warning("seller: whether an amoCRM line is a comment not read: %s", type(exc).__name__)
            return False

    # ------------------------------------------------------------------ pictures
    def remember_picture(self, cid: int, channel: str, ref: str) -> None:
        """A picture the customer sent, kept (its channel's link or file id, never the picture) for the seller to look
        at when it answers (look_at_picture); the latest PICTURES_KEPT, for the runtime's life."""
        if not ref:
            return
        with self._plock:
            kept = self._pictures.setdefault(cid, [])
            kept.append((channel, ref))
            del kept[:-PICTURES_KEPT]

    def pictures(self, cid: int, last: int = 1) -> List[Dict[str, str]]:
        """The customer's `last` latest pictures as the model is shown a tool's (label, media_type, base64 data), newest
        last; one that cannot be fetched or is not a picture is left out. Read when asked, never kept."""
        with self._plock:
            refs = list(self._pictures.get(cid, []))[-max(1, min(int(last or 1), PICTURES_KEPT)):]
        out = []
        for n, (channel, ref) in enumerate(refs, 1):
            try:
                data = self._picture_bytes(channel, ref)
            except Exception as exc:  # noqa: BLE001 — the seller asks about it instead
                logger.warning("seller: a picture of %s not read: %s", cid, type(exc).__name__)
                continue
            kind = picture_type(data)
            if kind and len(data) <= PICTURE_BYTES:
                out.append({"label": f"the customer's picture {n} of {len(refs)}", "media_type": kind,
                            "data": base64.b64encode(data).decode()})
        return out

    def seen(self, cid: int, channel: str, ref: str) -> str:
        """A customer's picture in words, for their line (`[rasm: «…»]`: the seller reads it, the page folds it under
        Details): fetched from its channel, checked to be a picture, described (channels.see_picture); "" without the
        company's OpenRouter key, for anything not a picture, or when it fails (the line keeps `[rasm]`)."""
        if not ref or not str(self.env.get("OPENROUTER_API_KEY") or "").strip():
            return ""
        from agentco.runtime.media import sniff
        try:
            data = self._picture_bytes(channel, ref)
        except Exception as exc:  # noqa: BLE001 — the line keeps [rasm]; the seller can look at it later
            logger.warning("seller: a picture of %s not read: %s", cid, type(exc).__name__)
            return ""
        kind = sniff(data[:16]) if data and len(data) <= PICTURE_BYTES else None
        if kind is None or kind[0] != "photo":
            return ""
        mime = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(kind[1], "image/jpeg")
        said = ch.see_picture(self.env, data, mime)
        logger.info("seller: picture of %s %s", cid, "seen" if said else "not seen")
        return said

    def _picture_bytes(self, channel: str, ref: str) -> bytes:
        if channel == "tg":
            return ch.tg_file(self.env, ref)[0]
        if channel == "tga":
            return ch.tga_file(self.env, ref)[0]
        if channel == "ig":
            return ch.ig_file(ref)[0]
        fd, path = tempfile.mkstemp(prefix="agentco-seller-picture-")
        os.close(fd)
        try:
            ch.amo_download(self.env, ref, path, limit=PICTURE_BYTES + 1)
            with open(path, "rb") as f:
                return f.read()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _amo_reply(self, c: Mapping[str, Any], text: str, ref: Any, kind: str) -> bool:
        """The seller's answer in an amoCRM chat: into the contact's answer field, then the Salesbot run on the contact sends
        it (the lead is left as it is)."""
        cid = int(c["id"])
        if not self.live():                                   # test mode: kept, not sent
            self.log(cid, "out", "bot", text, error="test_mode")
            return False
        contact, since = str(c["ref"]) if str(c["ref"]).isdigit() else "", int(time.time()) - 2
        try:
            ch.amo_send(self.env, contact, text)
        except SendError as exc:
            reason = exc.code + (f": {exc.detail}" if exc.detail else "")
            self.log(cid, "out", "bot", text, error=reason)
            self.api.undelivered(ref, reason)
            return False
        self._stop.wait(ch.number(self.env, "AMOCRM_BOT_GAP"))   # the bot reads the field before the next answer
        lead = self._amo_lead.get(cid, "")
        sent = ch.amo_sent_since(self.env, contact, since, lead)
        if sent is False:                                           # amoCRM may show it a moment late
            self._stop.wait(ch.number(self.env, "AMOCRM_SENT_WAIT"))
            sent = ch.amo_sent_since(self.env, contact, since, lead)
        if sent is False:                                           # written, the bot run, nothing in the chat
            reason = "amo_refused: Salesbot xabarni chatga yubormadi (amoCRM'da yuborilgan xabar yo'q)"
            self.log(cid, "out", "bot", text, error=reason)
            self.api.undelivered(ref, reason)
            logger.warning("seller: amoCRM's Salesbot sent nothing to customer %s's chat", cid)
            return False
        self.log(cid, "out", "bot", text, kind=kind)
        return True

    # ------------------------------------------------------------------ voice
    def hear(self, cid: int, fetch: Any, seconds: Optional[float]) -> str:
        """A voice message's words (CompanyAPI.hear, the company's speech connector), or "" when voice is off for the
        seller, too long, or not heard."""
        try:
            self.api.voice_ready(self.fid, self.agent, seconds)
        except Exception:
            return ""
        fd, path = tempfile.mkstemp(prefix="agentco-seller-voice-", suffix=".ogg")
        os.close(fd)
        try:
            fetch(path)
            return " ".join(str(self.api.hear(self.fid, path, self.agent, seconds) or "").split())[:2000]
        except Exception as exc:
            logger.info("seller: voice of %s not heard: %s", cid, type(exc).__name__)
            return ""
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    # ------------------------------------------------------------------ the journal
    @staticmethod
    def key(item: Mapping[str, Any]) -> str:
        mid = str(item["mid"])
        return (f"ig:{mid}" if item["channel"] == "ig" else mid)[:300]       # tg:… and amo:… carry their channel

    def journal(self, cid: int, item: Mapping[str, Any]) -> bool:
        """Keep a customer's line before anything is confirmed: True when it is new, False when it was delivered
        before. A database error is raised: the caller then does not confirm it, and it comes again."""
        payload = {"cid": int(cid), "channel": item["channel"], "message": kept(item["message"]), "mid": str(item["mid"]),
                   "at": item["at"].isoformat()}
        return bool(self.inbox.journal(self.front, [(self.key(item), payload)]))

    def _journal(self, step: str, keys: List[str], *args: Any) -> None:
        """Start or finish journal entries; a failure here never stops an answer (it is only noted)."""
        for k in keys:
            try:
                if step == "start":
                    self.inbox.start(self.front, k)
                else:
                    self.inbox.finish(self.front, k, *args)
            except Exception as exc:  # noqa: BLE001
                logger.warning("seller: journal %s failed: %s", step, type(exc).__name__)

    def recover(self) -> int:
        """After a restart: lines journaled but never started are answered now. Lines that were being answered when
        the runtime stopped are not answered again — its tools may already have saved an order —: they are kept on
        the page and the customer is told a manager will answer (unless staff has them or the AI is off)."""
        todo: Dict[int, List[Dict[str, Any]]] = {}
        cut: Dict[int, List[Dict[str, Any]]] = {}
        for row in self.inbox.unfinished(self.front):
            p = row.get("payload") or {}
            try:
                cid = int(p["cid"])
                at = datetime.fromisoformat(str(p["at"]))
                item = {"channel": p["channel"], "message": p.get("message") or {}, "mid": p["mid"], "at": at}
            except (KeyError, TypeError, ValueError):
                self._journal("finish", [row["key"]], "failed", "unreadable journal entry")
                continue
            if row["status"] == "processing":
                self._journal("finish", [row["key"]], "interrupted", "the runtime stopped while answering")
                cut.setdefault(cid, []).append(item)
            elif item["channel"] in ("tg", "tga") and COMMAND.match(str(item["message"].get("text") or "").strip()):
                self._journal("finish", [row["key"]], "done")       # a /start or /help: nothing to answer late
            else:
                todo.setdefault(cid, []).append(item)
        for cid, items in cut.items():
            self._pool.submit(self._cut_off, cid, items)
        for cid, items in todo.items():
            self._ready(cid, items)
        return sum(len(items) for items in todo.values())

    def _cut_off(self, cid: int, items: List[Dict[str, Any]]) -> None:
        try:
            c = self.customer(cid)
            for item in items:                                      # kept on the page (a line logged before is skipped)
                message = item["message"]
                if item["channel"] == "amo" and message.get("lead"):
                    self._amo_lead[cid] = str(message["lead"])
                if item["channel"] == "amo" and message.get("talk"):
                    self._amo_talk[cid] = str(message["talk"])
                line = (" ".join(n for k, n in TG_NOTES if message.get(k)) + " " + str(message.get("text") or message.get("caption") or "")
                        if item["channel"] in ("tg", "tga") else
                        " ".join(IG_NOTES.get(a.get("type", ""), "[ilova]") for a in message.get("attachments") or [])
                        + " " + str(message.get("text") or "")).strip()
                if line:
                    self.log(cid, "in", "customer", line, item["at"], mid=item["mid"])
            last = (self.db(SellerMessage, "page", cid, 1).get("rows") or [{}])[-1]
            if c and c.get("channel") == "amo":
                self._amo_brand_of(cid)                             # a quiet brand's customer is not told either
            if c and last.get("direction") == "in" and not self.silent(c) and self.may_answer(c):
                self.reply(c, self.say("seller_fallback", cid))
        except Exception as exc:  # noqa: BLE001
            logger.error("seller: after the restart, customer %s: %s", cid, repr(exc)[:200])

    # ------------------------------------------------------------------ memory
    def chat(self, c: Mapping[str, Any]) -> Any:
        """The customer's conversation with the seller: one per customer, on the seller's front."""
        from agentco.runtime.conversations import ChatRef
        return ChatRef(self.fid, f"seller-{int(c['id'])}", "api", display_name(c)[:200])

    def memory(self) -> Dict[str, float]:
        """How much of a customer's conversation the seller sees (CompanyAPI.ask memory=): SELLER_MEMORY_*."""
        return {"tokens": ch.number(self.env, "SELLER_MEMORY_TOKENS"), "days": ch.number(self.env, "SELLER_MEMORY_DAYS"),
                "messages": ch.number(self.env, "SELLER_MEMORY_MESSAGES")}

    def new_conversation(self, c: Mapping[str, Any]) -> bool:
        """/new: the seller's memory of this customer starts now (the lines stay on the page and searchable); what
        staff wrote meanwhile goes with the old conversation."""
        try:
            self.db(SellerCustomer, "take_missed", int(c["id"]))
            return bool(self.api.new_conversation(self.chat(c), self.agent))
        except Exception as exc:  # noqa: BLE001 — the customer still gets an answer
            logger.warning("seller: /new for %s: %s", c.get("id"), type(exc).__name__)
            return False

    # ------------------------------------------------------------------ answering
    def queue(self, c: Mapping[str, Any], item: Dict[str, Any]) -> None:
        """Quick messages are answered together: the timer starts again with each one."""
        cid = int(c["id"])
        with self._qlock:
            self._queued.setdefault(cid, []).append(item)
            old = self._timers.pop(cid, None)
            if old:
                old.cancel()
            timer = threading.Timer(self.reply_delay(), self._fire, (cid,))
            timer.daemon = True
            self._timers[cid] = timer
            timer.start()

    def _fire(self, cid: int) -> None:
        with self._qlock:
            self._timers.pop(cid, None)
            ready = self._queued.pop(cid, [])
        if ready:
            self._ready(cid, ready)

    def _ready(self, cid: int, items: List[Dict[str, Any]]) -> None:
        """Lines ready to answer: to a free worker, or, while a worker answers this customer, to that worker next."""
        with self._qlock:
            self._waiting.setdefault(cid, []).extend(items)
            if cid in self._answering:
                return
            self._answering.add(cid)
            busy = len(self._answering) > self.workers
        if busy and time.monotonic() - self._busy_said > BUSY_NOTE:
            self._busy_said = time.monotonic()
            logger.warning("seller: all %d workers busy, %d customers waiting (SELLER_WORKERS)", self.workers,
                           len(self._answering) - self.workers)
        self._pool.submit(self._drain, cid)

    def _drain(self, cid: int) -> None:
        """One worker answers one customer until nothing of theirs waits (their lines in order); it never waits for
        another customer, so the other workers go on with the others."""
        while True:
            with self._qlock:
                batch = self._waiting.pop(cid, [])
                if not batch:
                    self._answering.discard(cid)
                    self._idle.notify_all()
                    return
            keys = [self.key(item) for item in batch]
            self._journal("start", keys)
            status, error = "done", None
            try:
                self._flush(cid, batch)
            except Exception as exc:  # noqa: BLE001
                status, error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
                logger.error("seller: answering %s failed: %s", cid, error)
            self._journal("finish", keys, status, error)

    def flush(self, cid: int) -> None:
        """Answer this customer's lines now, without the quick-messages wait, and return once they are answered: here,
        or by the worker already answering this customer (tests)."""
        with self._qlock:
            timer = self._timers.pop(cid, None)
            if timer:
                timer.cancel()
            self._waiting.setdefault(cid, []).extend(self._queued.pop(cid, []))
            if cid in self._answering:
                self._idle.wait_for(lambda: cid not in self._answering, timeout=600)
                return
            self._answering.add(cid)
        self._drain(cid)

    def _flush(self, cid: int, batch: List[Dict[str, Any]]) -> None:
        for item in batch:                                          # amoCRM: the lead its answer goes to
            if item.get("channel") == "amo" and (item.get("message") or {}).get("lead"):
                self._amo_lead[cid] = str(item["message"]["lead"])
                try:                                                # kept too: the evening closes it after a restart
                    self.db(SellerCustomer, "set_lead", cid, self._amo_lead[cid])
                except Exception as exc:  # noqa: BLE001 — never a reason not to answer
                    logger.warning("seller: the lead of customer %s not kept: %s", cid, type(exc).__name__)
            if item.get("channel") == "amo" and (item.get("message") or {}).get("talk"):
                self._amo_talk[cid] = str(item["message"]["talk"])
        if cid in self._amo_lead and cid not in self._amo_ad_seen:
            self._amo_ad(cid)
        if any(item.get("channel") == "amo" for item in batch):
            self._amo_brand_of(cid)                                 # its brand, before the seller may answer
        self._answer_batch(cid, batch)

    def _amo_ad(self, cid: int) -> None:
        """Once per amoCRM customer, off the webhook's two seconds: the ad they came from, as amoCRM's Meta integration
        wrote it on their lead, becomes their source (ad:<id>), so the pages count them with the ads' customers."""
        self._amo_ad_seen.add(cid)
        try:
            c = self.customer(cid)
            if c and (str(c.get("source") or "") in ("", "amo") or str(c.get("source") or "").startswith("amo:")):
                source = self.lead_ad(self._amo_lead[cid])
                if source:
                    self.db(SellerCustomer, "set_ad_source", cid, source)
        except Exception as exc:  # noqa: BLE001 — where they came from never holds up an answer
            logger.warning("seller: the ad of amoCRM customer %s not read: %s", cid, type(exc).__name__)

    def amo_task(self, cid: int, key: str, responsible: Any = 0, force: bool = False, **kw: Any) -> Dict[str, Any]:
        """A task in amoCRM for whoever answers this customer ("talk to this customer"), in the company's language, to
        `responsible` when it is someone's turn; ids in the log, never the text. Never fails the answer. Made when the
        company switched tasks on (AMOCRM_TASKS=on), or `force` (a hand-over: a person must take the customer)."""
        if not force and str(self.env.get("AMOCRM_TASKS") or "").strip().lower() not in ("on", "1", "true", "yes"):
            return {"made": False, "why": "off"}
        c = self.customer(cid) or {}
        lead, contact = self._amo_lead.get(cid, ""), str(c.get("ref") or "")
        lang = str((self.engine.org.get("company") or {}).get("language") or "uz")
        try:
            text = MESSAGES[key][lang if lang in MESSAGES[key] else "uz"].format(**kw)
            where = ch.amo_task(self.env, lead, contact if contact.isdigit() else "", text, responsible=responsible)
        except SendError as exc:
            logger.warning("seller: amoCRM task for lead %s not made: %s", lead or "?", exc.code)
            return {"made": False, "why": exc.code}
        except Exception as exc:  # noqa: BLE001
            logger.warning("seller: amoCRM task for lead %s not made: %s", lead or "?", type(exc).__name__)
            return {"made": False, "why": "failed"}
        logger.info("seller: amoCRM task made on the %s of lead %s", where, lead or "-")
        return {"made": True, "on": where}

    def amo_stage(self, cid: int, stage: str) -> Dict[str, Any]:
        """Move this amoCRM customer's lead forward to `stage` (docs/seller-desk.md → amoCRM stages): only the stages the
        company gave an id, only forward; ids in the log, never what anyone wrote. Never fails the answer."""
        lead = self._amo_lead.get(cid, "")
        try:
            done = ch.amo_move_lead(self.env, lead, stage)
        except SendError as exc:
            logger.warning("seller: amoCRM lead %s not moved to %s: %s", lead or "?", stage, exc.code)
            return {"moved": False, "why": exc.code}
        except Exception as exc:  # noqa: BLE001
            logger.warning("seller: amoCRM lead %s not moved to %s: %s", lead or "?", stage, type(exc).__name__)
            return {"moved": False, "why": "failed"}
        if done == "moved":
            logger.info("seller: amoCRM lead %s moved to %s", lead, stage)
        return {"moved": done == "moved", "why": done}

    def amo_contact(self, cid: int, phone: Any = "", name: Any = "") -> Dict[str, Any]:
        """The phone and the name this amoCRM customer gave, on their contact card (channels.amo_contact_fill); the
        contact's id in the log, never the phone or the name. Never fails the answer."""
        contact = str((self.customer(cid) or {}).get("ref") or "")
        if not contact.isdigit():
            return {"filled": False, "why": "amo_no_contact"}
        try:
            done = ch.amo_contact_fill(self.env, contact, phone, name)
        except SendError as exc:
            logger.warning("seller: amoCRM contact %s not filled in: %s", contact, exc.code)
            return {"filled": False, "why": exc.code}
        except Exception as exc:  # noqa: BLE001
            logger.warning("seller: amoCRM contact %s not filled in: %s", contact, type(exc).__name__)
            return {"filled": False, "why": "failed"}
        if done == "filled":
            logger.info("seller: amoCRM contact %s given the phone and name the customer left", contact)
        return {"filled": done == "filled", "why": done}

    def hand_over(self, cid: int, assignee: Any = None) -> None:
        """The seller is done with this amoCRM customer (its lead reached "need" and a person was given the task): staff
        have them from now on, as if taken on the page ("taken by" the person whose turn it was), for good until staff
        give them back. The answer the seller is writing still goes out (answer)."""
        name = ch.amo_user_name(self.env, assignee) if assignee else ""
        who = ("amoCRM: " + (name or f"#{assignee}")) if assignee else "amoCRM"
        self._handing.add(cid)
        self.db(SellerCustomer, "pause", cid, now() + timedelta(days=HANDED_OVER_DAYS), who[:80], now())
        logger.info("seller: amoCRM customer %s handed over%s", cid, f" to user {assignee}" if assignee else "")

    def amo_past(self, cid: int) -> bool:
        """Staff took this amoCRM customer's lead past "need" (prices, payment, delivery, won, lost): the seller does not
        answer them (the owner's rule, 2026-11-10). Never an error: when amoCRM cannot be read, the seller answers."""
        lead = self._amo_lead.get(cid, "")
        try:
            return ch.amo_lead_past(self.env, lead, "need")
        except Exception as exc:  # noqa: BLE001
            logger.warning("seller: the stage of amoCRM lead %s not read: %s", lead or "?", type(exc).__name__)
            return False

    def _answer_batch(self, cid: int, batch: List[Dict[str, Any]]) -> None:
        c = self.customer(cid)
        lines = []
        wake = any(item.get("wake") for item in batch)
        for item in batch:
            if item.get("wake"):                                    # no line of its own: answer what is waiting
                continue
            message = item["message"]
            if item["channel"] in ("tg", "tga"):
                line, media = self.tg_line(cid, message, item["channel"]), tg_media(message)
            elif item["channel"] == "amo" and self.is_comment(message):     # a comment: staff's, never answered
                text = " ".join(str(message.get("text") or "").split()) or AMO_NOTES.get(str(message.get("kind")), "[fayl]")
                self.log(cid, "in", "customer", text, item["at"], mid=item["mid"], kind="comment")
                continue
            elif item["channel"] == "amo":
                line, media = self.amo_line(cid, message, item.get("at")), None
            else:
                line, media = self.ig_line(cid, c, message), ig_media(message)
            if line:
                lines.append(line)
                self.log(cid, "in", "customer", line, item["at"], mid=item["mid"], media=media)
        if lines and not wake and all(MENTION.fullmatch(line) for line in lines):
            logger.info("seller: customer %s tagged the brand in a story: kept, not answered", cid)
            lines = []                                              # nothing to say to it (the owner, 2026-11-14)
        if not lines and not wake:
            draft = self._drafts.pop(cid, None)
            if draft:                                               # held for lines that brought nothing to say
                self.deliver(cid, draft[0], draft[1])
            return
        c = self.customer(cid)
        if self.own_account(c) or (lines and all(self.echo(line) for line in lines)):
            self._drafts.pop(cid, None)                             # the company itself, or the seller's own words
            logger.warning("seller: customer %s is the company's own account or its words came back: not answered",
                           cid)
            return
        if c["channel"] == "ig" and not (c.get("name") or c.get("username")):   # who they are, the AI on or off
            self.fill_profile(c)
            c = self.customer(cid)
        if self.silent(c) or (c["channel"] == "amo" and self.amo_past(cid)):   # staff's: taken, AI off, or the lead
            self._drafts.pop(cid, None)                                         # is past "need"; a held answer too
            self._held.pop(cid, None)
            for line in lines:
                self.db(SellerCustomer, "add_missed", cid, f"Customer: {line}")
            self.phone_lead(c, lines)
            return
        if not self.may_answer(c):
            self.phone_lead(c, lines)                               # test mode: not answered, a lead all the same
            return
        self.answer(c, lines, batch[-1]["mid"])
        self.phone_lead(c, lines)
        if c["channel"] == "amo" and any(PHONE_TYPED.search(line) for line in lines):
            self.amo_stage(cid, "accepted")                          # the customer left a phone in the chat

    def phone_lead(self, c: Mapping[str, Any], lines: List[str]) -> None:
        """A phone the customer wrote in a chat (Telegram, the account, Instagram) is always a lead (the owner,
        2026-11-21: «nomer olganingda lid qilib yozasan»), whatever the seller did with it, and also where the seller
        does not answer (AI off, staff, test mode): unless a lead of theirs already has that phone, the package's
        save_lead is called with it — their open lead (saved when they wanted to buy) gets the phone, else a new lead
        is saved with their words. What a picture shows is never taken for their phone; a voice message's words are."""
        if c.get("channel") not in ("tg", "tga", "ig") or not lines:
            return
        said = [PICTURE_SEEN.sub(" ", line) for line in lines]
        found = next((m for m in (PHONE_FOUND.search(s) for s in said) if m), None)
        hub = getattr(self.engine, "hub", None)
        save = ((getattr(hub, "tools", None) or {}).get("seller-desk") or {}).get("save_lead")
        if found is None or save is None:
            return
        cid, phone = int(c["id"]), " ".join(found.group(0).split())
        app = (getattr(hub, "apps", None) or {}).get("seller-desk")
        since = now() - timedelta(hours=float(((getattr(app, "config", None) or {}).get("lead_hours")) or 6))
        try:
            if self.db(SellerOrder, "recent_lead", cid, phone, since):
                return                                              # the seller saved it with this phone already
            fresh = not self.db(SellerOrder, "recent_open_lead", cid, since)
            words = " ".join(" ".join(PHONE_FOUND.sub(" ", s) for s in said).split())[:300]
            with serving(dict(c)):
                save(phone=phone, **({"interest": words or "telefon qoldirdi"} if fresh else {}))
            logger.info("seller: customer %s wrote a phone: kept on a lead", cid)
        except Exception as exc:  # noqa: BLE001 — the answer went out; only this safety net failed
            logger.warning("seller: the phone of customer %s not kept on a lead: %s", cid, type(exc).__name__)

    def may_answer(self, c: Mapping[str, Any]) -> bool:
        """Test mode answers only the testers on Telegram, the bot and the account (Instagram answers are kept, not
        sent, at sending — a tester's are sent)."""
        return self.live() or c["channel"] not in ("tg", "tga") or self.tester(c)

    def testing(self) -> tuple:
        """(live, testers by scope): the page's test mode and testers (seller_settings, seller_testers) over .env's
        SELLER_LIVE and SELLER_TESTERS (those count on both scopes); read at most every TEST_EVERY seconds, so a switch
        on the page holds within seconds, without a restart."""
        hit = self._testing
        if hit and time.monotonic() - hit[0] < TEST_EVERY:
            return hit[1], hit[2]
        from .models import SellerSetting, SellerTester
        env_names = {x.lstrip("@").lower() for x in ch.testers(self.env)}
        live, named = ch.live(self.env), {"telegram": set(env_names), "instagram": set(env_names)}
        try:
            flag = self.db(SellerSetting, "value", "test_mode")
            if flag is not None:
                live = not flag
            for r in self.db(SellerTester, "listed"):
                named.setdefault(str(r["scope"]), set()).add(str(r["who"]).lower())
        except Exception as exc:  # noqa: BLE001 — .env's switch and testers then
            logger.warning("seller: the page's test mode not read: %s", type(exc).__name__)
        self._testing = (time.monotonic(), live, named)
        return live, named

    def live(self) -> bool:
        return self.testing()[0]

    def reply_delay(self) -> float:
        """Seconds to wait for a customer's next message before answering them all at once: the page's setting
        (seller_settings `reply_delay`, 3–120), else .env's SELLER_REPLY_DELAY; read at most every TEST_EVERY seconds."""
        hit = self._delay
        if hit and time.monotonic() - hit[0] < TEST_EVERY:
            return hit[1]
        seconds = ch.number(self.env, "SELLER_REPLY_DELAY")
        try:
            from .models import SellerSetting
            typed = str(self.db(SellerSetting, "text", "reply_delay") or "").strip()
            if typed.replace(".", "", 1).isdigit():
                seconds = min(120.0, max(0.0, float(typed)))
        except Exception as exc:  # noqa: BLE001 — .env's then
            logger.warning("seller: the page's reply delay not read: %s", type(exc).__name__)
        self._delay = (time.monotonic(), seconds)
        return seconds

    def tester(self, c: Mapping[str, Any]) -> bool:
        """A tester of the customer's channel (the page's, or .env's SELLER_TESTERS): their Telegram id or
        Instagram-scoped id, or their @username."""
        names = self.testing()[1].get("instagram" if c["channel"] == "ig" else "telegram", set())
        return str(c["ref"]).lower() in names or str(c.get("username") or "").lower() in names - {""}

    def seller_ready(self) -> bool:
        front = self.api.fronts.get(self.fid)
        ready = bool(front and front.get("type") == "api" and self.agent in self.engine.agents)
        if not ready and "front" not in self._warned:
            self._warned.add("front")
            logger.warning("seller: no AI answers: the API front %s reaching %s is missing (docs/seller-desk.md)",
                           self.fid, self.agent)
        return ready

    def answer(self, c: Dict[str, Any], lines: List[str], mid: str) -> None:
        cid = int(c["id"])
        if not self.seller_ready():
            return                                                  # the customer waits for staff
        missed = self.db(SellerCustomer, "take_missed", cid)
        draft = self._drafts.pop(cid, None)
        if not lines and not missed:
            if draft:
                self.deliver(cid, draft[0], draft[1])
            return                                                  # woken, but someone answered meanwhile
        body = "\n".join(lines)
        if missed:
            body = MISSED_PREFACE + "\n".join(missed) + ("\n\nThe customer's new message(s):\n" + body if body else WAKE_NOTE)
        if draft:                                                   # written while they wrote again: answer both
            body = DRAFT_NOTE.format(draft=draft[0], body=body)
        from agentco.runtime.conversations import SenderRef
        display = display_name(c)[:200]
        via = str(c.get("source") or "")[4:] if str(c.get("source") or "").startswith("amo:") else ""
        channel = {"tg": "Telegram", "tga": "Telegram",
                   "amo": "a chat in amoCRM" + (f" ({via})" if via else "")}.get(c["channel"],
                                                                                                   "Instagram Direct")
        brand = self.brand_of(c)
        where = (f"a customer writing to the company's seller on {channel}"
                 + (f" (brand: {brand})" if brand else "") + "; answer the customer directly")
        chat = self.chat(c)
        sender = SenderRef("api", f"seller:{c['channel']}:{c.get('brand') or '-'}:{c['ref']}"[:200], display,
                           (c.get("username") or None) and str(c["username"])[:64])
        ref, text, error, media = None, "", None, []
        try:
            with self.typing(c), serving({**{k: c.get(k) for k in ("id", "channel", "ref", "name", "username", "source")},
                                          "brand": brand}):                # amoCRM's too, by its source
                turn = self.api.ask(self.fid, body, anonymous=True, agent=self.agent, where=where, display=display,
                                    chat=chat, sender=sender, message_id=mid[:200], memory=self.memory())
            text = plain(turn.text)
        except Exception as exc:                                    # the budget, the front, the model: a short note
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
            logger.warning("seller: no answer for %s: %s", cid, error)
            text = self.say("seller_fallback", cid)
        finally:
            try:
                media = self.engine.take_media()                    # the pictures it made: sent after its words
            except Exception:
                media = []
            ref = self.api.take_answer()
        if media and not error:
            with self._plock:
                self._media.setdefault(cid, []).extend(media)
        handing = cid in self._handing                              # its own hand-over: this answer still goes
        self._handing.discard(cid)
        if text and text.strip().strip(".").upper() == "NONE":     # the seller has nothing to say (a partner already
            self._drafts.pop(cid, None)                             # told once): nothing is sent (2026-11-15)
            self.pictures_out(cid, send=False)
            self.api.undelivered(ref, "nothing to say")
            logger.info("seller: nothing to say to %s", cid)
            return
        if not text:
            return
        if not handing and not error and self.more_coming(cid) and self._held.get(cid, 0) < HOLD_MAX:
            self._held[cid] = self._held.get(cid, 0) + 1            # they wrote again meanwhile: answered together
            self._drafts[cid] = (text, ref)
            self.api.undelivered(ref, "merged")
            logger.info("seller: the answer to %s waits for their new message(s)", cid)
            return
        self.deliver(cid, text, ref, handing)

    def own_account(self, c: Mapping[str, Any]) -> bool:
        """The customer is one of the company's own Instagram accounts (channels.own_names): never answered."""
        names = ch.own_names(self.env) if ch.brand_rules(self.env) else set()
        return bool(names) and any(ch.plain_name(c.get(k)) in names for k in ("name", "username") if c.get(k))

    def echo(self, line: str) -> bool:
        """A line that is the seller's own answer of the last ECHO_SECONDS coming back (a loop between accounts)."""
        flat = " ".join(str(line or "").split()).casefold()
        if len(flat) < ECHO_CHARS:
            return False
        with self._plock:
            when = self._said.get(flat)
        return when is not None and time.monotonic() - when < ECHO_SECONDS

    def said(self, text: str) -> None:
        flat = " ".join(str(text or "").split()).casefold()
        if len(flat) >= ECHO_CHARS:
            with self._plock:
                cutoff = time.monotonic() - ECHO_SECONDS
                for old in [k for k, t in self._said.items() if t < cutoff]:
                    del self._said[old]
                self._said[flat] = time.monotonic()

    def more_coming(self, cid: int) -> bool:
        """The customer wrote again while the seller was writing: lines in the quick-messages wait or ready."""
        with self._qlock:
            return bool(self._queued.get(cid) or self._waiting.get(cid))

    def deliver(self, cid: int, text: str, ref: Any = None, handing: bool = False) -> None:
        """The seller's answer to the customer, as its messages (parts), unless staff took them or the AI is off; then
        the pictures it made for them."""
        self._held.pop(cid, None)                                   # an answer goes: the next may wait again
        fresh = self.customer(cid)
        if (self.paused(fresh) and not handing) or self.channel_off(fresh):   # staff took the customer meanwhile
            self.log(cid, "out", "bot", text, error="held" if self.paused(fresh) else "ai_off")
            self.api.undelivered(ref, "held")
            self.pictures_out(cid, send=False)
            return
        for part in parts(text):
            self.said(part)                                         # its own words never answered if they come back
            if not self.reply(fresh, part, ref=ref) and self.live():
                self.pictures_out(cid, send=False)
                return                                              # one not delivered: the rest waits with it
                                                                    # (test mode keeps every part, not sent)
        self.pictures_out(cid, fresh)

    def public_picture(self, data: bytes) -> Optional[str]:
        """A link Instagram can fetch a made picture from (it takes pictures only by a link): the seller front's public
        address + /made/<32 random characters>.<jpg|png|webp>, kept in memory for PUBLIC_TTL. None when the seller
        front is not on the internet or the bytes are not a picture."""
        from agentco.runtime.media import sniff
        base = str((self.api.fronts.get(self.fid) or {}).get("public_url") or "").rstrip("/")
        kind = sniff(data)
        if not base.startswith("https://") or kind is None or kind[0] != "photo" or kind[1] not in PUBLIC_TYPES:
            return None
        import secrets
        name = secrets.token_urlsafe(24) + kind[1]
        with self._plock:
            self._drop_public()
            self._public[name] = (data, PUBLIC_TYPES[kind[1]], time.monotonic() + PUBLIC_TTL)
            while len(self._public) > PUBLIC_KEEP:
                self._public.pop(next(iter(self._public)))
        return f"{base}/made/{name}"

    def made_picture(self, name: str) -> Optional[tuple]:
        """(bytes, type) of a picture waiting at /made/<name>, while it is kept; else None."""
        if not PUBLIC_NAME.fullmatch(name or ""):
            return None
        with self._plock:
            self._drop_public()
            kept = self._public.get(name)
        if kept:
            return kept[0], kept[1]
        from . import pictures                      # a picture staff sent from the page, while Instagram fetches it
        return pictures.read(getattr(self.engine, "company_dir", None), name, within=PUBLIC_TTL)

    def _drop_public(self) -> None:
        now_ = time.monotonic()
        for name in [n for n, kept in self._public.items() if kept[2] <= now_]:
            self._public.pop(name, None)

    def pictures_out(self, cid: int, c: Optional[Mapping[str, Any]] = None, send: bool = True) -> int:
        """The pictures the seller made while answering this customer (creative:generate_image), after its words: as
        photos on Telegram, the bot and the account, and in Instagram Direct by a short-lived link on the seller front
        (public_picture), each kept on the page as its own line. Never a demo placeholder (a customer would get a
        picture saying DEMO); on amoCRM noted on the page, not sent. `send=False` drops them (the answer was held). The
        number sent."""
        from agentco.runtime.media import is_sendable
        with self._plock:
            made = self._media.pop(cid, [])
        if not send or not made or c is None:
            return 0
        sent = 0
        for m in made:
            if m.get("kind") != "photo" or m.get("demo"):
                continue
            data, url = b"", ""
            if m.get("path") and is_sendable(m["path"]):
                with open(m["path"], "rb") as f:
                    data = f.read()
            elif str(m.get("url") or "").startswith("https://"):
                url = str(m["url"])
            else:
                continue
            try:
                if c["channel"] == "tg":
                    mids, file_ref = ch.tg_photo(self.env, str(c["ref"]), data, url)
                elif c["channel"] == "tga":
                    mids, file_ref = ch.tga_photo(self.env, str(c["ref"]), data, url)
                elif c["channel"] == "ig":
                    if not self.live() and not self.tester(c):   # test mode: kept, not sent (a tester's go)
                        self.log(cid, "out", "bot", "[rasm]", error="test_mode")
                        continue
                    link = self.public_picture(data) if data else url
                    if not link:
                        self.log(cid, "out", "bot", "[rasm]",
                                 error="not_sent: the seller front is not on the internet (agentco front public seller)")
                        continue
                    mids, file_ref = ch.ig_photo(self.env, c.get("brand") or "", str(c["ref"]), link), ""
                else:
                    self.log(cid, "out", "bot", "[rasm]", error="not_sent: pictures go on Telegram and Instagram only")
                    continue
            except SendError as exc:
                self.log(cid, "out", "bot", "[rasm]", error=exc.code + (f": {exc.detail}" if exc.detail else ""))
                continue
            for mid in mids:
                self.db(SellerSeen, "first_time", f"sent:{mid}", now())
            self.log(cid, "out", "bot", "[rasm]", mid=mids[-1] if mids else None,
                     media=[{"kind": "photo", "file_id": file_ref}] if file_ref else None)
            sent += 1
        return sent

    @contextmanager
    def typing(self, c: Mapping[str, Any]) -> Iterator[None]:
        """Telegram shows the customer "typing…" for as long as the seller writes (it lasts 5 s per call): from the
        bot, or from the company's account."""
        if c.get("channel") not in ("tg", "tga"):
            yield
            return
        token, chat, done, account = ch.bot_token(self.env), c["ref"], threading.Event(), c.get("channel") == "tga"

        def beat() -> None:
            while True:
                try:
                    if account:
                        ch.tga_typing(self.env, str(chat))
                    else:
                        ch.tg_call(token, "sendChatAction", chat_id=chat, action="typing")
                except Exception:  # noqa: BLE001 — "typing…" is a courtesy: never an error
                    return
                if done.wait(TYPING_EVERY):
                    return
        threading.Thread(target=beat, name="seller-typing", daemon=True).start()
        try:
            yield
        finally:
            done.set()

    def reply(self, c: Mapping[str, Any], text: str, ref: Any = None, kind: str = "dm") -> bool:
        """The seller's message to the customer, kept as sent, held (test mode) or failed (with why)."""
        cid = int(c["id"])
        if c["channel"] == "amo":
            return self._amo_reply(c, text, ref, kind)
        try:
            if c["channel"] == "tg":
                mids = ch.tg_send(self.env, str(c["ref"]), text, self.phone_markup(c, text))
            elif c["channel"] == "tga":
                mids = ch.tga_send(self.env, str(c["ref"]), text)
                for m in mids:                                      # never taken for staff typing by hand
                    self.db(SellerSeen, "first_time", f"sent:{m}", now())
            else:
                if not self.live() and not self.tester(c):
                    self.log(cid, "out", "bot", text, error="test_mode")
                    return False
                mids = ch.ig_send(self.env, c.get("brand") or "", str(c["ref"]), text)
                for m in mids:
                    self.db(SellerSeen, "first_time", f"sent:{m}", now())
        except SendError as exc:
            reason = exc.code + (f": {exc.detail}" if exc.detail else "")
            self.log(cid, "out", "bot", text, error=reason)
            self.api.undelivered(ref, reason)
            return False
        self.log(cid, "out", "bot", text, mid=mids[-1] if mids else None, kind=kind)
        return True

    def phone_markup(self, c: Mapping[str, Any], text: str) -> Optional[dict]:
        """Telegram's one-button keyboard that shares the customer's phone, while the answer asks for it and none is
        on record; the next answer that does not need it takes it away."""
        chat = str(c["ref"])
        try:
            has = chat in self._gave_phone or self.db(SellerOrder, "has_phone", c["id"])
        except Exception:
            has = False
        if PHONE_ASK.search(text) and not has:
            self._keyboard.add(chat)
            return {"keyboard": [[{"text": self.say("seller_phone_button", int(c["id"])), "request_contact": True}]],
                    "resize_keyboard": True, "one_time_keyboard": True}
        if chat in self._keyboard:
            self._keyboard.discard(chat)
            return {"remove_keyboard": True}
        return None


def start(engine: Any, api: Any) -> Desk:
    """The runtime's desk (agentco/runtime/__main__.py): the Telegram poller when SELLER_BOT_TOKEN is set; the
    Instagram webhook answers through the seller's API front once its key is set and it is public."""
    global DESK
    DESK = Desk(engine, api)
    DESK.start()
    return DESK
