"""The company's own Telegram account (a user account, not a bot) for outbound sourcing: Telethon, MTProto — Telegram's
official client API. A person logs it in once on the server (`./manage.py hr_tg_login`, docs/hr-recruiting.md); its
session string is kept only in the company's `.env` (HR_TG_SESSION), like every key.

What it does, and nothing more: join a PUBLIC channel or group it was given, read its new posts, send a first message
that outreach.send_due allowed, and read the replies to those messages. It never opens private invite links, never reads
private chats other than replies, never adds anyone anywhere. `telethon` is an optional extra (`pip install .[telegram]`);
without it, or without the three keys, the account is simply not there.

A send either went, or Telegram refused it (`SendRefused`: a privacy setting, a flood wait, no such user — nothing was
delivered), or its outcome is unknown (a timeout, a lost connection: any other exception — it may have gone, and
outreach.send_due never sends it again by itself). A client that is not logged in is disconnected before the error, so a
retry each beat never piles up open connections.

`SerialAccount` keeps the account on one thread of its own: Telethon's sync client belongs to the thread (and event
loop) that made it, while the recruiter's paced answers (human.py) send from their own threads. Every call goes
through that one thread, in order.
"""

from __future__ import annotations

import os
import queue
import re
import threading
from concurrent.futures import Future
from datetime import datetime
from typing import Any, Dict, List, Optional, Protocol

ENV = ("HR_TG_API_ID", "HR_TG_API_HASH", "HR_TG_SESSION")
PUBLIC = re.compile(r"^(?:@|(?:https?://)?(?:t\.me|telegram\.me)/)?([A-Za-z][A-Za-z0-9_]{3,31})/?$")


def public_handle(value: str) -> Optional[str]:
    """`@name`, `t.me/name` or `name` → `name`; a private invite (`t.me/+…`, `joinchat/…`) or anything else → None."""
    text = str(value or "").strip()
    if "/+" in text or "joinchat" in text.lower():
        return None
    found = PUBLIC.match(text)
    return found.group(1) if found else None


class SendRefused(Exception):
    """Telegram itself refused the send: nothing was delivered (a privacy setting, a flood wait, an unknown user)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = str(reason)[:60]


def refused(exc: BaseException) -> bool:
    """Whether a Telethon error is Telegram's own answer that nothing went (an RPC error 300..499, or Telethon finding no
    such user before sending), rather than an unknown outcome (a timeout, a dropped connection, a server error)."""
    code = getattr(exc, "code", None)
    if isinstance(code, int) and 300 <= code < 500:
        return True
    return isinstance(exc, (ValueError, TypeError))


class Account(Protocol):
    def join(self, handle: str) -> bool: ...

    def posts(self, handle: str, after_id: int, limit: int = 50, newest: bool = False) -> List[Dict[str, Any]]:
        """[{id, text, author_id, author_username, author_name, date, link}] newer than after_id, oldest first.
        `newest` with no after_id: the channel's latest `limit` posts, not its history from the start."""
        ...

    def send(self, peer: Any, text: str) -> int:
        """The sent message's id. Raises SendRefused when Telegram refused it; any other error: the outcome is unknown."""
        ...

    def replies(self, since: datetime) -> List[Dict[str, Any]]:
        """Private messages TO the account since `since`: [{user_id, username, text, date, voice?}] (`voice`:
        {message_id, duration, file_size} for a voice message, a round video or an audio file)."""
        ...

    def download(self, user_id: int, message_id: int) -> bytes:
        """The audio of one message a person sent the account, in memory."""
        ...


def installed() -> bool:
    try:
        import telethon  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def configured(env: Optional[Dict[str, str]] = None) -> bool:
    env = env if env is not None else dict(os.environ)
    return all(env.get(k) for k in ENV)


class TelethonAccount:
    """The real account. Made inside the thread that uses it (Telethon's sync client keeps its own event loop)."""

    def __init__(self, api_id: int, api_hash: str, session: str) -> None:
        import asyncio
        try:
            asyncio.get_event_loop()
        except RuntimeError:                                # the runtime's own thread has no loop: Telethon's sync needs one
            asyncio.set_event_loop(asyncio.new_event_loop())
        from telethon.sessions import StringSession  # type: ignore[import-not-found]
        from telethon.sync import TelegramClient  # type: ignore[import-not-found]
        self.client = TelegramClient(StringSession(session), int(api_id), api_hash)
        self.client.connect()
        try:
            authorized = self.client.is_user_authorized()
        except BaseException:
            self.close()
            raise
        if not authorized:
            self.close()                                    # never a connection left open by a client nobody keeps
            raise RuntimeError("the company Telegram account is not logged in (./manage.py hr_tg_login)")

    def close(self) -> None:
        try:
            self.client.disconnect()
        except Exception:  # noqa: BLE001 — already closed
            pass

    @classmethod
    def from_env(cls) -> Optional["TelethonAccount"]:
        if not (installed() and configured()):
            return None
        return cls(int(os.environ["HR_TG_API_ID"]), os.environ["HR_TG_API_HASH"], os.environ["HR_TG_SESSION"])

    def join(self, handle: str) -> bool:
        from telethon.tl.functions.channels import JoinChannelRequest  # type: ignore[import-not-found]
        name = public_handle(handle)
        if name is None:
            return False
        self.client(JoinChannelRequest(name))
        return True

    def posts(self, handle: str, after_id: int, limit: int = 50, newest: bool = False) -> List[Dict[str, Any]]:
        name = public_handle(handle)
        if name is None:
            return []
        out = []
        # `newest` (the reserve's channels, zaxira/telegram.py): a first read takes the latest posts, oldest of them first
        messages = (reversed(list(self.client.iter_messages(name, limit=limit))) if newest and not after_id
                    else self.client.iter_messages(name, min_id=int(after_id or 0), limit=limit, reverse=True))
        for m in messages:
            sender = getattr(m, "sender", None)
            is_user = sender is not None and getattr(sender, "bot", None) is not None and not getattr(sender, "bot", False)
            out.append({"id": m.id, "text": m.message or "", "date": m.date,
                        "author_id": sender.id if is_user else None,
                        "author_username": getattr(sender, "username", "") if is_user else "",
                        "author_name": getattr(sender, "first_name", "") if is_user else "",
                        "link": f"https://t.me/{name}/{m.id}"})
        return out

    def search_chats(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Telegram's own public search (contacts.Search): public channels and groups only, never a private chat."""
        from telethon.tl.functions.contacts import SearchRequest  # type: ignore[import-not-found]
        res = self.client(SearchRequest(q=query, limit=limit))
        return [{"username": getattr(c, "username", "") or "", "title": getattr(c, "title", "") or "",
                 "broadcast": bool(getattr(c, "broadcast", False)), "members": getattr(c, "participants_count", None)}
                for c in getattr(res, "chats", []) if getattr(c, "username", None)]

    def send(self, peer: Any, text: str) -> int:
        try:
            return int(self.client.send_message(peer, text, link_preview=False).id)
        except Exception as exc:  # noqa: BLE001 — sorted: Telegram's own refusal, or an outcome nobody knows
            if refused(exc):
                raise SendRefused(type(exc).__name__) from exc
            raise

    def send_place(self, peer: Any, latitude: float, longitude: float, title: str = "", address: str = "") -> int:
        """A point on the map (a venue with its name and address) in a private chat: the interview's place
        (yollash/taklif.py). The sent message's id; SendRefused as `send`."""
        from telethon.tl.types import InputGeoPoint, InputMediaVenue  # type: ignore[import-not-found]
        media = InputMediaVenue(geo_point=InputGeoPoint(lat=float(latitude), long=float(longitude)),
                                title=str(title or "")[:100], address=str(address or "")[:200], provider="",
                                venue_id="", venue_type="")
        try:
            return int(self.client.send_file(peer, media).id)
        except Exception as exc:  # noqa: BLE001 — sorted as `send`
            if refused(exc):
                raise SendRefused(type(exc).__name__) from exc
            raise

    def send_media(self, peer: Any, path: str, caption: str = "", video: bool = False) -> int:
        """A picture or a video from a local file (the company's own, under hr/files.py's folder) with its caption.
        The sent message's id; SendRefused as `send`."""
        try:
            m = self.client.send_file(peer, str(path), caption=str(caption or "")[:1000], supports_streaming=bool(video),
                                      force_document=False)
            return int(m.id)
        except Exception as exc:  # noqa: BLE001 — sorted as `send`
            if refused(exc):
                raise SendRefused(type(exc).__name__) from exc
            raise

    def resolve(self, username: str) -> Optional[int]:
        """Whose this @username is now (its Telegram id), so a "no" given under the id holds for a new username."""
        entity = self.client.get_entity(f"@{str(username).lstrip('@')}")
        return int(entity.id) if getattr(entity, "id", None) else None

    def find_by_phone(self, phone: str) -> Optional[Dict[str, Any]]:
        """Whose Telegram this number is (topish.py): {id, username} or None when Telegram shows nobody (no account, or
        the person lets nobody find them by number). A number already in the account's own contacts is only read —
        never imported over (that renames it) and never deleted; any other is imported as a contact, read, and the
        contact deleted at once. Raises what Telegram raises (a flood wait, a refusal): the caller skips it."""
        import random
        from telethon.tl.functions.contacts import (DeleteContactsRequest, GetContactsRequest,  # type: ignore[import-not-found]
                                                    ImportContactsRequest)
        from telethon.tl.types import InputPhoneContact  # type: ignore[import-not-found]
        digits = re.sub(r"\D", "", str(phone or ""))
        if not digits:
            return None
        mine = self.client(GetContactsRequest(hash=0))
        for u in getattr(mine, "users", None) or []:
            if re.sub(r"\D", "", str(getattr(u, "phone", "") or "")) == digits:
                return {"id": int(u.id), "username": str(getattr(u, "username", "") or "")}
        res = self.client(ImportContactsRequest([InputPhoneContact(client_id=random.randrange(1, 2 ** 62), phone=f"+{digits}",
                                                                   first_name="Nomzod", last_name="")]))
        users = [u for u in (getattr(res, "users", None) or []) if getattr(u, "id", None)]
        if not users:
            return None
        u = users[0]
        out = {"id": int(u.id), "username": str(getattr(u, "username", "") or "")}
        try:
            self.client(DeleteContactsRequest(id=users))    # the contact goes at once: only the id and @username stay
        except Exception as exc:  # noqa: BLE001 — what was read stays true; the contact left behind is said in the log
            out["contact_left"] = type(exc).__name__
        return out

    def profile_name(self, peer: Any) -> str:
        """The first name the person shows on Telegram (their profile), for the greeting; "" when none."""
        target = peer if isinstance(peer, int) else f"@{str(peer).lstrip('@')}"
        entity = self.client.get_entity(target)
        return str(getattr(entity, "first_name", "") or "")

    def replies(self, since: datetime) -> List[Dict[str, Any]]:
        out = []
        for dialog in self.client.iter_dialogs(limit=100):
            if not getattr(dialog, "is_user", False) or dialog.date is None or dialog.date < since:
                continue
            entity = dialog.entity
            if getattr(entity, "bot", False):
                continue
            for m in self.client.iter_messages(entity, limit=10):
                # newest first: what came before the account's own last message is answered already — a restart or a
                # reset reads the last hour again, and the bot must never greet twice (the owner's chat 21.11 18:18
                # and 18:22: the same «salom, ha bor…» sent again with no new message of theirs)
                if m.date < since or m.out:
                    break
                if not m.out:
                    one = {"user_id": entity.id, "username": getattr(entity, "username", "") or "",
                           "text": m.message or "", "date": m.date,
                           # who wrote: a first name for a new card; the owner's contacts and Telegram's own
                           # scam/fake marks are never taken for candidates who wrote first (outreach.replies_tick)
                           "name": getattr(entity, "first_name", "") or "",
                           "contact": bool(getattr(entity, "contact", False)),
                           "spam": bool(getattr(entity, "scam", False) or getattr(entity, "fake", False)
                                        or getattr(entity, "support", False) or getattr(entity, "verified", False))}
                    if getattr(m, "voice", None) or getattr(m, "video_note", None) or getattr(m, "audio", None):
                        f = getattr(m, "file", None)       # what it is, never the audio: heard later through download
                        one["voice"] = {"message_id": m.id, "duration": float(getattr(f, "duration", 0) or 0),
                                        "file_size": int(getattr(f, "size", 0) or 0)}
                    out.append(one)
        return out

    def username(self) -> str:
        """The account's own @username (without the @), or "" when it has none: the link candidates are given."""
        me = self.client.get_me()
        return str(getattr(me, "username", "") or "")

    def folders(self) -> List[Dict[str, Any]]:
        """The account's folders (Telegram's "dialog filters"): [{id, title, peers: [user ids]}]. Telegram's own
        "All chats" and shared chat lists are not folders here."""
        from telethon.tl.functions.messages import GetDialogFiltersRequest  # type: ignore[import-not-found]
        from telethon.tl.types import DialogFilter  # type: ignore[import-not-found]
        res = self.client(GetDialogFiltersRequest())
        out = []
        for f in getattr(res, "filters", res) or []:
            if not isinstance(f, DialogFilter):
                continue
            title = getattr(f.title, "text", f.title)
            peers = [int(getattr(p, "user_id")) for p in f.include_peers if getattr(p, "user_id", None)]
            out.append({"id": int(f.id), "title": str(title or ""), "peers": peers,
                        "others": len(f.include_peers) - len(peers)})
        return out

    def save_folder(self, folder_id: int, title: str, user_ids: List[int], emoticon: str = "") -> None:
        """One folder made or rewritten: exactly these private chats in it, nothing else (no "all contacts" switches).
        A person the account cannot reach (no chat with them) is left out."""
        from telethon.tl.functions.messages import UpdateDialogFilterRequest  # type: ignore[import-not-found]
        from telethon.tl.types import DialogFilter  # type: ignore[import-not-found]
        peers = []
        for uid in user_ids:
            try:
                peers.append(self.client.get_input_entity(int(uid)))
            except (ValueError, TypeError):                 # never met by this session: not in the folder
                continue
        if not peers:
            return
        try:
            from telethon.tl.types import TextWithEntities  # type: ignore[import-not-found]
            name: Any = TextWithEntities(text=title, entities=[])
        except ImportError:                                 # an older layer: the title is a plain string
            name = title
        self.client(UpdateDialogFilterRequest(id=int(folder_id), filter=DialogFilter(
            id=int(folder_id), title=name, pinned_peers=[], include_peers=peers, exclude_peers=[],
            emoticon=emoticon or None)))

    def drop_folder(self, folder_id: int) -> None:
        """One folder of ours deleted (Telegram refuses an empty folder); its chats stay in "All chats"."""
        from telethon.tl.functions.messages import UpdateDialogFilterRequest  # type: ignore[import-not-found]
        self.client(UpdateDialogFilterRequest(id=int(folder_id)))

    def typing(self, peer: Any) -> None:
        """"typing…" in a private chat (Telegram shows it about 5 seconds)."""
        from telethon.tl.functions.messages import SetTypingRequest  # type: ignore[import-not-found]
        from telethon.tl.types import SendMessageTypingAction  # type: ignore[import-not-found]
        self.client(SetTypingRequest(peer=peer, action=SendMessageTypingAction()))

    def read(self, peer: Any) -> None:
        """The person's messages in this private chat marked read."""
        self.client.send_read_acknowledge(peer)

    def download(self, user_id: int, message_id: int) -> bytes:
        """One voice message's audio from a private chat, in memory (never saved by the account)."""
        m = self.client.get_messages(int(user_id), ids=int(message_id))
        if m is None or m.out:
            return b""
        return self.client.download_media(m, file=bytes) or b""


class SerialAccount:
    """An account made and used on one thread of its own (see the top): `SerialAccount.open(TelethonAccount.from_env)`
    is None when the factory gives none, raises what it raises; then every method of the account is called through
    that thread and waited for."""

    account: Any = None

    def __init__(self, factory: Any) -> None:
        self._calls: "queue.Queue" = queue.Queue()
        ready: Future = Future()
        threading.Thread(target=self._run, args=(factory, ready), daemon=True, name="hr-tg-account").start()
        self.account = ready.result()

    @classmethod
    def open(cls, factory: Any) -> Optional["SerialAccount"]:
        one = cls(factory)
        return one if one.account is not None else None

    def _run(self, factory: Any, ready: Future) -> None:
        try:
            account = factory()
        except BaseException as exc:  # noqa: BLE001 — handed to whoever opened it
            ready.set_exception(exc)
            return
        ready.set_result(account)
        if account is None:
            return
        while True:
            name, args, kw, done = self._calls.get()
            if name is None:
                return
            try:
                done.set_result(getattr(account, name)(*args, **kw))
            except BaseException as exc:  # noqa: BLE001 — raised in the caller's thread
                done.set_exception(exc)

    def _call(self, name: str, *args: Any, **kw: Any) -> Any:
        done: Future = Future()
        self._calls.put((name, args, kw, done))
        return done.result()

    def close(self) -> None:
        try:
            self._call("close")
        finally:
            self._calls.put((None, (), {}, None))

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        attr = getattr(self.account, name)                  # AttributeError when the account has no such thing
        if not callable(attr):
            return attr
        return lambda *args, **kw: self._call(name, *args, **kw)
