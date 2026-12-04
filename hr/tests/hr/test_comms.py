"""The comms module of HR (hrapp/apps/hr/comms): notifications, internal messages, help center.

Model constraints, one happy path per endpoint through Django's test client, and who may do what: nobody without a
session (401), nobody without the section's permission (403), and outside one's own bell or conversations 404.
In this module sending, reading and reacting in one's own conversation are SELF writes allowed with `.view`
(CONTRACTS.md §3); the write that needs `.edit` is a ticket's status (`hr.settings.edit`).
"""

from __future__ import annotations

import json

import pytest
from django.db import IntegrityError, transaction
from django.test import Client
from django.utils import timezone

from hrapp.apps.accounts.backends import LOGIN_THROTTLE
from hrapp.apps.accounts.models import Role, RolePermission, WebUser
from hrapp.apps.hr.comms import seed as comms_seed
from hrapp.apps.hr.comms import services
from hrapp.apps.hr.comms.models import (ChatMessage, ChatParticipant, ChatThread, Faq, FaqLike, Notification,
                                          NotificationPreference, SupportTicket)
from hrapp.apps.hr.core.models import EmployeeProfile, RoleScope, Scope
from hrapp.apps.operations.models import AuditEntry
from hrapp.apps.staff.models import Employee

GOOD = "plov-va-choy-har-kuni"
SECRET = "maxfiy-gap-hech-kim-korsin-emas"          # a message body that must never reach the audit
API = "/api/hr/"

# A role's grant is 'area.action' or 'area.*' in the database today (web_role_permissions_permission_check), so a
# three-part key such as hr.messages.view cannot be granted alone yet: the HR staff here hold 'hr.*'.
ROLES = {
    "hr_staff": ["hr.*"],
    "hr_pages_only": ["hr.pages"],
    "hr_outsider": ["monitor.view"],
}


@pytest.fixture(autouse=True)
def _fresh_throttle():
    LOGIN_THROTTLE.hits.clear()


def employee(legacy_id: str, first: str, last: str = "Xodim", user: WebUser | None = None) -> EmployeeProfile:
    row = Employee.objects.create(full_name=f"{first} {last}", position="", status="active")
    return EmployeeProfile.objects.create(legacy_id=legacy_id, employee=row, first_name=first, last_name=last, web_user=user)


def account(name: str, role: str) -> WebUser:
    return WebUser.objects.create_user(name, GOOD, name.title(), f"{name}@example.uz", [role])


class Session:
    """A signed-in browser: the platform's session cookie and its CSRF value."""

    def __init__(self, login: str | None = None):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        self.csrf = None
        if login:
            r = self.client.post("/api/auth/login", data=json.dumps({"login": login, "password": GOOD}),
                                 content_type="application/json")
            assert r.status_code == 200, r.content
            self.csrf = r.json()["csrf"]

    def get(self, path: str, **query):
        return self.client.get(API + path, query)

    def post(self, path: str, data: dict | None = None):
        extra = {"HTTP_X_CSRF_TOKEN": self.csrf} if self.csrf else {}
        return self.client.post(API + path, data=json.dumps(data or {}), content_type="application/json", **extra)


@pytest.fixture
def world(db):
    """Three colleagues with every HR permission (Aziza and Bobur talk; Vali is in neither's conversation), the HR desk
    (the same permissions, no employee profile), two accounts with the HR pages alone, one without HR at all."""
    for key, grants in ROLES.items():
        role = Role.objects.create(key=key, name=key)
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=p) for p in grants])
        # every HR role has its scope here: hr_caller() asks `can("*")` of a role without one, which is not a
        # permission key and raises (hrapp/apps/hr/access.py, the coordinator's)
        RoleScope.objects.create(role=role, scope=Scope.SELF)
    users = {name: account(name, role) for name, role in
             (("aziza", "hr_staff"), ("bobur", "hr_staff"), ("vali", "hr_staff"), ("desk", "hr_staff"),
              ("pages", "hr_pages_only"), ("nodir", "hr_pages_only"), ("outsider", "hr_outsider"))}
    people = {name: employee(f"t-{name}", name.title(), user=users[name]) for name in ("aziza", "bobur", "vali", "pages", "nodir")}
    thread = ChatThread.objects.create(kind="DIRECT", direct_key=f"{people['aziza'].id}:{people['bobur'].id}")
    for name in ("aziza", "bobur"):
        ChatParticipant.objects.create(thread=thread, employee=people[name])
    first = ChatMessage.objects.create(thread=thread, sender=people["bobur"], kind="TEXT", text="Salom", sent_at=timezone.now())
    ChatParticipant.objects.filter(thread=thread, employee=people["aziza"]).update(unread_count=1)
    note = services.notify(people["aziza"], "alert", "Ta'til tasdiqlandi", "Batafsil", "/time-off", "time-off")
    other = services.notify(people["bobur"], "system", "Boburniki")
    faq = Faq.objects.create(legacy_id="faq-t1", question="Savol nima?", answer="Javob shu.", sort_order=1)
    return {"users": users, "people": people, "thread": thread, "message": first, "note": note, "other": other, "faq": faq}


# ------------------------------------------------------------------ models
@pytest.mark.django_db
def test_the_database_refuses_what_the_models_forbid(world):
    aziza, thread = world["people"]["aziza"], world["thread"]
    user = world["users"]["aziza"]
    broken = [
        lambda: Notification.objects.create(title="hech kimga"),                                        # no recipient
        lambda: Notification.objects.create(recipient_employee=aziza, title="x", kind="LOUD"),
        lambda: Notification.objects.create(recipient_employee=aziza, title="x", category="gossip"),
        lambda: NotificationPreference.objects.create(user=user, category="rumours"),
        lambda: ChatThread.objects.create(kind="CHANNEL"),
        lambda: ChatThread.objects.create(kind="DIRECT", direct_key=thread.direct_key),                 # one per pair
        lambda: ChatParticipant.objects.create(thread=thread, employee=aziza),                          # once per thread
        lambda: ChatMessage.objects.create(thread=thread, sender=aziza, kind="VIDEO", sent_at=timezone.now()),
        lambda: ChatMessage.objects.create(thread=thread, sender=aziza, status="LOST", sent_at=timezone.now()),
        lambda: Faq.objects.create(legacy_id="faq-t1", question="q", answer="a"),                       # legacy id unique
        lambda: SupportTicket.objects.create(created_by=user, email="a@example.uz", subject="s", body="b",
                                             reference="HR-1", category="Gossip"),
        lambda: SupportTicket.objects.create(created_by=user, email="a@example.uz", subject="s", body="b",
                                             reference="HR-2", status="LOST"),
    ]
    for make in broken:
        with pytest.raises(IntegrityError), transaction.atomic():
            make()
    NotificationPreference.objects.create(user=user, category="payroll")
    FaqLike.objects.create(faq=world["faq"], user=user)
    for twice in (lambda: NotificationPreference.objects.create(user=user, category="payroll"),
                  lambda: FaqLike.objects.create(faq=world["faq"], user=user)):
        with pytest.raises(IntegrityError), transaction.atomic():
            twice()


# ------------------------------------------------------------------ notifications
@pytest.mark.django_db
def test_the_bell_shows_only_ones_own_and_marks_them_read(world):
    aziza, note, other = Session("aziza"), world["note"], world["other"]
    listed = aziza.get("notifications").json()
    assert [n["id"] for n in listed["items"]] == [note.id] and listed["unread"] == 1
    item = listed["items"][0]
    assert (item["kind"], item["title"], item["description"], item["read"]) == ("alert", "Ta'til tasdiqlandi", "Batafsil", False)
    assert aziza.get("notifications", q="boburniki").json()["items"] == []
    assert aziza.get("notifications", limit="x").status_code == 400

    read = aziza.post(f"notifications/{note.id}/read", {"read": True})
    assert read.status_code == 200 and read.json()["read"] is True
    assert aziza.get("notifications", unreadOnly="true").json() == {"items": [], "unread": 0}
    assert aziza.post(f"notifications/{note.id}/read", {"read": False}).json()["read"] is False
    assert aziza.post("notifications/read-all").json() == {"count": 1}
    assert Notification.objects.get(id=note.id).read_at is not None

    # someone else's item: not found, and it stays unread
    assert aziza.post(f"notifications/{other.id}/read", {"read": True}).status_code == 404
    assert Notification.objects.get(id=other.id).read_at is None
    assert [n["id"] for n in Session("bobur").get("notifications").json()["items"]] == [other.id]


@pytest.mark.django_db
def test_notification_preferences_are_per_account_and_switch_a_category_off(world):
    aziza = Session("aziza")
    before = aziza.get("notifications/preferences").json()["items"]
    assert [p["id"] for p in before] == ["time-off", "performance", "payroll", "news", "jobs"]
    assert {p["id"]: p["enabled"] for p in before}["time-off"] is True
    saved = aziza.post("notifications/preferences", {"items": [{"id": "time-off", "enabled": False}, {"id": "news", "enabled": True}]})
    assert saved.status_code == 200
    now = {p["id"]: p["enabled"] for p in saved.json()["items"]}
    assert now["time-off"] is False and now["news"] is True
    assert {p["id"]: p["enabled"] for p in Session("bobur").get("notifications/preferences").json()["items"]}["time-off"] is True
    assert aziza.post("notifications/preferences", {"items": [{"id": "gossip", "enabled": True}]}).status_code == 400
    assert aziza.post("notifications/preferences", {"items": "all"}).status_code == 400
    # a switched-off category puts nothing in the bell
    assert services.notify(world["people"]["aziza"], "people", "Yangi ta'til", category="time-off") is None
    assert services.notify(world["people"]["aziza"], "people", "Oylik", category="payroll") is not None


# ------------------------------------------------------------------ messages
@pytest.mark.django_db
def test_a_conversation_is_read_and_written_by_its_participants(world):
    aziza, bobur, thread, first = Session("aziza"), Session("bobur"), world["thread"], world["message"]
    listed = aziza.get("messages/conversations").json()
    assert listed["enabled"] is True and [t["id"] for t in listed["items"]] == [thread.id]
    row = listed["items"][0]
    assert row["participantId"] == "t-bobur" and row["unreadCount"] == 1 and row["lastMessage"]["text"] == "Salom"
    assert aziza.get("messages/conversations", unreadOnly="true").json()["items"][0]["id"] == thread.id
    assert bobur.get("messages/conversations", unreadOnly="true").json()["items"] == []
    assert aziza.get(f"messages/conversations/{thread.id}").json()["participantName"] == "Bobur Xodim"

    history = aziza.get(f"messages/conversations/{thread.id}/messages").json()["items"]
    assert [(m["id"], m["isMine"], m["status"]) for m in history] == [(first.id, False, "sent")]

    read = aziza.post(f"messages/conversations/{thread.id}/read")
    assert read.status_code == 200 and read.json()["unreadCount"] == 0
    assert ChatMessage.objects.get(id=first.id).status == "READ"

    sent = aziza.post(f"messages/conversations/{thread.id}/send", {"kind": "text", "text": f"  {SECRET}  "})
    assert sent.status_code == 201
    body = sent.json()
    assert body["text"] == SECRET and body["isMine"] is True and body["senderId"] == "t-aziza" and body["status"] == "sent"
    assert bobur.get(f"messages/conversations/{thread.id}").json()["unreadCount"] == 1
    voice = aziza.post(f"messages/conversations/{thread.id}/send", {"kind": "voice", "durationSec": 12})
    assert voice.status_code == 201 and voice.json()["durationSec"] == 12
    image = aziza.post(f"messages/conversations/{thread.id}/send", {"kind": "image", "imageUrl": "/files/rasm.png"})
    assert image.status_code == 201 and image.json()["imageUrl"] == "/files/rasm.png"
    for bad in ({"kind": "text", "text": "  "}, {"kind": "video", "text": "x"}, {"kind": "text", "text": "x" * 4001},
                {"kind": "image"}, {"kind": "image", "imageUrl": "data:image/png;base64,AAAA"}, {"kind": "voice", "durationSec": 0}, {"kind": "text", "text": "x", "attachments": "a"}):
        assert aziza.post(f"messages/conversations/{thread.id}/send", bad).status_code == 400, bad

    liked = bobur.post(f"messages/{body['id']}/react", {"emoji": "👍"})
    assert liked.status_code == 200 and liked.json()["reactions"] == ["👍"]
    assert bobur.post(f"messages/{body['id']}/react", {"emoji": "👍"}).json()["reactions"] == []        # a toggle
    assert bobur.post(f"messages/{body['id']}/react", {"emoji": "💣"}).status_code == 400


@pytest.mark.django_db
def test_a_conversation_is_not_found_for_anyone_outside_it(world):
    thread, first = world["thread"], world["message"]
    vali = Session("vali")
    assert vali.get("messages/conversations").json()["items"] == []
    assert vali.get(f"messages/conversations/{thread.id}").status_code == 404
    assert vali.get(f"messages/conversations/{thread.id}/messages").status_code == 404
    assert vali.post(f"messages/conversations/{thread.id}/send", {"kind": "text", "text": "men ham"}).status_code == 404
    assert vali.post(f"messages/conversations/{thread.id}/read").status_code == 404
    assert vali.post(f"messages/{first.id}/react", {"emoji": "👍"}).status_code == 404
    assert ChatMessage.objects.filter(thread=thread).count() == 1 and ChatMessage.objects.get(id=first.id).reactions == []
    # the HR desk, with every HR setting, is still not in the conversation (and has no employee profile at all)
    desk = Session("desk")
    assert desk.get("messages/conversations").json()["items"] == []
    assert desk.get(f"messages/conversations/{thread.id}/messages").status_code == 404
    assert desk.post(f"messages/conversations/{thread.id}/send", {"kind": "text", "text": "x"}).status_code in (403, 404)
    assert ChatMessage.objects.filter(thread=thread).count() == 1


@pytest.mark.django_db
def test_what_people_write_never_reaches_the_audit(world):
    aziza, thread = Session("aziza"), world["thread"]
    aziza.post(f"messages/conversations/{thread.id}/send", {"kind": "text", "text": SECRET})
    aziza.post("help/tickets", {"email": "aziza@example.uz", "category": "Payroll", "subject": "Oylik haqida",
                                "message": SECRET + " — oylik varaqasi ochilmayapti."})
    rows = list(AuditEntry.objects.filter(kind__startswith="hr.comms.").values_list("kind", "detail"))
    assert {"hr.comms.message_sent", "hr.comms.ticket_created"} <= {kind for kind, _ in rows}
    assert all(SECRET not in (detail or "") and "Oylik haqida" not in (detail or "") for _, detail in rows)
    assert not AuditEntry.objects.filter(detail__contains=SECRET).exists()


# ------------------------------------------------------------------ help center
@pytest.mark.django_db
def test_faqs_are_listed_searched_and_liked_once_per_account(world):
    aziza, faq = Session("aziza"), world["faq"]
    Faq.objects.create(question="Yashirin", answer="hali chiqmagan", published=False)
    listed = aziza.get("help/faqs").json()["items"]
    assert [(f["id"], f["legacyId"], f["likes"], f["liked"]) for f in listed] == [(faq.id, "faq-t1", 0, False)]
    assert aziza.get("help/faqs", q="javob").json()["items"][0]["id"] == faq.id
    assert aziza.get("help/faqs", q="yo'q narsa").json()["items"] == []
    liked = aziza.post(f"help/faqs/{faq.id}/like")
    assert liked.status_code == 200 and (liked.json()["likes"], liked.json()["liked"]) == (1, True)
    seen = Session("bobur").get("help/faqs").json()["items"][0]
    assert (seen["likes"], seen["liked"]) == (1, False)
    assert aziza.post(f"help/faqs/{faq.id}/like").json()["likes"] == 0
    assert aziza.post("help/faqs/999999/like").status_code == 404


@pytest.mark.django_db
def test_a_ticket_is_its_authors_and_only_the_hr_desk_answers_it(world):
    author, nodir, desk = Session("pages"), Session("nodir"), Session("desk")
    form = {"email": "pages@example.uz", "category": "Payroll", "subject": "Oylik varaqasi",
            "message": "Oylik varaqasi ochilmayapti, yordam bering."}
    made = author.post("help/tickets", form)
    assert made.status_code == 201
    ticket = made.json()
    assert ticket["reference"] == f"HR-{1000 + ticket['id']}" and ticket["status"] == "OPEN" and ticket["message"] == form["message"]
    wrong = author.post("help/tickets", {"email": "pages", "category": "Gossip", "subject": "x", "message": "qisqa"})
    assert wrong.status_code == 400 and set(wrong.json()["fields"]) == {"email", "category", "subject", "message"}

    assert [t["id"] for t in author.get("help/tickets").json()["items"]] == [ticket["id"]]
    assert nodir.get("help/tickets").json()["items"] == []                                      # not theirs
    assert [t["id"] for t in desk.get("help/tickets").json()["items"]] == [ticket["id"]]        # the desk sees every one

    for session in (author, nodir):                                                             # without hr.settings.edit
        assert session.post(f"help/tickets/{ticket['id']}/status", {"status": "CLOSED"}).status_code == 403
    assert SupportTicket.objects.get(id=ticket["id"]).status == "OPEN"
    closed = desk.post(f"help/tickets/{ticket['id']}/status", {"status": "CLOSED"})
    assert closed.status_code == 200 and closed.json()["status"] == "CLOSED" and closed.json()["closedAt"]
    assert desk.post(f"help/tickets/{ticket['id']}/status", {"status": "LOST"}).status_code == 400
    assert desk.post("help/tickets/999999/status", {"status": "CLOSED"}).status_code == 404


# ------------------------------------------------------------------ who may
READS = ["notifications", "notifications/preferences", "messages/conversations", "messages/conversations/{thread}",
         "messages/conversations/{thread}/messages", "help/faqs", "help/tickets"]
WRITES = ["notifications/{note}/read", "notifications/read-all", "notifications/preferences",
          "messages/conversations/{thread}/send", "messages/conversations/{thread}/read", "messages/{message}/react",
          "help/faqs/{faq}/like", "help/tickets", "help/tickets/1/status"]
MESSAGES = [p for p in READS + WRITES if p.startswith("messages/")]


def _path(template: str, world: dict) -> str:
    return template.format(thread=world["thread"].id, note=world["note"].id, message=world["message"].id, faq=world["faq"].id)


@pytest.mark.django_db
def test_nothing_answers_without_a_session(world):
    nobody = Session()
    for path in READS:
        assert nobody.get(_path(path, world)).status_code == 401, path
    for path in WRITES:
        assert nobody.post(_path(path, world), {"kind": "text", "text": "x", "emoji": "👍"}).status_code in (401, 403), path
    assert ChatMessage.objects.count() == 1 and Notification.objects.filter(read_at__isnull=False).count() == 0


@pytest.mark.django_db
def test_an_account_without_the_section_is_refused(world):
    outsider, pages = Session("outsider"), Session("pages")
    for path in READS:
        assert outsider.get(_path(path, world)).status_code == 403, path
    for path in WRITES:
        assert outsider.post(_path(path, world), {"kind": "text", "text": "x", "emoji": "👍"}).status_code == 403, path
    # the HR pages without the messages section: the bell and the help center, never a conversation
    assert pages.get("notifications").status_code == 200 and pages.get("help/faqs").status_code == 200
    for path in MESSAGES:
        url = _path(path, world)
        r = pages.get(url) if path in READS else pages.post(url, {"kind": "text", "text": "x", "emoji": "👍"})
        assert r.status_code == 403, path
    assert pages.post("help/tickets/1/status", {"status": "CLOSED"}).status_code == 403
    assert ChatMessage.objects.count() == 1


@pytest.mark.django_db
def test_a_change_needs_the_sessions_csrf_value(world):
    aziza = Session("aziza")
    aziza.csrf = None
    assert aziza.post("notifications/read-all").status_code == 403
    assert Notification.objects.get(id=world["note"].id).read_at is None


# ------------------------------------------------------------------ seed
@pytest.mark.django_db
def test_the_seed_can_run_twice():
    first = comms_seed.seed()
    assert first == {"notifications": 7, "threads": 8, "messages": 14, "faqs": 8}
    assert comms_seed.seed() == first
    assert (Notification.objects.count(), ChatThread.objects.count(), ChatParticipant.objects.count(),
            ChatMessage.objects.count(), Faq.objects.count()) == (7, 8, 16, 14, 8)
    assert EmployeeProfile.objects.count() == len(comms_seed.PEOPLE)
    me = EmployeeProfile.objects.get(legacy_id="emp-001")
    assert ChatParticipant.objects.filter(employee=me, unread_count__gt=0).count() == 2
    assert Notification.objects.filter(recipient_employee=me, read_at__isnull=True).count() == 1
