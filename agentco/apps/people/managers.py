"""The queries on people (models.py): who a message is from, and who has written to the company's bots.

Each manager works on the database it was given (`Model.objects.db_manager(alias)`: see agentco/runtime/store.py).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, Iterable, List, Optional

from django.db import models, transaction
from django.utils import timezone

from agentco.apps.core.db import fetch, run

CONTACT_COLUMNS = ("telegram_id", "username", "first_name", "last_name", "language", "front", "messages", "first_seen",
                   "last_seen", "hidden_at", "hidden_by", "told_at")


class ParticipantManager(models.Manager):
    def for_sender(self, channel: str, external_id: str, display_name: str, username: Optional[str] = None,
                   member_name: Optional[str] = None, kind: str = "guest") -> int:
        """The participant behind this account, made on first sight. A guest who becomes a member, or a member renamed
        in company.yaml, keeps one participant (their account links them); a member who writes through a second
        channel is found by their name. One account at a time (a lock on it), so two first messages at once make
        one participant, not two."""
        from .models import ParticipantIdentity
        db = self.db
        accounts = ParticipantIdentity.objects.using(db)
        with transaction.atomic(using=db):
            run(db, "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"participant:{channel}:{external_id}",))
            account = accounts.select_related("participant").filter(channel=channel, external_id=external_id).first()
            member = self.filter(member_name=member_name).first() if member_name else None
            if account and (not member_name or account.participant.member_name == member_name):
                pid = account.participant_id
            elif account and member:                      # this account now belongs to another member record
                pid = member.id
                accounts.filter(channel=channel, external_id=external_id).update(participant_id=pid)
            elif account:                                 # a guest who became a member, or a member who was renamed
                pid = account.participant_id
                self.filter(id=pid).update(kind="member", member_name=member_name,
                                           display_name=display_name[:200] or member_name)
            else:
                pid = member.id if member else self.create(kind=kind, member_name=member_name,
                                                           display_name=(display_name or external_id)[:200]).id
                accounts.create(participant_id=pid, channel=channel, external_id=external_id, username=username)
        return int(pid)


class TelegramContactManager(models.Manager):
    def saw(self, front: str, user: Dict[str, Any]) -> None:
        """One private message from a Telegram account (Telegram's `from`: id, username, first_name, …) to the bot
        `front`. Only who they are, never what they wrote. A hidden account stays hidden."""
        if user.get("id") is None or user.get("is_bot"):
            return
        clip = lambda value, n: str(value or "").strip()[:n]       # noqa: E731
        run(self.db,
            "INSERT INTO telegram_contacts (telegram_id, username, first_name, last_name, language, front) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (telegram_id) DO UPDATE SET username = EXCLUDED.username, "
            "first_name = EXCLUDED.first_name, last_name = EXCLUDED.last_name, "
            "language = COALESCE(EXCLUDED.language, telegram_contacts.language), front = EXCLUDED.front, "
            "messages = telegram_contacts.messages + 1, last_seen = now()",
            (int(user["id"]), clip(user.get("username"), 64).lstrip("@") or None, clip(user.get("first_name"), 200),
             clip(user.get("last_name"), 200), clip(user.get("language_code"), 16) or None, str(front)[:64]))

    def everyone(self, limit: int = 2000) -> List[Dict[str, Any]]:
        """Everyone, the latest to write first."""
        return list(self.order_by("-last_seen").values(*CONTACT_COLUMNS)[:int(limit)])

    def one(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        return self.filter(telegram_id=int(telegram_id)).values(*CONTACT_COLUMNS).first()

    def hide(self, telegram_id: int, by: Optional[str]) -> bool:
        """Off the waiting list ("not ours"), or back on it with by=None. False when there is no such account."""
        if by is None:
            return self.filter(telegram_id=int(telegram_id)).update(hidden_at=None, hidden_by=None) > 0
        return self.filter(telegram_id=int(telegram_id)).update(hidden_at=timezone.now(), hidden_by=str(by)[:200]) > 0

    def tell_waiting(self, telegram_id: int, hours: int = 24) -> bool:
        """Whether the bot should tell this account now that its request is waiting: not hidden, and not told in the
        last `hours`. Marks it told in the same statement, so messages arriving together get one reply."""
        return bool(fetch(self.db, "UPDATE telegram_contacts SET told_at = now() WHERE telegram_id = %s AND hidden_at IS NULL "
                                   "AND (told_at IS NULL OR told_at < now() - make_interval(hours => %s)) RETURNING telegram_id",
                          (int(telegram_id), int(hours))))

    def forget_quiet(self, members: Iterable[Optional[int]], days: int) -> int:
        """Forget the accounts without access that have not written for `days`; the company's people are kept."""
        keep = sorted({int(m) for m in members if m is not None})
        return self.filter(last_seen__lt=timezone.now() - timedelta(days=int(days))).exclude(telegram_id__in=keep).delete()[0]
