"""Business logic of the comms module: notifications, messages, help center. Views stay thin (views.py).

Other modules call `notify(recipient, kind, title, body, link)` to put an item in someone's bell.
Rule of the module: everything is the caller's own (notifications, preferences, tickets, FAQ likes) or shared with
them (a thread they take part in). Outside that the answer is `not_found` (404), never 403 — the blueprint rule.
"""

from __future__ import annotations

from typing import Any, Iterable, Optional, Union

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile
from .models import (MESSAGES_ENABLED, ChatMessage, ChatParticipant, ChatThread, Faq, FaqLike, MessageKind,
                     MessageStatus, Notification, NotificationCategory, NotificationKind, NotificationPreference,
                     SupportTicket, TicketCategory, TicketStatus)

Recipient = Union[EmployeeProfile, Any, int]   # EmployeeProfile | WebUser | web user id

MAX_TEXT = 4000
MAX_URL = 2000
MAX_LIMIT = 200
REACTIONS = ("😍", "😀", "❤️", "👍", "👏")

# The settings page's texts (frontend-hr notifications.seed.ts PREFERENCES_SEED): the catalogue of preference rows.
PREFERENCE_CATALOGUE: list[dict[str, Any]] = [
    {"id": NotificationCategory.TIME_OFF, "title": "Ta'til va ruxsatlar",
     "description": "Ta'til so'rovlari va ularning tasdiqlanishi haqidagi bildirishnomalarni yoqish yoki o'chirish", "default": True},
    {"id": NotificationCategory.PERFORMANCE, "title": "Samaradorlik baholari",
     "description": "Yaqinlashayotgan yoki muddati o'tgan samaradorlik baholari haqidagi bildirishnomalarni yoqish yoki o'chirish", "default": False},
    {"id": NotificationCategory.PAYROLL, "title": "Ish haqi",
     "description": "Ish haqi bo'yicha yangi ma'lumot yoki o'zgarishlar haqidagi bildirishnomalarni yoqish yoki o'chirish", "default": True},
    {"id": NotificationCategory.NEWS, "title": "Kompaniya yangiliklari",
     "description": "Kompaniya yangiliklari va e'lonlari haqidagi bildirishnomalarni yoqish yoki o'chirish", "default": False},
    {"id": NotificationCategory.JOBS, "title": "Yangi vakansiyalar",
     "description": "Kompaniyadagi yangi vakansiyalar haqidagi bildirishnomalarni yoqish yoki o'chirish", "default": True},
]


def _iso(value) -> Optional[str]:
    return value.isoformat() if value else None


def _ref(profile: Optional[EmployeeProfile]) -> Optional[str]:
    """The id the frontend compares people by: the legacy id while seeds exist, else the numeric id as text."""
    if profile is None:
        return None
    return profile.legacy_id or str(profile.id)


# ----------------------------------------------------------------------------------------------- notifications


def _own_notifications(caller: HrCaller):
    cond = Q(pk__in=[])
    if caller.user_id:
        cond |= Q(recipient_user_id=caller.user_id)
    if caller.employee is not None:
        cond |= Q(recipient_employee_id=caller.employee.id)
    return Notification.objects.filter(cond)


def notification_row(row: Notification) -> dict[str, Any]:
    return {
        "id": row.id, "legacyId": row.legacy_id, "kind": row.kind.lower(), "category": row.category,
        "title": row.title, "description": row.body, "link": row.link,
        "createdAt": _iso(row.created_at), "read": row.read, "readAt": _iso(row.read_at),
    }


def list_notifications(caller: HrCaller, params) -> dict[str, Any]:
    qs = _own_notifications(caller)
    q = (params.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(body__icontains=q))
    if str(params.get("unread_only") or params.get("unreadOnly") or "").lower() in ("1", "true", "yes"):
        qs = qs.filter(read_at__isnull=True)
    unread = _own_notifications(caller).filter(read_at__isnull=True).count()
    try:
        limit = min(int(params.get("limit") or MAX_LIMIT), MAX_LIMIT)
    except ValueError:
        raise HrError("limit must be a number", "validation", 400, {"limit": "number"})
    return {"items": [notification_row(r) for r in qs.order_by("-created_at", "-id")[:limit]], "unread": unread}


def mark_read(caller: HrCaller, notification_id: int, read: bool = True) -> dict[str, Any]:
    row = _own_notifications(caller).filter(id=notification_id).first()
    if row is None:
        raise HrError("not found", "not_found", 404)
    row.read_at = timezone.now() if read else None
    row.save(update_fields=["read_at"])
    return notification_row(row)


def mark_all_read(caller: HrCaller) -> int:
    return _own_notifications(caller).filter(read_at__isnull=True).update(read_at=timezone.now())


def list_preferences(caller: HrCaller) -> list[dict[str, Any]]:
    stored = {p.category: p for p in NotificationPreference.objects.filter(user_id=caller.user_id)} if caller.user_id else {}
    out = []
    for item in PREFERENCE_CATALOGUE:
        pref = stored.get(item["id"])
        out.append({"id": item["id"], "title": item["title"], "description": item["description"],
                    "enabled": pref.enabled if pref else item["default"],
                    "email": pref.email_enabled if pref else False, "telegram": pref.telegram_enabled if pref else False})
    return out


def save_preferences(caller: HrCaller, items: Iterable[dict]) -> list[dict[str, Any]]:
    if not caller.user_id:
        raise HrError("no account", "forbidden", 403)
    known = {item["id"] for item in PREFERENCE_CATALOGUE}
    for item in items:
        if not isinstance(item, dict) or item.get("id") not in known:
            raise HrError("unknown preference", "validation", 400, {"id": "unknown"})
        defaults = {"enabled": bool(item.get("enabled", True))}
        if "email" in item:
            defaults["email_enabled"] = bool(item["email"])
        if "telegram" in item:
            defaults["telegram_enabled"] = bool(item["telegram"])
        NotificationPreference.objects.update_or_create(user_id=caller.user_id, category=item["id"], defaults=defaults)
    return list_preferences(caller)


def notify(recipient: Recipient, kind: str, title: str, body: str = "", link: str = "",
           category: str = NotificationCategory.SYSTEM) -> Optional[Notification]:
    """Put an item in someone's bell. `recipient` is an EmployeeProfile, a WebUser or a web user id. Honors the
    recipient's in-app preference for `category` (a switched-off category writes nothing and returns None)."""
    kind = str(kind or "system").upper()
    if kind not in NotificationKind.values:
        kind = NotificationKind.SYSTEM
    if category not in NotificationCategory.values:
        category = NotificationCategory.SYSTEM
    employee: Optional[EmployeeProfile] = None
    user_id: Optional[int] = None
    if isinstance(recipient, EmployeeProfile):
        employee, user_id = recipient, recipient.web_user_id
    elif isinstance(recipient, int):
        user_id = recipient
    else:
        user_id = getattr(recipient, "id", None)
    if employee is None and user_id is None:
        return None
    if user_id:
        pref = NotificationPreference.objects.filter(user_id=user_id, category=category).first()
        if pref is not None and not pref.enabled:
            return None
    return Notification.objects.create(recipient_user_id=user_id, recipient_employee=employee, kind=kind,
                                       category=category, title=title[:200], body=body, link=link)


# ----------------------------------------------------------------------------------------------- messages


def _me(caller: HrCaller) -> EmployeeProfile:
    if caller.employee is None:
        raise HrError("no employee profile for this account", "forbidden", 403)
    return caller.employee


def _my_threads(caller: HrCaller):
    if caller.employee is None:
        return ChatThread.objects.none()
    return ChatThread.objects.filter(participants__employee_id=caller.employee.id).distinct()


def _thread(caller: HrCaller, thread_id: int) -> ChatThread:
    row = _my_threads(caller).filter(id=thread_id).first()
    if row is None:
        raise HrError("not found", "not_found", 404)
    return row


def message_row(row: ChatMessage, me: Optional[EmployeeProfile]) -> dict[str, Any]:
    image = next((a.get("url") for a in (row.attachments or []) if a.get("kind") == "image" or row.kind == MessageKind.IMAGE), None)
    return {
        "id": row.id, "legacyId": row.legacy_id, "conversationId": row.thread_id,
        "senderId": _ref(row.sender), "isMine": me is not None and row.sender_id == me.id,
        "kind": row.kind.lower(), "text": row.text or None, "imageUrl": image, "durationSec": row.duration_sec,
        "attachments": row.attachments or [], "reactions": sorted({r["emoji"] for r in (row.reactions or []) if r.get("emoji")}),
        "sentAt": _iso(row.sent_at), "status": row.status.lower(),
    }


def thread_row(thread: ChatThread, me: EmployeeProfile) -> dict[str, Any]:
    parts = list(thread.participants.select_related("employee"))
    mine = next((p for p in parts if p.employee_id == me.id), None)
    others = [p for p in parts if p.employee_id != me.id]
    peer = others[0].employee if others else None
    last = thread.messages.order_by("-sent_at", "-id").first()
    return {
        "id": thread.id, "legacyId": thread.legacy_id, "kind": thread.kind.lower(), "title": thread.title,
        "participantId": _ref(peer), "participantName": peer.full_name if peer else thread.title,
        "participantIds": [_ref(p.employee) for p in others],
        "online": False, "lastSeen": "",
        "unreadCount": mine.unread_count if mine else 0,
        "lastMessageAt": _iso(thread.last_message_at) or _iso(thread.created_at),
        "lastMessage": message_row(last, me) if last else None,
    }


def list_threads(caller: HrCaller, params) -> dict[str, Any]:
    if not MESSAGES_ENABLED:
        return {"items": [], "enabled": False}
    if caller.employee is None:
        return {"items": [], "enabled": True}
    me = caller.employee
    qs = _my_threads(caller).prefetch_related("participants__employee")
    if str(params.get("unread_only") or params.get("unreadOnly") or "").lower() in ("1", "true", "yes"):
        qs = qs.filter(participants__employee_id=me.id, participants__unread_count__gt=0)
    rows = [thread_row(t, me) for t in qs.order_by("-last_message_at", "-id")]
    q = (params.get("q") or "").strip().lower()
    if q:
        rows = [r for r in rows if q in (r["participantName"] or "").lower() or q in ((r["lastMessage"] or {}).get("text") or "").lower()]
    return {"items": rows, "enabled": True}


def get_thread(caller: HrCaller, thread_id: int) -> dict[str, Any]:
    return thread_row(_thread(caller, thread_id), _me(caller))


def list_messages(caller: HrCaller, thread_id: int) -> list[dict[str, Any]]:
    thread = _thread(caller, thread_id)
    return [message_row(m, caller.employee) for m in thread.messages.select_related("sender").order_by("sent_at", "id")]


@transaction.atomic
def send_message(caller: HrCaller, thread_id: int, body: dict) -> dict[str, Any]:
    """Participants only; sending is a SELF write allowed with hr.messages.view (one's own conversation)."""
    me = _me(caller)
    thread = _thread(caller, thread_id)
    kind = str(body.get("kind") or "text").upper()
    if kind not in MessageKind.values:
        raise HrError("unknown kind", "validation", 400, {"kind": "text | voice | image | file"})
    text = str(body.get("text") or "").strip()
    if len(text) > MAX_TEXT:
        raise HrError("text too long", "validation", 400, {"text": f"max {MAX_TEXT}"})
    attachments = body.get("attachments") or []
    if not isinstance(attachments, list) or any(not isinstance(a, dict) for a in attachments):
        raise HrError("attachments must be a list of objects", "validation", 400, {"attachments": "list"})
    image = body.get("imageUrl")
    if image:
        # a link to a stored file only: a picture's bytes (a data: URL) are never kept in a message, nor cut short
        if not isinstance(image, str) or len(image) > MAX_URL or image.startswith("data:"):
            raise HrError("imageUrl must be a link to an uploaded file", "validation", 400, {"imageUrl": f"link, max {MAX_URL}"})
        attachments = [*attachments, {"kind": "image", "url": image}]
    if kind == MessageKind.TEXT and not text:
        raise HrError("text is required", "validation", 400, {"text": "required"})
    if kind != MessageKind.TEXT and not attachments and not body.get("durationSec"):
        raise HrError("an attachment is required", "validation", 400, {"attachments": "required"})
    duration = body.get("durationSec")
    if duration is not None and (not isinstance(duration, int) or duration < 1):
        raise HrError("durationSec must be ≥ 1", "validation", 400, {"durationSec": "≥ 1"})
    now = timezone.now()
    row = ChatMessage.objects.create(thread=thread, sender=me, kind=kind, text=text, attachments=attachments,
                                     duration_sec=duration, sent_at=now)
    ChatThread.objects.filter(id=thread.id).update(last_message_at=now)
    thread.participants.exclude(employee_id=me.id).update(unread_count=F("unread_count") + 1)
    ChatParticipant.objects.filter(thread=thread, employee=me).update(last_read_at=now)
    return message_row(row, me)


@transaction.atomic
def mark_thread_read(caller: HrCaller, thread_id: int) -> dict[str, Any]:
    me = _me(caller)
    thread = _thread(caller, thread_id)
    now = timezone.now()
    ChatParticipant.objects.filter(thread=thread, employee=me).update(unread_count=0, last_read_at=now)
    # DIRECT threads: everything the peer sent is now read by everyone else, so its status is READ.
    if thread.kind == "DIRECT":
        thread.messages.exclude(sender=me).exclude(status=MessageStatus.READ).update(status=MessageStatus.READ)
    return thread_row(thread, me)


def toggle_reaction(caller: HrCaller, message_id: int, emoji: str) -> dict[str, Any]:
    me = _me(caller)
    if emoji not in REACTIONS:
        raise HrError("unknown reaction", "validation", 400, {"emoji": " ".join(REACTIONS)})
    row = ChatMessage.objects.filter(id=message_id, thread__in=_my_threads(caller)).first()
    if row is None:
        raise HrError("not found", "not_found", 404)
    reactions = [r for r in (row.reactions or []) if isinstance(r, dict)]
    mine = {"emoji": emoji, "employee_id": me.id}
    reactions = [r for r in reactions if r != mine] if mine in reactions else [*reactions, mine]
    row.reactions = reactions
    row.save(update_fields=["reactions"])
    return message_row(row, me)


# ----------------------------------------------------------------------------------------------- help center


def faq_row(row: Faq, liked_ids: set[int], likes: dict[int, int]) -> dict[str, Any]:
    return {"id": row.id, "legacyId": row.legacy_id, "question": row.question, "answer": row.answer,
            "category": row.category, "order": row.sort_order, "updatedAt": _iso(row.updated_at),
            "likes": likes.get(row.id, 0), "liked": row.id in liked_ids}


def _faq_counts(faq_ids: Iterable[int]) -> dict[int, int]:
    return dict(FaqLike.objects.filter(faq_id__in=list(faq_ids)).values_list("faq_id").annotate(n=Count("id")).values_list("faq_id", "n"))


def list_faqs(caller: HrCaller, params) -> list[dict[str, Any]]:
    qs = Faq.objects.filter(published=True)
    q = (params.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(question__icontains=q) | Q(answer__icontains=q))
    rows = list(qs.order_by("sort_order", "id"))
    liked = set(FaqLike.objects.filter(user_id=caller.user_id, faq__in=rows).values_list("faq_id", flat=True)) if caller.user_id else set()
    likes = _faq_counts(r.id for r in rows)
    return [faq_row(r, liked, likes) for r in rows]


def toggle_faq_like(caller: HrCaller, faq_id: int) -> dict[str, Any]:
    if not caller.user_id:
        raise HrError("no account", "forbidden", 403)
    row = Faq.objects.filter(id=faq_id, published=True).first()
    if row is None:
        raise HrError("not found", "not_found", 404)
    existing = FaqLike.objects.filter(faq=row, user_id=caller.user_id)
    if existing.exists():
        existing.delete()
    else:
        FaqLike.objects.create(faq=row, user_id=caller.user_id)
    liked = set(FaqLike.objects.filter(user_id=caller.user_id, faq=row).values_list("faq_id", flat=True))
    return faq_row(row, liked, _faq_counts([row.id]))


def ticket_row(row: SupportTicket) -> dict[str, Any]:
    return {"id": row.id, "legacyId": row.legacy_id, "reference": row.reference, "email": row.email,
            "category": row.category, "subject": row.subject, "message": row.body, "status": row.status,
            "createdBy": row.created_by_id, "createdAt": _iso(row.created_at), "closedAt": _iso(row.closed_at)}


def list_tickets(caller: HrCaller, see_all: bool) -> list[dict[str, Any]]:
    qs = SupportTicket.objects.all() if see_all else SupportTicket.objects.filter(created_by_id=caller.user_id or -1)
    return [ticket_row(r) for r in qs.order_by("-created_at", "-id")]


@transaction.atomic
def create_ticket(caller: HrCaller, body: dict) -> dict[str, Any]:
    if not caller.user_id:
        raise HrError("no account", "forbidden", 403)
    fields: dict[str, str] = {}
    email = str(body.get("email") or "").strip()
    subject = str(body.get("subject") or "").strip()
    message = str(body.get("message") or body.get("body") or "").strip()
    category = str(body.get("category") or TicketCategory.OTHER)
    if "@" not in email or len(email) > 200:
        fields["email"] = "e-mail"
    if not 4 <= len(subject) <= 120:
        fields["subject"] = "4..120"
    if not 20 <= len(message) <= 2000:
        fields["message"] = "20..2000"
    if category not in TicketCategory.values:
        fields["category"] = " | ".join(TicketCategory.values)
    if fields:
        raise HrError("check the form", "validation", 400, fields)
    row = SupportTicket.objects.create(created_by_id=caller.user_id, email=email, category=category, subject=subject,
                                       body=message, reference="pending", status=TicketStatus.OPEN)
    row.reference = f"HR-{1000 + row.id:04d}"
    row.save(update_fields=["reference"])
    return ticket_row(row)


def set_ticket_status(caller: HrCaller, ticket_id: int, status: str) -> dict[str, Any]:
    """HR (hr.settings.edit) answers or closes a ticket."""
    if status not in TicketStatus.values:
        raise HrError("unknown status", "validation", 400, {"status": " | ".join(TicketStatus.values)})
    row = SupportTicket.objects.filter(id=ticket_id).first()
    if row is None:
        raise HrError("not found", "not_found", 404)
    row.status = status
    row.closed_at = timezone.now() if status == TicketStatus.CLOSED else None
    row.save(update_fields=["status", "closed_at"])
    return ticket_row(row)
